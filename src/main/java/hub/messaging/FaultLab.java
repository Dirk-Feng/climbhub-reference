package hub.messaging;

import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;

/** No kill switch in the app. The local test runner may stop its own process at a recorded barrier. */
@Component
public class FaultLab {
    private final JdbcClient db;
    private final int port;
    private final boolean lab;
    public FaultLab(JdbcClient db,@Value("${server.port}") int port,@Value("${climb.lab:false}") boolean lab) {
        this.db=db;this.port=port;this.lab=lab;
    }
    public boolean enabled(String point) {
        return lab && db.sql("SELECT COUNT(*) FROM lab_switches WHERE point=?").param(point).query(Long.class).single()>0;
    }
    void barrier(String point,long event) {
        if (!enabled(point)) return;
        db.sql("UPDATE lab_switches SET port=?,event_id=? WHERE point=? AND port IS NULL").params(port,event,point).update();
        for(int n=0;n<300 && enabled(point);n++) try {
            TimeUnit.MILLISECONDS.sleep(100);
        } catch(InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("barrier interrupted");
        }
    }
}
