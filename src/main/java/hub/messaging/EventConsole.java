package hub.messaging;

import hub.*;
import io.micrometer.core.instrument.MeterRegistry;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
class EventConsole {
    private final Auth auth;
    private final Projections views;
    private final EventBoard board;
    private final ReportRecovery recovery;
    EventConsole(Auth auth,Projections views,EventBoard board,ReportRecovery recovery) {
        this.auth=auth;
        this.views=views;
        this.board=board;
        this.recovery=recovery;
    }

    @GetMapping("/notifications")
    List<Projections.Notice> inbox(@RequestParam(defaultValue="1") int page,@RequestParam(defaultValue="20") int size) {
        Fault.check(page>0 && page<=1000000 && size>=1 && size<=100,"分页范围无效");
        return views.inbox(auth.require("USER").id(),size,(page-1)*size);
    }
    @PostMapping("/notifications/{id}/read")
    Map<String,Boolean> read(@PathVariable long id) {
        views.read(id); return Map.of("ok",true);
    }
    @GetMapping("/merchant/{shop}/reports")
    List<Projections.Report> reports(@PathVariable long shop) {
        auth.shop(shop);return views.reports(shop);
    }
    @GetMapping("/platform/events")
    EventBoard.Dashboard events(@RequestParam(defaultValue="true") boolean parallel,
                                @RequestParam(required=false) BoardWorkers.Mode mode,
                                @RequestParam(required=false) Long orderId,
                                @RequestParam(required=false) EventBoard.State status,
                                @RequestParam(required=false) EventBoard.Kind kind,
                                @RequestParam(required=false) LocalDate from,
                                @RequestParam(required=false) LocalDate to,
                                @RequestParam(required=false) String q,
                                @RequestParam(defaultValue="1") int page,
                                @RequestParam(defaultValue="100") int size) {
        auth.require("PLATFORM");
        var filter=new EventBoard.Filter(orderId,status,kind,from,to,q,page,size);
        if (orderId!=null) return board.forOrder(filter);
        var fallback=parallel ? BoardWorkers.Mode.pool : BoardWorkers.Mode.serial;
        return board.dashboard(filter,mode==null ? fallback : mode);
    }
    @PostMapping("/platform/events/{id}/replay")
    Map<String,Boolean> replay(@PathVariable long id) {
        views.replay(id);return Map.of("ok",true);
    }
    @GetMapping("/platform/reports/{shop}/check")
    ReportRecovery.Comparison check(@PathVariable long shop,@RequestParam LocalDate day) {
        return recovery.check(shop,day);
    }
    @PostMapping("/platform/reports/{shop}/rebuild")
    ReportRecovery.Comparison rebuild(@PathVariable long shop,@RequestParam LocalDate day) {
        return recovery.rebuild(shop,day);
    }
    @GetMapping("/platform/metrics")
    Projections.Metrics metrics() {
        auth.require("PLATFORM");return views.metrics();
    }
}

@Service
class Projections {
    record Notice(long id,long orderId,String title,String body,LocalDateTime createdAt,boolean read) {}
    record Report(LocalDate day,long orders,long amount) {}
    record Metrics(String instance,double cacheHits,double cacheMisses,double cacheBypass,double venueQueries,
                   double eventsSent,double eventsApplied,double eventsDuplicate,double sqlActive,double sqlIdle,long requests,
                   double eventsIgnored,double eventsErrors,double sqlWaiting,
                   double guideActive,double guideOutcomes,double guideDegraded) {}
    private final Auth auth;
    private final JdbcClient db;
    private final String instance;
    private final MeterRegistry meters;
    Projections(Auth auth,JdbcClient db,MeterRegistry meters,@Value("${server.port}") String instance) {
        this.auth=auth;this.db=db;this.meters=meters;this.instance=instance;
    }

    List<Notice> inbox(long user,int size,int offset) {
        return db.sql("""
            SELECT id,order_id,title,body,created_at,seen AS `read` FROM notices
            WHERE consumer_id=? ORDER BY id DESC LIMIT ? OFFSET ?
            """).params(user,size,offset).query(Notice.class).list();
    }
    @Transactional
    public void read(long id) {
        long user=auth.require("USER").id();
        if(db.sql("UPDATE notices SET seen=1 WHERE id=? AND consumer_id=?").params(id,user).update()!=1)
            throw new Fault(404,"消息不存在");
    }
    @Transactional
    public void replay(long id) {
        auth.require("PLATFORM");
        int n=db.sql("UPDATE sale_events SET status='PENDING',failure='',lease_version=lease_version+2,retry_at=UTC_TIMESTAMP(6) WHERE id=? AND status='DEAD'")
            .param(id).update();
        if(n!=1) throw new Fault(409,"仅可重放已失败的事件");
        auth.audit("EVENT_REPLAY","事件 #"+id);
    }
    List<Report> reports(long shop) {
        return db.sql("SELECT sales_day AS day,n AS orders,amount FROM daily_sales WHERE shop_id=? ORDER BY sales_day DESC LIMIT 30")
            .param(shop).query(Report.class).list();
    }
    private double gauge(String name) {
        return meters.find(name).gauges().stream().mapToDouble(g->g.value()).sum();
    }
    private double count(String name,String...tags) {
        return meters.find(name).tags(tags).counters().stream().mapToDouble(c->c.count()).sum();
    }
    Metrics metrics() {
        return new Metrics(instance,count("climb.cache","outcome","hit"),count("climb.cache","outcome","miss"),
            count("climb.cache","outcome","bypass"),count("climb.venue.queries"),count("climb.events.sent"),
            count("climb.events.applied"),count("climb.events.duplicate"),gauge("hikaricp.connections.active"),
            gauge("hikaricp.connections.idle"),meters.find("http.server.requests").timers().stream().mapToLong(t->t.count()).sum(),
            count("climb.events.ignored","reason","stale"),count("climb.events.send.errors"),
            gauge("hikaricp.connections.pending"),gauge("climb.guide.active"),
            count("climb.guide.outcome"),count("climb.guide.degraded"));
    }
}
