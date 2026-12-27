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
                assertEquals(1, update.executeUpdate("UPDATE shops SET city='杭州市' WHERE id=1"));
            }
            var upgrade = Flyway.configure().dataSource(url, mysql.username(), mysql.password()).load();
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
            System.out.println("V14 -> " + pending + ", preserved issued order and scopes");
        }
    }
}
