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

@Component
@RequestScope
public class Auth {
    private static final SecureRandom random = new SecureRandom();
    private final HttpServletRequest request;
    private final JdbcClient db;
    private final Timebox clock;
    private final hub.security.SessionDirectory sessions;

    Auth(HttpServletRequest request, JdbcClient db, Timebox clock,hub.security.SessionDirectory sessions) {
        this.sessions=sessions;
        this.request=request; this.db=db; this.clock=clock;
    }
    public static String secret(int size) {
        byte[] raw = new byte[size];
        random.nextBytes(raw);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
    }
    public static String digest(String token) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(token.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    public String bearer() {
        String header=request.getHeader("Authorization");
        if (header==null || !header.startsWith("Bearer ")) throw expired();
        return header.substring(7);
    }
    private Fault expired() { return new Fault(401,"登录已失效，请重新登录"); }
    public Actor session() {
        var authentication=org.springframework.security.core.context.SecurityContextHolder.getContext().getAuthentication();
        if (authentication==null || !(authentication.getPrincipal() instanceof Actor a)) throw expired();
        if ("GET".equals(request.getMethod())) return a;
        return sessions.find(bearer(),a).orElseThrow(this::expired);
    }
    public Actor require(String... roles) {
        Actor a=session();
        if (a.mustChange()) throw new Fault(403,"请先更换临时密码");
        if (roles.length>0 && !Arrays.asList(roles).contains(a.role())) throw denied();
        return a;
    }
    public static Fault denied() { return new Fault(403,"无权操作该资源"); }
    public Actor shop(long shopId) {
        Actor a=require("OWNER","SHOP");
        if ((a.shopId()!=null && a.shopId()!=shopId) ||
            db.sql("SELECT id FROM shops WHERE id=? AND org_id=?")
                .params(shopId,a.orgId()).query(Long.class).optional().isEmpty()) throw denied();
        return a;
    }
    public void publicShop(long id) {
        if(db.sql("SELECT s.id FROM shops s JOIN orgs o ON s.org_id=o.id WHERE s.id=? AND s.published AND o.active")
            .param(id).query(Long.class).optional().isEmpty()) throw new Fault(404,"未找到公开岩馆");
    }
    public void audit(String action,String detail) { log(session().id(),action,detail); }
    void log(long actorId,String action,String detail) {
        db.sql("""
            INSERT INTO audit(actor_id,actor_name,action,detail,at_time,trace_id)
            SELECT id,name,?,?,?,? FROM accounts WHERE id=?
            """).params(action,detail,clock.now(),org.slf4j.MDC.get("traceId"),actorId).update();
    }
}
