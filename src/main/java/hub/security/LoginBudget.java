package hub.security;

import hub.Auth;
import hub.Fault;
import java.util.Locale;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class LoginBudget {
    private final JdbcClient db;
    public LoginBudget(JdbcClient db) {this.db=db;}

    // Commit before password verification, so a rejected login cannot roll its own counter back.
    @Transactional
    public String take(String login) {
        String name=Fault.required(login,32);
        Fault.check(name.matches("[a-zA-Z0-9_]{4,32}"),"登录名格式有误");
        String key=Auth.digest(name.toLowerCase(Locale.ROOT));
        db.sql("""
            INSERT INTO login_budget VALUES(?,UTC_TIMESTAMP(),1)
            ON DUPLICATE KEY UPDATE attempts=IF(window_start<=UTC_TIMESTAMP()-INTERVAL 1 MINUTE,1,attempts+1),
            window_start=IF(attempts=1,UTC_TIMESTAMP(),window_start)
            """).param(key).update();
        if (db.sql("SELECT attempts FROM login_budget WHERE bucket=?").param(key).query(Integer.class).single()>8)
            throw new Fault(429,"登录尝试过多，请一分钟后重试");
        return key;
    }
    @Scheduled(fixedDelay=600000,initialDelay=600000)
    void expire() {
        db.sql("DELETE FROM login_budget WHERE window_start<UTC_TIMESTAMP()-INTERVAL 1 HOUR LIMIT 500").update();
        db.sql("DELETE FROM sessions WHERE expires_at<UTC_TIMESTAMP() LIMIT 500").update();
    }
}
