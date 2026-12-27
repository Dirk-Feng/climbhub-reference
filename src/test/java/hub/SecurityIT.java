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

    @Test void freshThreadStartsAtOneAndSupersededGuestCannotCommit() {
        var first=access.begin(null,null,false,false);
        try {
            assertEquals(1L,first.revision());
            assertTrue(first.memory().isEmpty());
            assertNull(first.grant());
            var next=access.begin(first.conversationId(),null,false,false);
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
        // 当前尚未提供 V2 扩展票夹入口。伪造子读头不能扩大授权。
        mvc.perform(get("/api/guide/benefits").header("X-Guide-Read-Id","0123456789abcdef0123456789abcdef"))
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
