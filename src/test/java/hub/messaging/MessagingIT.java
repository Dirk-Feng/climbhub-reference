package hub.messaging;

import hub.Auth;
import java.util.concurrent.*;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import io.micrometer.core.instrument.MeterRegistry;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.*;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.mysql.MySQLContainer;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties={"climb.relay=false","demo.login=false","climb.cache.enabled=false",
    "spring.kafka.listener.auto-startup=false","spring.kafka.admin.auto-create=false"})
@AutoConfigureMockMvc
class MessagingIT {
    static final MySQLContainer MYSQL=new MySQLContainer("mysql:8.4")
        .withDatabaseName("climbhub_messaging_it").withLabel("project","climbhub-v11-messaging-it");

    @DynamicPropertySource static void configure(DynamicPropertyRegistry props) {
        MYSQL.start();
        props.add("spring.datasource.url",()->MYSQL.getJdbcUrl()+(MYSQL.getJdbcUrl().contains("?")?"&":"?")+"allowPublicKeyRetrieval=true&sslMode=DISABLED");
        props.add("spring.datasource.username",MYSQL::getUsername);
        props.add("spring.datasource.password",MYSQL::getPassword);
    }
    @AfterAll static void cleanup(){ MYSQL.stop(); }
    @Autowired MockMvc mvc;
    @Autowired JdbcClient db;
    @Autowired EventStore store;
    @Autowired PlatformTransactionManager tx;
    @Autowired MeterRegistry meters;
    String platform;
    @BeforeEach void seed() {
        String token=Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,1,UTC_TIMESTAMP()+INTERVAL 1 HOUR)").param(Auth.digest(token)).update();
        platform="Bearer "+token;
        db.sql("""
            INSERT INTO orders(id,member_id,consumer_id,request_id,product_id,shop_id,name,type,price,uses,days,purchased_at)
            WITH RECURSIVE series AS (SELECT 2 id UNION ALL SELECT id+1 FROM series WHERE id<113)
            SELECT id,1,101,CONCAT('test-',id),1,1,'测试','SINGLE',88,1,1,'2026-06-10 10:00:00' FROM series
            """).update();
        db.sql("""
            INSERT INTO sale_events(id,order_id,kind,routing_key,trace_id,created_at,retry_at,enqueued_at,status)
            SELECT id,id,'REPORT',1,CONCAT('trace-',id),purchased_at,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),
                IF(id=2,'PENDING','DONE') FROM orders WHERE id>1
            """).update();
        db.sql("INSERT INTO event_receipts SELECT id,'fixture',UTC_TIMESTAMP(6) FROM sale_events WHERE status='DONE'").update();
        db.sql("INSERT INTO daily_sales VALUES(1,'2026-06-10',111,9768)").update();
    }
    @AfterEach void clear() {
        db.sql("DELETE FROM audit WHERE action='REPORT_REBUILD'").update();
        db.sql("DELETE FROM event_receipts").update();
        db.sql("DELETE FROM sale_events").update();
        db.sql("DELETE FROM orders WHERE id>1").update();
        db.sql("DELETE FROM daily_sales WHERE shop_id=1").update();
    }
    String state() {
        return db.sql("SELECT status FROM sale_events WHERE id=2").query(String.class).single();
    }
    @Test void lateSenderCannotUndoNewerPublish() {
        double previous = meters.counter("climb.events.ignored","reason","stale").count();
        var a=store.claim().getFirst();
        db.sql("UPDATE sale_events SET retry_at=UTC_TIMESTAMP(6) WHERE id=2").update();
        var b=store.claim().getFirst();
        assertTrue(store.published(b,true));
        assertFalse(store.published(a,false));
        assertFalse(store.published(b,false));
        assertEquals("SENT",state());
        assertEquals(previous+2, meters.get("climb.events.ignored").tag("reason","stale").counter().count());
        store.apply(2,"REPORT");
        store.apply(2,"REPORT");
        assertFalse(store.published(a,false));
        assertEquals("DONE",state());
        assertEquals(112, db.sql("SELECT n FROM daily_sales WHERE shop_id=1").query(Long.class).single());
        assertEquals(112, db.sql("SELECT COUNT(*) FROM event_receipts").query(Integer.class).single());
    }

    @Test void replayFencesTheDeadSendEvenBeforeTheNextClaim() throws Exception {
        var a=store.claim().getFirst();
        store.dead("climbhub-reference.v11.report.v1",1,3,"2");
        assertEquals("DEAD",state());
        assertFalse(store.published(a,true));
        assertEquals("DEAD",state());
        mvc.perform(post("/api/platform/events/2/replay").header("Authorization",platform))
            .andExpect(status().isOk());
        assertFalse(store.published(a,true));
        assertEquals("PENDING", state());
        var b=store.claim().getFirst();
        assertTrue(store.published(b,true));
        assertEquals("SENT",state());
    }

    @Test void constraintFailureRollsBackReceiptAndAllowsRetry() {
        db.sql("ALTER TABLE daily_sales ADD CONSTRAINT block_consumer CHECK(n<112)").update();
        try {
            assertThrows(org.springframework.dao.DataAccessException.class, () -> store.apply(2,"REPORT"));
            assertEquals("PENDING",state());
            assertEquals(0, db.sql("SELECT COUNT(*) FROM event_receipts WHERE event_id=2").query(Integer.class).single());
        } finally {
            db.sql("ALTER TABLE daily_sales DROP CONSTRAINT block_consumer").update();
        }
        store.apply(2,"REPORT");
        assertEquals("DONE", state());
    }

    @Test void backlogBehindHundredDeliveries() throws Exception {
        for (String mode : new String[]{"serial","pool","virtual"}) {
            mvc.perform(get("/api/platform/events?status=PENDING&mode="+mode).header("Authorization",platform))
                .andExpect(status().isOk()).andExpect(jsonPath("$.pending").value(1))
                .andExpect(jsonPath("$.delivered").value(111))
                .andExpect(jsonPath("$.events.length()").value(1))
                .andExpect(jsonPath("$.events[0].id").value(2))
                .andExpect(jsonPath("$.hasMore").value(false));
        }
        mvc.perform(get("/api/platform/events?kind=REPORT&from=2026-06-10&to=2026-06-10&size=10&page=11")
                .header("Authorization",platform)).andExpect(status().isOk())
            .andExpect(jsonPath("$.events[0].id").value(13))
            .andExpect(jsonPath("$.events[0].receiver").value("fixture"))
            .andExpect(jsonPath("$.hasMore").value(true));
        mvc.perform(get("/api/platform/events?kind=REPORT&size=10&page=12").header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.events.length()").value(2))
            .andExpect(jsonPath("$.events[1].id").value(2))
            .andExpect(jsonPath("$.hasMore").value(false));
        mvc.perform(get("/api/platform/events?kind=NOTICE").header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.events.length()").value(0));
        mvc.perform(get("/api/platform/events?from=2026-06-11").header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.delivered").value(0));
        mvc.perform(get("/api/platform/events?q=trace-113").header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.events[0].orderId").value(113));
        mvc.perform(get("/api/platform/events?orderId=1").header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.order.cardId").value(1))
            .andExpect(jsonPath("$.events.length()").value(0));
        for (String invalid : new String[]{"status=OTHER","kind=BAD","size=101","page=0","from=2026-01-02&to=2026-01-01"})
            mvc.perform(get("/api/platform/events?"+invalid).header("Authorization",platform))
                .andExpect(status().isBadRequest());
    }

    private static final String REPORT="/api/platform/reports/1/";
    private static final String DATE="?day=2026-06-10";

    @Test void rebuildSeparatesBacklogAndRetainsHistoricalSales() throws Exception {
        db.sql("UPDATE daily_sales SET n=7, amount=9 WHERE shop_id=1").update();
        mvc.perform(get(REPORT+"check"+DATE).header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.consistent").value(false))
            .andExpect(jsonPath("$.sales.orders").value(112))
            .andExpect(jsonPath("$.deferred.orders").value(1))
            .andExpect(jsonPath("$.expected.amount").value(9768));
        mvc.perform(post(REPORT+"rebuild"+DATE).header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.consistent").value(true))
            .andExpect(jsonPath("$.before.amount").value(9))
            .andExpect(jsonPath("$.after.amount").value(9768));
        assertEquals(1, db.sql("SELECT COUNT(*) FROM audit WHERE action='REPORT_REBUILD'").query(Integer.class).single());
        mvc.perform(post("/api/platform/reports/2/rebuild?day=2026-06-09").header("Authorization",platform))
            .andExpect(status().isOk()).andExpect(jsonPath("$.after.amount").value(398))
            .andExpect(jsonPath("$.deferred.orders").value(0));
        String token=Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,101,UTC_TIMESTAMP()+INTERVAL 1 HOUR)").param(Auth.digest(token)).update();
        mvc.perform(post(REPORT+"rebuild"+DATE).header("Authorization","Bearer "+token))
            .andExpect(status().isForbidden());
    }

    @Test void inFlightReportAndNewOrderCanCommitAlongsideRebuild() throws Exception {
        db.sql("DELETE FROM daily_sales WHERE shop_id=1").update();
        var lockHeld = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var transactions = new TransactionTemplate(tx);
        try (var workers=Executors.newVirtualThreadPerTaskExecutor()) {
            // Keep the rebuild transaction open after rewriting the daily row. New orders can
            // commit. Consumers waiting on that row must each add exactly one amount afterwards.
            var rebuild = workers.submit(() -> transactions.executeWithoutResult(status -> {
                try {
                    mvc.perform(post(REPORT+"rebuild"+DATE).header("Authorization",platform))
                        .andExpect(status().isOk()).andExpect(jsonPath("$.after.orders").value(111));
                    lockHeld.countDown();
                    assertTrue(release.await(30,TimeUnit.SECONDS));
                } catch (Exception e) {
                    throw new AssertionError(e);
                }
            }));
            try {
                assertTrue(lockHeld.await(20,TimeUnit.SECONDS));
                transactions.executeWithoutResult(status -> {
                    db.sql("""
                        INSERT INTO orders(id,member_id,consumer_id,request_id,product_id,shop_id,name,type,price,uses,days,purchased_at)
                        VALUES(114,1,101,'new-order',1,1,'测试','SINGLE',88,1,1,'2026-06-10 10:01:00')
                        """).update();
                    store.enqueue(114,"new-order");
                });
                long newer=db.sql("SELECT id FROM sale_events WHERE order_id=114 AND kind='REPORT'").query(Long.class).single();
                var first=workers.submit(() -> store.apply(2,"REPORT"));
                var second=workers.submit(() -> store.apply(newer,"REPORT"));
                assertThrows(TimeoutException.class,() -> first.get(250,TimeUnit.MILLISECONDS));
                release.countDown();
                rebuild.get(20,TimeUnit.SECONDS);
                first.get(20,TimeUnit.SECONDS);
                second.get(20,TimeUnit.SECONDS);
                store.apply(newer,"REPORT");
                mvc.perform(get(REPORT+"check"+DATE).header("Authorization",platform))
                    .andExpect(status().isOk()).andExpect(jsonPath("$.consistent").value(true))
                    .andExpect(jsonPath("$.after.orders").value(113))
                    .andExpect(jsonPath("$.after.amount").value(9944));
            } finally {
                release.countDown();
            }
        }
    }
}
