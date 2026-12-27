package hub;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.Arrays;
import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.MigrationVersion;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class MigrationIT {
    private static String snapshot(Connection db) throws SQLException {
        try (var statement = db.createStatement();
             var row = statement.executeQuery("""
                 SELECT CONCAT_WS('/',o.request_id,c.remaining,GROUP_CONCAT(s.shop_id ORDER BY s.shop_id))
                 FROM cards c JOIN orders o ON c.order_id=o.id JOIN card_scope s ON c.id=s.card_id
                 WHERE o.id=1 GROUP BY o.request_id,c.remaining
                 """)) {
            assertTrue(row.next());
            return row.getString(1);
        }
    }

    @Test void upgradeFromFourteenIsOrderedRepeatableAndPreservesIssuedScope() throws Exception {
        var mysql=IntegrationDatabase.UPGRADE;
        String url=mysql.url();
        var config = Flyway.configure().dataSource(url, mysql.username(), mysql.password());
        var legacy = config.target("14").load();
        assertEquals(14, legacy.migrate().migrationsExecuted);
        try (var db = DriverManager.getConnection(url, mysql.username(), mysql.password())) {
            String issued = snapshot(db);
            try (var update = db.createStatement()) {
                update.executeUpdate("""
                    INSERT INTO visits(card_id,shop_id,operator_id,request_id,used_at)
                    VALUES(1,2,2,'legacy-visit','2026-06-10 10:00:00')
                    """);
                update.executeUpdate("""
                    INSERT INTO reversals(visit_id,operator_id,reversed_at,reason)
                    SELECT id,2,used_at,'旧库撤销' FROM visits WHERE request_id='legacy-visit'
                    """);
                assertEquals(1, update.executeUpdate("UPDATE shops SET city='杭州市' WHERE id=1"));
            }
            var upgrade = Flyway.configure().dataSource(url, mysql.username(), mysql.password()).target("14.4").load();
            var pending = Arrays.stream(upgrade.info().pending()).map(info -> info.getVersion()).toList();
            assertFalse(pending.isEmpty());
            assertEquals(MigrationVersion.fromVersion("14.1"), pending.getFirst());
            assertTrue(pending.stream().allMatch(v -> v.compareTo(MigrationVersion.fromVersion("15")) < 0));
            assertEquals(pending.size(), upgrade.migrate().migrationsExecuted);
            upgrade.validate();
            assertEquals(0, upgrade.migrate().migrationsExecuted);
            assertEquals(issued, snapshot(db));
            try (var statement = db.createStatement();
                 var row = statement.executeQuery("SELECT city FROM shops WHERE id=1")) {
                assertTrue(row.next());
                assertEquals("杭州",row.getString(1));
            }
            try (var statement = db.createStatement();
                 var row = statement.executeQuery("""
                    SELECT v.member_id FROM redemption_attempts a
                    JOIN visits v ON a.visit_id=v.id JOIN reversals r ON v.id=r.visit_id
                    WHERE a.request_id='legacy-visit' AND a.card_id=1 AND NOT a.cancelled
                    """)) {
                assertTrue(row.next());
                assertEquals(1,row.getLong(1));
            }
            var merged=Flyway.configure().dataSource(url,mysql.username(),mysql.password()).load();
            assertEquals(2,merged.migrate().migrationsExecuted);
            merged.validate();
            assertEquals(0,merged.migrate().migrationsExecuted);
            assertEquals(issued,snapshot(db));
            System.out.println("V14 -> " + pending + ", preserved issued order and scopes");
        }
    }
}
