package hub;

import java.time.LocalDateTime;
import java.util.TreeMap;
import java.util.List;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import static org.mockito.Mockito.doReturn;
import java.util.concurrent.atomic.AtomicBoolean;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.*;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.*;
import org.testcontainers.mysql.MySQLContainer;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** 独立 MySQL，测试本身不开事务。先安装第一轮表，再由应用正常升级。 */
@SpringBootTest(properties={"climb.relay=false","climb.cache.enabled=false",
    "spring.kafka.listener.auto-startup=false","spring.kafka.admin.auto-create=false"})
@AutoConfigureMockMvc
class CheckoutIT {
    static final MySQLContainer MYSQL = new MySQLContainer("mysql:8.4")
        .withDatabaseName("climbhub_reference_upgrade").withLabel("project","climbhub-reference");

    @DynamicPropertySource static void configure(DynamicPropertyRegistry props) {
        MYSQL.start();
        String url = MYSQL.getJdbcUrl() + (MYSQL.getJdbcUrl().contains("?") ? "&" : "?")
                + "allowPublicKeyRetrieval=true&sslMode=DISABLED";
        var legacy = Flyway.configure().dataSource(url, MYSQL.getUsername(), MYSQL.getPassword())
                .target("6").load();
        assertEquals(6, legacy.migrate().migrationsExecuted);
        props.add("spring.datasource.url", () -> url);
        props.add("spring.datasource.username", MYSQL::getUsername);
        props.add("spring.datasource.password", MYSQL::getPassword);
    }

    @AfterAll static void stop() { MYSQL.stop(); }
    @Autowired MockMvc mvc;
    @MockitoSpyBean Timebox clock;
    @Autowired JdbcClient db;
    @Autowired ConfigurableTransactionManager transactions;

    @Test void upgradeRetainsBalanceAndBackfillsSalesWithoutSendingHistoricalNotices() {
        assertEquals("seed-jiangwan/5/2/1/398/1", db.sql("""
            SELECT CONCAT_WS('/',o.request_id,c.remaining,s.shop_id,d.n,d.amount,p.sold)
            FROM orders o JOIN cards c ON c.order_id=o.id JOIN card_scope s ON s.card_id=c.id
            JOIN products p ON p.id=o.product_id
            JOIN daily_sales d ON d.shop_id=o.shop_id AND d.sales_day=DATE(o.purchased_at)
            WHERE o.id=1 AND NOT EXISTS (SELECT 1 FROM sale_events WHERE order_id=1)
            """).query(String.class).single());
    }

    private record Snapshot(int members, int sold, int orders, int cards, int scopes, int notices,
                            int reports, int audits) {}
    private Snapshot snapshot() {
        return db.sql("""
            SELECT (SELECT COUNT(*) FROM members WHERE consumer_id=102) members,
                   (SELECT sold FROM products WHERE id=1) sold,
                   (SELECT COUNT(*) FROM orders WHERE consumer_id=102) orders,
                   (SELECT COUNT(*) FROM cards WHERE order_id<>1) cards,
                   (SELECT COUNT(*) FROM card_scope WHERE card_id<>1) scopes,
                   (SELECT COUNT(*) FROM sale_events WHERE kind='NOTICE') notices,
                   (SELECT COUNT(*) FROM sale_events WHERE kind='REPORT') reports,
                   (SELECT COUNT(*) FROM audit WHERE action='MOCK_PAY') audits
            """).query(Snapshot.class).single();
    }

    @Test void abortAfterBothEventsThenRetryAndReplay() throws Exception {
        db.sql("UPDATE products SET stock=1 WHERE id=1").update();
        String token = Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,102,UTC_TIMESTAMP()+INTERVAL 1 HOUR)")
                .param(Auth.digest(token)).update();
        var request = post("/api/pay").header("Authorization", "Bearer " + token)
                .contentType("application/json").content("""
                   {"productId":1,"revision":1,"price":88,"requestId":"commit-probe"}
                   """);
        var before = snapshot();
        assertEquals(0, before.members());
        var written = new Snapshot(1,1,1,before.cards()+1,before.scopes()+2,
                before.notices()+1,before.reports()+1,before.audits()+1);
        var reached = new AtomicBoolean();
        // 在实际付款事务提交前从同一 JDBC 连接观察所有写入，然后抛业务异常。
        var veto = new TransactionExecutionListener() {
            @Override public void beforeCommit(TransactionExecution tx) {
                if (!tx.getTransactionName().endsWith("CommerceCheckout.ordinary")) return;
                assertEquals(written, snapshot());
                reached.set(true);
                throw new Fault(409, "提交前取消本次模拟付款");
            }
        };
        transactions.addListener(veto);
        try {
            mvc.perform(request).andExpect(status().isConflict())
                    .andExpect(jsonPath("$.message").value("提交前取消本次模拟付款"));
        } finally {
            transactions.getTransactionExecutionListeners().remove(veto);
        }
        assertTrue(reached.get());
        assertEquals(before, snapshot());
        mvc.perform(request).andExpect(status().isOk()).andExpect(jsonPath("$.replay").value(false))
                .andExpect(jsonPath("$.card.remaining").value(1));
        assertEquals(written, snapshot());
        long card = db.sql("SELECT c.id FROM cards c JOIN orders o ON o.id=c.order_id WHERE o.consumer_id=102")
                .query(Long.class).single();
        mvc.perform(request).andExpect(status().isOk()).andExpect(jsonPath("$.replay").value(true))
                .andExpect(jsonPath("$.card.id").value((int)card));
        assertEquals(written, snapshot());
        assertEquals(List.of(1L,2L), db.sql("SELECT shop_id FROM card_scope WHERE card_id=? ORDER BY shop_id")
                .param(card).query(Long.class).list());
    }

    private String session(long account) {
        String token = Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,?,UTC_TIMESTAMP()+INTERVAL 1 HOUR)")
                .params(Auth.digest(token), account).update();
        return "Bearer " + token;
    }

    private void submit(String actor, String route, String body, int expected) throws Exception {
        mvc.perform(post("/api/" + route).header("Authorization", actor)
                .contentType("application/json").content(body)).andExpect(status().is(expected));
    }

    private long purchase(int product, int price) throws Exception {
        String request = Auth.secret(16);
        submit(session(101), "pay", """
            {"productId":%d,"price":%d,"requestId":"%s"}
            """.formatted(product,price,request), 200);
        return db.sql("SELECT c.id FROM cards c JOIN orders o ON o.id=c.order_id WHERE o.request_id=?")
                .param(request).query(Long.class).single();
    }

    private void verify(String staff, int shop, long card, int status) throws Exception {
        submit(staff, "merchant/" + shop + "/verify", """
            {"cardId":%d,"requestId":"%s"}
            """.formatted(card,Auth.secret(16)), status);
    }

    @Test void undoOutOfOrderRecomputesRealActivationInstants() throws Exception {
        var base = LocalDateTime.parse("2026-06-10T10:00");
        var staff = session(2);
        for (int[] permutation : List.of(new int[]{1,0,2}, new int[]{2,1,0})) {
            doReturn(base).when(clock).now();
            long card = purchase(2,368);
            var active = new TreeMap<Integer,LocalDateTime>();
            for (int i=0; i<3; i++) {
                active.put(i, base.plusDays(i));
                doReturn(active.get(i)).when(clock).now();
                verify(staff, 1+i%2, card, 200);
            }
            var visits = db.sql("SELECT id FROM visits WHERE card_id=? ORDER BY used_at").param(card)
                    .query(Long.class).list();
            for (int i : permutation) {
                submit(staff, "merchant/" + (1+i%2) + "/reverse", """
                    {"visitId":%d,"reason":"演示纠错"}
                    """.formatted(visits.get(i)), 200);
                active.remove(i);
                var actual = db.sql("SELECT remaining,activated_at FROM cards WHERE id=?").param(card)
                        .query((rs,row) -> new State(rs.getInt(1),rs.getObject(2,LocalDateTime.class))).single();
                assertEquals(new State(5-active.size(), active.isEmpty() ? null : active.firstEntry().getValue()), actual);
            }
        }
    }
    private record State(int remaining, LocalDateTime activatedAt) {}

    @Test void activeCountAndTimePassesExpireAtExclusiveEnd() throws Exception {
        var start = LocalDateTime.parse("2026-06-10T10:00");
        var staff = session(11);
        for (int product : List.of(2,3)) {
            doReturn(start).when(clock).now();
            long card = purchase(product, product==2 ? 368 : 498);
            verify(staff, 1, card, 200);
            var end = start.plusDays(product==2 ? 90 : 30);
            doReturn(end.minusNanos(1000)).when(clock).now();
            verify(staff, 1, card, 200);
            doReturn(end).when(clock).now();
            verify(staff, 1, card, 409);
            assertEquals(2, db.sql("SELECT COUNT(*) FROM visits WHERE card_id=?").param(card).query(Integer.class).single());
            assertEquals(product==2 ? 3 : null, db.sql("SELECT remaining FROM cards WHERE id=?")
                    .param(card).query(Integer.class).optional().orElse(null));
        }
    }
    @Test
    @org.springframework.transaction.annotation.Transactional
    void compactListDoesNotExpandCrossShopInventory() throws Exception {
        for (int i=1; i<=25; i++) {
            db.sql("""
                INSERT INTO shops(org_id,name,city,address,lat,lng,published)
                VALUES (1,?,'样本城','测试',30.25,120.16,1)
                """).param("长名称演示岩馆劳动路分馆"+i).update();
        }
        for(int i=0; i<11; i++) {
            db.sql("""
                INSERT INTO products(shop_id,name,type,price,uses,days,enabled)
                SELECT id,'通用票','SINGLE',?,1,30,? FROM shops WHERE city='样本城'
                """).params(i+60,i!=0).update();
        }
        db.sql("""
            INSERT INTO product_scope(product_id,shop_id)
            SELECT p.id,s.id FROM products p JOIN shops owner ON owner.id=p.shop_id
            CROSS JOIN shops s WHERE s.city='样本城' AND owner.city='样本城'
            """).update();
        var get = org.springframework.test.web.servlet.request.MockMvcRequestBuilders
                .get("/api/public/shops").param("city","样本城").param("size","25");
        byte[] full=mvc.perform(get).andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(25))
                .andExpect(jsonPath("$[0].products.length()").value(10))
                .andExpect(jsonPath("$[0].minPrice").value(61))
                .andReturn().getResponse().getContentAsByteArray();
        byte[] compact=mvc.perform(get.param("compact","true")).andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(25))
                .andExpect(jsonPath("$[0].minPrice").value(61))
                .andReturn().getResponse().getContentAsByteArray();
        System.out.printf("shop-list bytes full=%d compact=%d%n",full.length,compact.length);
        assertTrue(full.length>262144);
        assertTrue(compact.length<32768);
    }
}
