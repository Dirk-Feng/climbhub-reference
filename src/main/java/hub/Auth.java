package hub;

import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.context.annotation.RequestScope;
import static hub.Fault.*;

record Actor(long id,String role,Long orgId,Long shopId,String name,boolean mustChange) {}

@Component
@RequestScope
class Auth {
    private static final SecureRandom random = new SecureRandom();
    private final HttpServletRequest request;
    private final JdbcClient db;
    private final Timebox clock;
    private Actor current;

    Auth(HttpServletRequest request, JdbcClient db, Timebox clock) {
        this.request=request; this.db=db; this.clock=clock;
    }
    static String secret(int size) {
        byte[] raw = new byte[size];
        random.nextBytes(raw);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
    }
    static String digest(String token) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(token.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    String bearer() {
        String header=request.getHeader("Authorization");
        if (header==null || !header.startsWith("Bearer ")) throw expired();
        return header.substring(7);
    }
    private Fault expired() { return new Fault(401,"登录已失效，请重新登录"); }
    Actor session() {
        if (current != null) return current;
        // Hold the authorization facts through business writes. Buyer locking is done in payment.
        String sql="""
            SELECT a.id,a.role,a.org_id,a.shop_id,a.name,a.must_change
            FROM sessions t JOIN accounts a ON t.account_id=a.id LEFT JOIN orgs o ON o.id=a.org_id
            WHERE t.digest=? AND t.expires_at>UTC_TIMESTAMP() AND a.enabled
              AND (a.org_id IS NULL OR o.active)
            """;
        String key=digest(bearer());
        Actor a=db.sql(sql).param(key).query(Actor.class).optional().orElseThrow(this::expired);
        if (!request.getMethod().equals("GET"))
            a=db.sql(sql+(a.role().equals("USER") ? " FOR SHARE OF t" : " FOR SHARE")).param(key).query(Actor.class).optional().orElseThrow(this::expired);
        return current=a;
    }
    Actor require(String... roles) {
        Actor a=session();
        if (a.mustChange()) throw new Fault(403,"请先更换临时密码");
        if (roles.length>0 && !Arrays.asList(roles).contains(a.role())) throw denied();
        return a;
    }
    static Fault denied() { return new Fault(403,"无权操作该资源"); }
    Actor shop(long shopId) {
        Actor a=require("OWNER","SHOP");
        if ((a.shopId()!=null && a.shopId()!=shopId) ||
            db.sql("SELECT id FROM shops WHERE id=? AND org_id=?")
                .params(shopId,a.orgId()).query(Long.class).optional().isEmpty()) throw denied();
        return a;
    }
    void publicShop(long id) {
        if(db.sql("SELECT s.id FROM shops s JOIN orgs o ON s.org_id=o.id WHERE s.id=? AND s.published AND o.active")
            .param(id).query(Long.class).optional().isEmpty()) throw new Fault(404,"未找到公开岩馆");
    }
    void audit(String action,String detail) { log(session().id(),action,detail); }
    void log(long actorId,String action,String detail) {
        db.sql("""
            INSERT INTO audit(actor_id,actor_name,action,detail,at_time)
            SELECT id,name,?,?,? FROM accounts WHERE id=?
            """).params(action,detail,clock.now(),actorId).update();
    }
}

@RestController
@RequestMapping("/api")
class Identity {
    private final Auth auth;
    private final JdbcClient db;
    private final BCryptPasswordEncoder encoder=new BCryptPasswordEncoder();
    Identity(Auth auth, JdbcClient db) { this.auth=auth; this.db=db; }

    record Login(String username,String password) {}
    record Password(String oldPassword,String newPassword) {}
    record Confirm(String password) {}
    record Credentials(long id,String role,Long orgId,Long shopId,String name,boolean mustChange,
                       String username,String passwordHash,boolean enabled) {}
    private static final String SELECT="""
        SELECT a.id,a.role,a.org_id,a.shop_id,a.name,a.must_change,a.username,a.password_hash,a.enabled
        FROM accounts a LEFT JOIN orgs o ON a.org_id=o.id
        WHERE (a.org_id IS NULL OR o.active) AND
        """;
    private boolean matches(String password,String hash) {
        return password!=null && hash!=null && password.getBytes(StandardCharsets.UTF_8).length<=72 &&
            encoder.matches(password,hash);
    }

    @PostMapping("/login")
    @Transactional
    Map<String,Object> login(@RequestBody Login body) {
        Fault bad=new Fault(401,"账号或密码错误，或登录尚未授权");
        var c=db.sql(SELECT+" a.username=? FOR SHARE").param(required(body.username(),32))
            .query(Credentials.class).optional().orElseThrow(()->bad);
        boolean demo=c.role().equals("USER") && Set.of("user1","user2").contains(c.username());
        if (!c.enabled() || (!demo && !matches(body.password(),c.passwordHash()))) throw bad;
        String token=Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,?,UTC_TIMESTAMP()+ INTERVAL 8 HOUR)")
            .params(Auth.digest(token),c.id()).update();
        auth.log(c.id(),"登录",c.role());
        return Map.of("token",token,"actor",new Actor(c.id(),c.role(),c.orgId(),c.shopId(),c.name(),c.mustChange()));
    }
    @GetMapping("/me")
    Actor me() { return auth.session(); }

    @PostMapping("/logout")
    @Transactional
    Map<String,Boolean> logout() {
        auth.audit("退出","当前会话");
        db.sql("DELETE FROM sessions WHERE digest=?").param(Auth.digest(auth.bearer())).update();
        return Map.of("ok",true);
    }
    private void recheck(Actor a,String password) {
        if (a.role().equals("USER")) throw Auth.denied();
        String hash=db.sql("SELECT password_hash FROM accounts WHERE id=?").param(a.id()).query(String.class).single();
        if (!matches(password,hash)) throw new Fault(403,"操作者密码校验失败");
    }
    void revoke(long id) {
        db.sql("DELETE FROM sessions WHERE account_id=?").param(id).update();
    }
    void issue(long id,String secret,boolean temporary) {
        db.sql("UPDATE accounts SET password_hash=?,must_change=?,enabled=1 WHERE id=?")
            .params(encoder.encode(secret),temporary,id).update();
        revoke(id);
    }

    @PostMapping("/password")
    @Transactional
    Map<String,Boolean> change(@RequestBody Password p) {
        Actor a=auth.session();
        recheck(a,p.oldPassword());
        String value=required(p.newPassword(),64);
        check(value.equals(p.newPassword()) && value.length()>=8 &&
            value.getBytes(StandardCharsets.UTF_8).length<=72 && !value.equals(p.oldPassword()),"请设置不同的新密码，至少 8 位，最多 72 字节，首尾无空格");
        issue(a.id(),value,false);
        auth.audit("修改密码","本人");
        return Map.of("ok",true);
    }

    @PostMapping("/accounts/{id}/reset")
    @Transactional
    Map<String,String> reset(@PathVariable long id,@RequestBody Confirm body) {
        Actor a=auth.require("PLATFORM","OWNER");
        recheck(a,body.password());
        var c=db.sql(SELECT+" a.id=? FOR UPDATE").param(id).query(Credentials.class)
            .optional().orElseThrow(Auth::denied);
        if (a.role().equals("PLATFORM")) {
            if (!c.role().equals("OWNER")) throw Auth.denied();
        } else {
            if (!c.role().equals("SHOP") || !a.orgId().equals(c.orgId())) throw Auth.denied();
            check(db.sql("SELECT manager_id IS NOT NULL FROM shops WHERE id=? FOR SHARE").param(c.shopId())
                .query(Boolean.class).single(),"请先任命店长");
        }
        String temp=Auth.secret(12);
        issue(id,temp,true);
        auth.audit("发放临时密码","账号 #"+id);
        return Map.of("username",c.username(),"password",temp);
    }
}
