package hub;

import java.nio.file.*;
import java.sql.*;
import java.util.*;
import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.configuration.FluentConfiguration;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;

import static org.junit.jupiter.api.Assertions.*;

/** Reconstruct the two published histories from their unchanged SQL in disposable schemas only. */
class BranchMigrationIT {
    @TempDir Path branch;

    private FluentConfiguration configure(IntegrationDatabase db) {
        return Flyway.configure().dataSource(db.url(),db.username(),db.password());
    }

    private static String scalar(Connection c,String sql) throws SQLException {
        try (var st=c.createStatement(); var rs=st.executeQuery(sql)) {
            assertTrue(rs.next(), sql);
            var result=rs.getString(1);
            assertFalse(rs.next(), sql);
            return result;
        }
    }

    private static String snapshot(Connection c) throws SQLException {
        return scalar(c,"""
            SELECT CONCAT_WS('/',o.request_id,m.consumer_id,c.remaining,s.shop_id,v.request_id,r.reason,
                   e.kind,e.status,a.instance,g.revision,g.summary->>'$.city')
            FROM orders o JOIN members m ON o.member_id=m.id JOIN cards c ON c.order_id=o.id
            JOIN card_scope s ON s.card_id=c.id JOIN visits v ON v.card_id=c.id AND v.shop_id=s.shop_id
            JOIN reversals r ON v.id=r.visit_id JOIN sale_events e ON e.order_id=o.id
            JOIN event_receipts a ON e.id=a.event_id CROSS JOIN guide_threads g
            """);
    }

    @ParameterizedTest
    @EnumSource(value=IntegrationDatabase.class,names={"EMPTY","BACKEND","AGENT15","AGENT16"})
    void reconcile(IntegrationDatabase db) throws Exception {
        boolean agent=db.name().startsWith("AGENT");
        boolean empty=db==IntegrationDatabase.EMPTY;
        boolean latest=db==IntegrationDatabase.AGENT16;
        if (!empty) {
            var cfg=configure(db);
            if (agent) {
                try (var files=Files.list(Path.of("src/main/resources/db/migration"))) {
                    for (var f: files.toList()) {
                        String name=f.getFileName().toString();
                        if (!name.matches("V14_[1-4]__.*") && (latest || !name.startsWith("V16__")))
                            Files.copy(f,branch.resolve(name));
                    }
                }
                cfg.locations("filesystem:"+branch);
            } else cfg.target("14.4");
            var old=cfg.load();
            assertEquals(agent?(latest?16:15):18,old.migrate().migrationsExecuted);
            old.validate();
        }
        try (var c=DriverManager.getConnection(db.url(),db.username(),db.password()); var sql=c.createStatement()) {
            String before=null;
            if (!empty) {
                sql.executeUpdate("INSERT INTO visits(card_id,shop_id,operator_id,request_id,used_at"+
                        (agent?"":",member_id")+") VALUES(1,2,2,'old','2026-06-10 10:00:00"+(agent?"'":"',1")+")");
                sql.executeUpdate("INSERT INTO reversals(visit_id,operator_id,reversed_at,reason) SELECT id,2,used_at,'撤销' FROM visits");
                sql.executeUpdate("INSERT INTO guide_threads(digest,summary,revision,expires_at) VALUES('old',JSON_OBJECT('city','杭州'),7,'2027-01-01')");
                if (latest) sql.executeUpdate("UPDATE guide_threads SET version=2");
                if (agent) sql.executeUpdate("INSERT INTO guide_preferences VALUES(101,JSON_OBJECT('grade','V3'),UTC_TIMESTAMP(6))");
                sql.executeUpdate("""
                    INSERT INTO sale_events(order_id,kind,routing_key,trace_id,created_at,status,retry_at)
                    VALUES(1,'NOTICE',101,'old',UTC_TIMESTAMP(6),'DONE',UTC_TIMESTAMP(6))
                    """);
                sql.executeUpdate("INSERT INTO event_receipts SELECT id,'it',UTC_TIMESTAMP(6) FROM sale_events");
                before=snapshot(c);
            }
            if (agent) {
                var patch=configure(db).outOfOrder(true).target(latest?"16":"15").load();
                var missing=Arrays.stream(patch.info().pending()).map(m->m.getVersion().toString()).toList();
                assertEquals(List.of("14.1","14.2","14.3","14.4"),missing);
                // migrate validates the checksums of existing migrations before applying the exact missing set.
                assertEquals(4,patch.migrate().migrationsExecuted);
                patch.validate();
            }
            var merged=configure(db).load();
            int count=empty?20:agent?(latest?0:1):2;
            assertEquals(count,merged.migrate().migrationsExecuted);
            merged.validate();
            assertEquals(0,configure(db).load().migrate().migrationsExecuted);
            assertEquals("20",scalar(c,"SELECT COUNT(*) FROM flyway_schema_history WHERE success=1"));
            assertEquals("1",scalar(c,"SELECT COUNT(*) FROM orders"));
            assertEquals(agent?"1":"0",scalar(c,"SELECT COUNT(*) FROM guide_preferences"));
            if (!empty) {
                assertEquals(before,snapshot(c));
                assertEquals(latest?"2":"1",scalar(c,"SELECT version FROM guide_threads"));
                assertEquals("1",scalar(c,"SELECT v.member_id FROM visits v JOIN cards c ON v.card_id=c.id JOIN orders o ON c.order_id=o.id WHERE o.member_id=v.member_id"));
                if (agent) {
                    assertEquals("V3",scalar(c,"SELECT profile->>'$.grade' FROM guide_preferences WHERE account_id=101"));
                    assertEquals("old",scalar(c,"SELECT request_id FROM redemption_attempts"));
                }
            }
            System.out.printf("V22 %s -> 16 backfill=%d ordered=%d repeat=0 data=%s%n",db,agent?4:0,count,before);
        }
    }
}
