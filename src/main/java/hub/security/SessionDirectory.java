package hub.security;

import hub.Actor;
import hub.Auth;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

@Repository
public class SessionDirectory {
    private final JdbcClient db;
    public SessionDirectory(JdbcClient db) {this.db=db;}

    // One authority across JVMs. Transactions can take a shared lock against revocation.
    private static final String LOOKUP="""
        SELECT a.id,a.role,a.org_id,a.shop_id,a.name,a.must_change
        FROM sessions t JOIN accounts a ON t.account_id=a.id LEFT JOIN orgs o ON o.id=a.org_id
        WHERE t.digest=? AND t.expires_at>UTC_TIMESTAMP() AND a.enabled
            AND (a.org_id IS NULL OR o.active)
        """;
    public Optional<Actor> find(String token,Actor lockFor) {
        String lock=lockFor==null ? "" : "USER".equals(lockFor.role()) ? " FOR SHARE OF t" : " FOR SHARE";
        return db.sql(LOOKUP+lock).param(Auth.digest(token)).query(Actor.class).optional();
    }
}
