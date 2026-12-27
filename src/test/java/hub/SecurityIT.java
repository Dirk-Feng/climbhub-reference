package hub;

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

/** Separate throwaway MySQL. Redis and Kafka are exercised with the packaged servers elsewhere. */
@SpringBootTest(properties={"climb.relay=false","demo.login=false","climb.cache.enabled=false",
    "spring.kafka.listener.auto-startup=false","spring.kafka.admin.auto-create=false"})
@AutoConfigureMockMvc
class SecurityIT {
    static final MySQLContainer MYSQL=new MySQLContainer("mysql:8.4")
        .withDatabaseName("climbhub_reference_it").withLabel("project","climbhub-reference");

    @DynamicPropertySource static void configure(DynamicPropertyRegistry props) {
        MYSQL.start();
        props.add("spring.datasource.url",()->MYSQL.getJdbcUrl()+(MYSQL.getJdbcUrl().contains("?")?"&":"?")+"allowPublicKeyRetrieval=true&sslMode=DISABLED");
        props.add("spring.datasource.username",MYSQL::getUsername);
        props.add("spring.datasource.password",MYSQL::getPassword);
    }
    @AfterAll static void cleanup(){ MYSQL.stop(); }
    @Autowired MockMvc mvc;
    @Autowired JdbcClient db;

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
}
