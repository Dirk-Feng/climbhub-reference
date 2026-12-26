package hub;

import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.context.annotation.RequestScope;
import static hub.Fault.*;

@org.springframework.stereotype.Service
class Identity {
    private final Auth auth;
    private final JdbcClient db;
    private final BCryptPasswordEncoder encoder=new BCryptPasswordEncoder();
    Identity(Auth auth, JdbcClient db) { this.auth=auth; this.db=db; }

    @org.springframework.beans.factory.annotation.Value("${demo.login}")
    private boolean localDemo;
    record SignedIn(String token,Actor actor) {}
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

    @Transactional
    SignedIn login(Login body,String budget) {
        Fault bad=new Fault(401,"账号或密码错误，或登录尚未授权");
        var c=db.sql(SELECT+" a.username=? FOR SHARE").param(required(body.username(),32))
            .query(Credentials.class).optional().orElseThrow(()->bad);
        if (!localDemo && c.id()<=102) throw bad;
        boolean demo=localDemo && c.role().equals("USER") && Set.of("user1","user2").contains(c.username());
        if (!c.enabled() || (!demo && !matches(body.password(),c.passwordHash()))) throw bad;
        String token=Auth.secret(32);
        db.sql("INSERT INTO sessions VALUES(?,?,UTC_TIMESTAMP()+ INTERVAL 8 HOUR)")
            .params(Auth.digest(token),c.id()).update();
        auth.log(c.id(),"登录",c.role());
        db.sql("DELETE FROM login_budget WHERE bucket=?").param(budget).update();
        return new SignedIn(token,new Actor(c.id(),c.role(),c.orgId(),c.shopId(),c.name(),c.mustChange()));
    }
    Actor me() { return auth.session(); }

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

    @Transactional
    Map<String,Boolean> change(Password p) {
        Actor a=auth.session();
        recheck(a,p.oldPassword());
        String value=required(p.newPassword(),64);
        check(value.equals(p.newPassword()) && value.length()>=8 &&
            value.getBytes(StandardCharsets.UTF_8).length<=72 && !value.equals(p.oldPassword()),"请设置不同的新密码，至少 8 位，最多 72 字节，首尾无空格");
        auth.audit("修改密码","本人");
        issue(a.id(),value,false);
        return Map.of("ok",true);
    }

    @Transactional
    Map<String,String> reset(long id,Confirm body) {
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
