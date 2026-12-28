package hub;

import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.*;
import org.springframework.test.web.servlet.MockMvc;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** Separate throwaway MySQL. Redis and Kafka are exercised with the packaged servers elsewhere. */
@SpringBootTest(properties={"climb.relay=false","demo.login=false","climb.cache.enabled=false",
    "spring.kafka.listener.auto-startup=false","spring.kafka.admin.auto-create=false"})
@AutoConfigureMockMvc(print=org.springframework.boot.webmvc.test.autoconfigure.MockMvcPrint.NONE)
class SecurityIT {
    @DynamicPropertySource static void configure(DynamicPropertyRegistry props) {
        IntegrationDatabase.SECURITY.bind(props);
    }

    @Autowired MockMvc mvc;
    @Autowired JdbcClient db;

    @Autowired GuideAccess access;
    @Autowired Commerce commerce;

    @Test
    @org.springframework.transaction.annotation.Transactional
    void onlyCurrentlyLiveCardsUseTheProjectionBudget() {
        db.sql("""
            INSERT INTO orders(member_id,consumer_id,request_id,product_id,shop_id,name,type,price,days,purchased_at)
            WITH RECURSIVE nums(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM nums WHERE i<257)
            SELECT 1,101,CONCAT('budget-',i),3,1,'历史时间卡','TIME',498,30,'2025-01-01' FROM nums
            """).update();
        db.sql("""
            INSERT INTO cards(order_id,activate_by,activated_at)
            SELECT id,'2025-02-01','2025-01-02' FROM orders WHERE request_id LIKE 'budget-%'
            """).update();
        db.sql("INSERT INTO card_scope SELECT c.id,1 FROM cards c JOIN orders o ON c.order_id=o.id WHERE o.request_id LIKE 'budget-%'").update();
        var at=java.time.LocalDateTime.parse("2026-06-11T15:00");
        assertEquals(1,commerce.benefits(101,at,"turn").size());
        db.sql("UPDATE cards SET activated_at='2026-06-10',activate_by='2026-06-11' WHERE activated_at IS NOT NULL LIMIT 255").update();
        assertEquals(256,commerce.benefits(101,at,"turn").size());
        db.sql("UPDATE cards SET activated_at='2026-06-10',activate_by='2026-06-11' WHERE activated_at<'2026-01-01' LIMIT 1").update();
        assertEquals(409,assertThrows(Fault.class,()->commerce.benefits(101,at,"turn")).status);
    }

    @Test void recoveredCardConstraintCannotMintAnotherGrant() {
        for (int version: new int[]{1,2}) {
            var turn=access.begin(null,null,false,false,version);
            try {
                access.recover(turn,JSON.readTree("""
                    {"plan":{"card":true,"remaining":5},"turns":1,"pay":"required","kind":"COUNT","opted_in":true}
                    """),version==2);
                var next=access.begin(turn.conversationId(),null,false,false,version);
                assertNull(next.grant());
                assertFalse(next.memory().path("opted_in").asBoolean());
                assertFalse(next.memory().path("plan").has("remaining"));
                if (version==1) assertTrue(next.memory().path("plan").path("card").asBoolean());
                else {
                    assertEquals("required",next.memory().path("pay").asString());
                    assertEquals("COUNT",next.memory().path("kind").asString());
                }
            } finally { access.forget(turn.conversationId(),null); }
        }
    }

    @Test void freshThreadStartsAtOneAndSupersededGuestCannotCommit() {
        var first=access.begin(null,null,false,false,1);
        try {
            assertEquals(1L,first.revision());
            assertTrue(first.memory().isEmpty());
            assertNull(first.grant());
            var next=access.begin(first.conversationId(),null,false,false,1);
            assertEquals(2L,next.revision());
            assertThrows(Fault.class,()->access.complete(first,first.memory()));
            access.complete(next,next.memory());
            assertEquals(3L,db.sql("SELECT revision FROM guide_threads WHERE digest=?")
                    .param(first.key()).query(Long.class).single());
        } finally {
            access.forget(first.conversationId(),null);
        }
    }

    @Test void probesAreAnonymousAndPrivateTimingsStayDisabledInNormalMode() throws Exception {
        for (var path:new String[]{"/api/live","/api/health"}) {
            mvc.perform(get(path).header("X-Lab-Id","00000000-0000-0000-0000-000000000001"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.ok").value(true))
                .andExpect(header().exists("X-Instance")).andExpect(header().doesNotExist("Server-Timing"));
        }
    }

    @Test void noDemoOrGuessing() throws Exception {
        for(int i=0;i<9;i++) {
            String login=i%2==0?"User1":"user1";
            mvc.perform(post("/api/login").contentType("application/json").content("{\"username\":\""+login+"\"}"))
                .andExpect(status().is(i<8?401:429)).andExpect(jsonPath("$.traceId").isString());
        }
        assertEquals(0,db.sql("SELECT COUNT(*) FROM sessions").query(Integer.class).single());
    }

    @Test void filterAndExpiry() throws Exception {
        String token=Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,102,UTC_TIMESTAMP()+INTERVAL 1 HOUR)").param(Auth.digest(token)).update();
        try {
            String header="Bearer "+token;
            mvc.perform(get("/api/platform/events")).andExpect(status().isUnauthorized());
            mvc.perform(get("/api/platform/events").header("Authorization",header))
                .andExpect(status().isForbidden()).andExpect(header().exists("X-Request-Id"));
            mvc.perform(get("/api/me").header("Authorization",header)).andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(102));
            db.sql("UPDATE sessions SET expires_at=UTC_TIMESTAMP()-INTERVAL 1 SECOND").update();
            mvc.perform(get("/api/me").header("Authorization",header)).andExpect(status().isUnauthorized());
        } finally {
            db.sql("DELETE FROM sessions WHERE digest=?").param(Auth.digest(token)).update();
        }
    }

    @Test void publicPagingAndValidation() throws Exception {
        mvc.perform(get("/api/public/shops").param("size","1").param("page","2"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
        mvc.perform(get("/api/public/shops").param("size","101")).andExpect(status().isBadRequest());
    }

    @Test void guideSummaryMatchesCandidateAndAnExpiredReadCannotBecomeARecommendation() throws Exception {
        String path="/api/public/shops";
        String start="2026-06-11T15:00", end="2026-06-11T16:00";
        var list=mvc.perform(get(path).param("city","杭州").param("size","1")
                .param("at",start).param("until",end))
            .andExpect(status().isOk()).andExpect(header().string("X-Has-More","true"))
            .andExpect(jsonPath("$[0].walls").isArray()).andExpect(jsonPath("$[0].products").doesNotExist())
            .andReturn().getResponse();
        var mapper=tools.jackson.databind.json.JsonMapper.builder().build();
        var candidate=mapper.readTree(list.getContentAsByteArray()).get(0);
        String detail=path+"/"+candidate.get("id").asLong();
        var summary=mvc.perform(get(detail).param("summary","true").param("at",start).param("until",end))
            .andExpect(status().isOk()).andReturn().getResponse();
        assertEquals(candidate,mapper.readTree(summary.getContentAsByteArray()));
        mvc.perform(get(detail)).andExpect(status().isOk()).andExpect(jsonPath("$.products").isArray());
        for (var route:java.util.List.of(path,detail)) {
            var request=get(route).header("X-Guide-Read-Until-Ms","1700000000000")
                .header("X-Request-Id",java.util.UUID.randomUUID().toString())
                .header("X-Guide-Read-Id","0123456789abcdef0123456789abcdef");
            if (route.equals(detail)) request.param("summary","true");
            mvc.perform(request).andExpect(status().isRequestTimeout()).andExpect(jsonPath("$.traceId").isString());
        }
        // 伪造子读头不能扩大授权。
        mvc.perform(get("/api/guide/benefits").param("at",start).header("X-Guide-Read-Id","0123456789abcdef0123456789abcdef"))
            .andExpect(status().isUnauthorized());
    }

    @Test void guideCapabilityIsReadOnlyAndShortLived() throws Exception {
        String login=Auth.secret(32), thread=Auth.secret(32), grant=Auth.secret(32);
        String owner=Auth.digest(login), key=Auth.digest(thread), capability=Auth.digest(grant);
        db.sql("INSERT INTO sessions VALUES(?,101,UTC_TIMESTAMP()+INTERVAL 1 HOUR)").param(owner).update();
        try {
            db.sql("""
                INSERT INTO guide_threads (digest,owner_digest,summary,expires_at)
                VALUES(?,?,JSON_OBJECT(),UTC_TIMESTAMP()+INTERVAL 10 MINUTE)
                """).params(key,owner).update();
            db.sql("INSERT INTO guide_grants VALUES (?,?,UTC_TIMESTAMP()+INTERVAL 35 SECOND)")
                .params(capability,key).update();
            String route="/api/guide/cards", at="2026-06-11T15:00", bearer="Bearer "+grant;
            mvc.perform(get(route).param("at",at).header("Authorization",bearer))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].shopIds[0]").value(2))
                .andExpect(jsonPath("$[0].id").doesNotExist())
                .andExpect(jsonPath("$[0].memberId").doesNotExist());
            String extended="/api/guide/benefits";
            mvc.perform(get(extended).param("at",at).header("Authorization",bearer))
                .andExpect(status().isForbidden());
            db.sql("UPDATE guide_threads SET version=2 WHERE digest=?").param(key).update();
            mvc.perform(get(extended).param("at",at).header("Authorization",bearer))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].type").value("COUNT"))
                .andExpect(jsonPath("$[0].key").isString()).andExpect(jsonPath("$[0].id").doesNotExist());
            mvc.perform(get(extended).param("at",at).param("userId","102").header("Authorization",bearer))
                .andExpect(status().isBadRequest());
            mvc.perform(get("/api/guide/preferences").header("Authorization",bearer))
                .andExpect(status().isUnauthorized());
            mvc.perform(get(route).param("at",at).header("Authorization",bearer))
                .andExpect(status().isForbidden());
            mvc.perform(get(extended).param("at",at).header("Authorization",bearer)
                .header("X-Guide-Read-Until-Ms","1700000000000")
                .header("X-Request-Id",java.util.UUID.randomUUID().toString())
                .header("X-Guide-Read-Id","0123456789abcdef0123456789abcdef"))
                .andExpect(status().isRequestTimeout());
            db.sql("UPDATE guide_threads SET version=1 WHERE digest=?").param(key).update();
            mvc.perform(get(route).param("at",at).param("userId","102").header("Authorization",bearer))
                .andExpect(status().isBadRequest());
            mvc.perform(get(route).param("at",at,at).header("Authorization",bearer))
                .andExpect(status().isBadRequest());
            mvc.perform(get(route).param("at",at).header("Authorization","Bearer "+login))
                .andExpect(status().isForbidden());
            mvc.perform(post("/api/pay").header("Authorization",bearer).contentType("application/json")
                .content("{\"productId\":1,\"price\":88,\"requestId\":\"scope-check\"}"))
                .andExpect(status().isUnauthorized());
            db.sql("UPDATE guide_grants SET expires_at=UTC_TIMESTAMP() WHERE digest=?").param(capability).update();
            mvc.perform(get(route).param("at",at).header("Authorization",bearer))
                .andExpect(status().isForbidden());
            db.sql("UPDATE guide_grants SET expires_at=UTC_TIMESTAMP()+INTERVAL 1 MINUTE WHERE digest=?")
                .param(capability).update();
            db.sql("UPDATE guide_threads SET expires_at=UTC_TIMESTAMP() WHERE digest=?").param(key).update();
            mvc.perform(get(route).param("at",at).header("Authorization",bearer))
                .andExpect(status().isForbidden());
            db.sql("UPDATE guide_threads SET expires_at=UTC_TIMESTAMP()+INTERVAL 1 MINUTE WHERE digest=?")
                .param(key).update();
            mvc.perform(post("/api/logout").header("Authorization","Bearer "+login)).andExpect(status().isOk());
            assertEquals(0,db.sql("SELECT COUNT(*) FROM guide_grants WHERE digest=?")
                .param(capability).query(Integer.class).single());
            mvc.perform(get(route).param("at",at).header("Authorization",bearer))
                .andExpect(status().isForbidden());
        } finally {
            db.sql("DELETE FROM sessions WHERE digest=?").param(owner).update();
        }
    }

    @Test
    @org.springframework.transaction.annotation.Transactional
    void discoveryCapacityAndPagination() throws Exception {
        db.sql("""
            INSERT INTO shops(id,org_id,name,city,address,lat,lng,published,facilities)
            WITH RECURSIVE nums(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM nums WHERE i<25)
            SELECT 500+i,1,CONCAT('高山攀岩中心 · 演示馆 ',i),'临城','试验路',30.25,120.16,1,'租鞋' FROM nums
            """).update();
        db.sql("""
            INSERT INTO products(shop_id,name,type,price,uses,days,enabled)
            WITH RECURSIVE nums(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM nums WHERE i<11)
            SELECT s.id,CONCAT('单次票 ',i),'SINGLE',50+i,1,1,1 FROM shops s CROSS JOIN nums WHERE s.city='临城'
            """).update();
        int scopes=db.sql("""
            INSERT INTO product_scope SELECT p.id,s.id FROM products p CROSS JOIN shops s
            WHERE p.shop_id BETWEEN 501 AND 525 AND s.city='临城'
            """).update();
        assertEquals(25*11*25,scopes);
        var first=mvc.perform(get("/api/public/shops").param("city","临城").param("size","25"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(25)).andReturn().getResponse();
        int bytes=first.getContentAsByteArray().length;
        System.out.println("Discovery fixture shops=25 products=275 scopes="+scopes+" listBytes="+bytes);
        assertTrue(bytes<256*1024, "guide wire limit exceeded, bytes="+bytes);
        assertEquals("false",first.getHeader("X-Has-More"));
        mvc.perform(get("/api/public/shops").param("city","临城市").param("size","12"))
            .andExpect(status().isOk()).andExpect(header().string("X-Has-More","true"))
            .andExpect(jsonPath("$[0].products").doesNotExist()).andExpect(jsonPath("$[0].notice").doesNotExist())
            .andExpect(jsonPath("$[0].id").value(501)).andExpect(jsonPath("$[11].id").value(512))
            .andExpect(jsonPath("$[0].minPrice").value(51));
        mvc.perform(get("/api/public/shops").param("city","临城").param("size","12").param("page","3"))
            .andExpect(status().isOk()).andExpect(header().string("X-Has-More","false"))
            .andExpect(jsonPath("$.length()").value(1)).andExpect(jsonPath("$[0].id").value(525));
        // Sold out, hidden, disabled and non-SINGLE offers do not set the displayed floor or pass maxPrice.
        db.sql("UPDATE products SET stock=0 WHERE price=51 AND shop_id=501").update();
        db.sql("UPDATE products SET hidden=1 WHERE price=52 AND shop_id=501").update();
        db.sql("UPDATE products SET enabled=0 WHERE price=53 AND shop_id=501").update();
        db.sql("UPDATE products SET type='COUNT' WHERE price=54 AND shop_id=501").update();
        mvc.perform(get("/api/public/shops").param("city","临城").param("maxPrice","54").param("km","1"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(24)).andExpect(jsonPath("$[0].id").value(502));
        mvc.perform(get("/api/public/shops/501").param("summary","true"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.minPrice").value(55))
            .andExpect(jsonPath("$.products").doesNotExist());
        mvc.perform(get("/api/public/shops/501"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.minPrice").value(55))
            .andExpect(jsonPath("$.products.length()").value(9)).andExpect(jsonPath("$.products[0].shopIds.length()").value(25));
    }

    private static final tools.jackson.databind.json.JsonMapper JSON=tools.jackson.databind.json.JsonMapper.builder().build();
    private static final java.util.Set<String> COMPACT_FIELDS=java.util.Set.of(
        "id","name","city","facilities","distanceKm","status","hours","minPrice","walls");

    private void sameFacts(tools.jackson.databind.JsonNode summary,tools.jackson.databind.JsonNode compact) {
        assertEquals(COMPACT_FIELDS.size(),compact.size());
        for (String field : COMPACT_FIELDS) {
            assertTrue(compact.has(field),field);
            assertEquals(summary.get(field),compact.get(field),field);
        }
    }

    private tools.jackson.databind.JsonNode compareVisit(int shop,String at,String until) throws Exception {
        String path="/api/public/shops/"+shop;
        var summary=mvc.perform(get(path).param("at",at).param("until",until).param("summary","true"))
            .andExpect(status().isOk()).andReturn().getResponse();
        var compact=mvc.perform(get(path).param("at",at).param("until",until).param("compact","true"))
            .andExpect(status().isOk()).andReturn().getResponse();
        var view=JSON.readTree(compact.getContentAsByteArray());
        sameFacts(JSON.readTree(summary.getContentAsByteArray()),view);
        return view;
    }

    @Test
    @org.springframework.transaction.annotation.Transactional
    void compactProjectsTheSameCalendarWallsAndFloorAcrossPages() throws Exception {
        String path="/api/public/shops";
        for (String route : java.util.List.of(path,path+"/1"))
            mvc.perform(get(route).param("summary","true").param("compact","true"))
                .andExpect(status().isBadRequest());
        db.sql("""
            INSERT INTO shops(id,org_id,name,city,address,lat,lng,published,facilities)
            WITH RECURSIVE nums(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM nums WHERE i<201)
            SELECT 700+i,1,CONCAT('分页馆',i),'雁城','实验路',30.25,120.16,0,IF(i=26,'停车场','')
            FROM nums
            """).update();
        db.sql("INSERT INTO walls VALUES(8001,726,'缓板','抱石','平衡')").update();
        String ranges=java.util.stream.IntStream.rangeClosed(4,19)
            .mapToObj(n->"%02d:00-%02d:30".formatted(n,n)).collect(java.util.stream.Collectors.joining(","));
        db.sql("INSERT INTO schedule_rules VALUES(726,'3','20:00-03:00'),(726,'4',?)").param(ranges).update();
        db.sql("""
            INSERT INTO events(shop_id,wall_id,start_at,end_at,reason) VALUES
              (726,8001,'2026-06-09 13:00','2026-06-09 16:00','旧线'),
              (726,8001,'2026-06-11 01:00','2026-06-11 03:00','换线'),
              (726,NULL,'2026-06-11 10:00','2026-06-11 10:30','闭馆')
            """).update();
        db.sql("""
            INSERT INTO products(shop_id,name,type,price,uses,days,enabled,hidden,stock) VALUES
            (726,'售罄','SINGLE',21,1,1,1,0,0),(726,'下架','SINGLE',22,1,1,0,0,NULL),
            (726,'隐藏','SINGLE',23,1,1,1,1,NULL),(726,'可售','SINGLE',24,1,1,1,0,1)
            """).update();
        String at="2026-06-11T01:00",until="2026-06-11T03:00";
        for (int n : new int[]{25,26,200,201}) {
            db.sql("UPDATE shops SET published=1 WHERE city='雁城' AND id<=?").param(700+n).update();
            int page=(n-1)/25+1;
            for (int p=1;p<=page;p++) {
                var results=new java.util.ArrayList<tools.jackson.databind.JsonNode>();
                for (String projection : java.util.List.of("summary","compact")) {
                    var response=mvc.perform(get(path).param("city","雁城").param("at",at).param("until",until)
                            .param("page",""+p).param("size","25").param(projection,"true"))
                        .andExpect(status().isOk()).andExpect(header().string("X-Has-More",""+(p<page)))
                        .andReturn().getResponse();
                    var rows=JSON.readTree(response.getContentAsByteArray());
                    assertEquals(Math.min(25,n-25*(p-1)),rows.size());
                    results.add(rows);
                }
                for (int i=0;i<results.getFirst().size();i++) {
                    var row=results.getLast().get(i);
                    sameFacts(results.getFirst().get(i),row);
                    int id=701+(p-1)*25+i;
                    assertEquals(id,row.path("id").asInt());
                    if (id==726) {
                        assertEquals(compareVisit(id,at,until),row);
                        assertEquals(24,row.path("minPrice").asInt());
                        assertEquals(17,row.path("hours").size());
                        assertEquals("OPEN",row.path("status").asString());
                        var wall=row.path("walls").get(0);
                        assertEquals("RESET",wall.path("status").asString());
                        assertTrue(wall.path("lastReset").asString().startsWith("2026-06-09T16:00"));
                    } else assertEquals("UNKNOWN",row.path("status").asString());
                }
            }
        }
        var overnight=compareVisit(726,"2026-06-10T23:00",at);
        assertEquals("OPEN",overnight.path("walls").get(0).path("status").asString());
        assertEquals("CLOSED",compareVisit(726,"2026-06-11T10:00","2026-06-11T10:30").path("status").asString());
        db.sql("INSERT INTO schedule_rules VALUES(726,'2026-06-11','')").update();
        assertEquals("CLOSED",compareVisit(726,at,until).path("status").asString());
        // Tie after rounding to 0.00 km, but raw distance must win over shop ID.
        db.sql("UPDATE shops SET lat=30.25001 WHERE id=701").update();
        for (String projection : java.util.List.of("summary","compact"))
            mvc.perform(get(path).param("city","雁城").param("page","9").param("size","25").param(projection,"true"))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].id").value(701))
                .andExpect(jsonPath("$[0].distanceKm").value(0.0));
    }

    @Test void recoveryKeepsOnlyExplicitConstraintsAndDoesNotRenewConsent() throws Exception {
        var first=access.begin(null,null,false,false,2);
        try {
            assertThrows(Fault.class,()->access.begin(first.conversationId(),null,false,false,1));
            access.complete(first,JSON.readTree("""
                {"plan":{"city":"杭州","card":true},"revoked":true}
                """));
            var next=access.begin(first.conversationId(),null,false,false,2);
            var intent=JSON.readTree("""
                {"plan":{"city":"杭州","day":"2026-06-11","budget":100,"card":true,"remaining":3},
                 "turns":2,"pay":"required","selected":2,"previous":[2],"quoted_total":10,
                 "opted_in":true,"revoked":false,"grant":"invalid"}
                """);
            assertTrue(access.recover(next,intent,true));
            assertThrows(Fault.class,()->access.recover(next,intent,true));
            var restored=access.begin(first.conversationId(),null,false,false,2);
            assertNull(restored.grant());
            assertEquals(JSON.readTree("""
                {"plan":{"city":"杭州","day":"2026-06-11","budget":100},"turns":2,
                 "revoked":true,"opted_in":false}
                """),restored.memory());
        } finally {
            access.forget(first.conversationId(),null);
        }
    }

    @Test
    @org.springframework.transaction.annotation.Transactional
    void preferencesAreExplicitAndPrivate() throws Exception {
        String path="/api/guide/preferences";
        String login=Auth.secret(32),other=Auth.secret(32),manager=Auth.secret(32);
        db.sql("""
            INSERT INTO sessions VALUES(?,101,UTC_TIMESTAMP()+INTERVAL 1 HOUR),
                (?,102,UTC_TIMESTAMP()+INTERVAL 1 HOUR),(?,11,UTC_TIMESTAMP()+INTERVAL 1 HOUR)
            """).params(Auth.digest(login),Auth.digest(other),Auth.digest(manager)).update();
        String profile="""
            {"enabled":true,"city":"杭州","grade":"V3","sport":"抱石","goal":"平衡","budget":100,
             "avoidOverhang":false,"parking":true}
            """;
        mvc.perform(get(path)).andExpect(status().isUnauthorized());
        mvc.perform(put(path).header("Authorization","Bearer "+manager).contentType("application/json").content(profile))
            .andExpect(status().isForbidden());
        String owner="Bearer "+login;
        mvc.perform(put(path).header("Authorization",owner).contentType("application/json").content(profile.replace("杭州","123")))
            .andExpect(status().isBadRequest());
        mvc.perform(put(path).header("Authorization",owner).contentType("application/json").content(profile))
            .andExpect(status().isOk()).andExpect(jsonPath("$.city").value("杭州"));
        mvc.perform(get(path).header("Authorization",owner))
            .andExpect(status().isOk()).andExpect(jsonPath("$.grade").value("V3"));
        mvc.perform(get(path).header("Authorization","Bearer "+other))
            .andExpect(status().isOk()).andExpect(jsonPath("$.enabled").value(false));
        mvc.perform(get("/api/guide/benefits").header("Authorization",owner).param("at","2026-06-11T15:00"))
            .andExpect(status().isForbidden());
        mvc.perform(delete(path).header("Authorization",owner))
            .andExpect(status().isOk()).andExpect(jsonPath("$.enabled").value(false));
        assertEquals(0,db.sql("SELECT COUNT(*) FROM guide_preferences WHERE account_id=101").query(Integer.class).single());
    }

    @Test void staleScheduleCannotOverwriteOrAudit() throws Exception {
        String manager=Auth.secret(32), owner=Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,11,UTC_TIMESTAMP()+INTERVAL 1 HOUR),(?,2,UTC_TIMESTAMP()+INTERVAL 1 HOUR)")
            .params(Auth.digest(manager),Auth.digest(owner)).update();
        String path="/api/manage/shops/1/";
        String rule="{\"day\":3,\"hours\":[\"10:00-12:00\",\"13:00-20:00\"]}";
        long before=db.sql("SELECT schedule_version FROM shops WHERE id=1").query(Long.class).single();
        try {
            mvc.perform(post(path+"rules").param("expectedVersion",""+before).header("Authorization","Bearer "+owner)
                .contentType("application/json").content(rule)).andExpect(status().isOk());
            int audits=db.sql("SELECT COUNT(*) FROM audit").query(Integer.class).single();
            mvc.perform(post(path+"rules").param("expectedVersion",""+before).header("Authorization","Bearer "+manager)
                .contentType("application/json").content("{\"day\":3,\"hours\":[\"10:00-22:00\"]}"))
                .andExpect(status().isConflict());
            assertEquals(audits,db.sql("SELECT COUNT(*) FROM audit").query(Integer.class).single());
            assertEquals("10:00-12:00,13:00-20:00",db.sql("SELECT hours FROM schedule_rules WHERE shop_id=1 AND rule_key='3'").query(String.class).single());
            mvc.perform(get(path+"schedule").header("Authorization","Bearer "+manager))
                .andExpect(status().isOk()).andExpect(jsonPath("$.version").value(before+1));
            mvc.perform(post(path+"rules").header("Authorization","Bearer "+owner)
                .contentType("application/json").content(rule)).andExpect(status().isBadRequest());
        } finally {
            db.sql("DELETE FROM sessions WHERE digest IN (?,?)").params(Auth.digest(manager),Auth.digest(owner)).update();
        }
    }
}
