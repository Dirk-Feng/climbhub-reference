package hub.messaging;

import hub.*;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.annotation.PreDestroy;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api")
class EventConsole {
    private final Auth auth;
    private final Projections views;
    EventConsole(Auth auth,Projections views) {this.auth=auth;this.views=views;}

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
    Projections.Dashboard events(@RequestParam(defaultValue="true") boolean parallel,
                                 @RequestParam(required=false) Long orderId) {
        auth.require("PLATFORM");
        if (orderId == null) return views.dashboard(parallel);
        Fault.check(orderId > 0, "订单编号必须为正数");
        return views.forOrder(orderId);
    }
    @PostMapping("/platform/events/{id}/replay")
    Map<String,Boolean> replay(@PathVariable long id) {
        views.replay(id);return Map.of("ok",true);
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
    record Event(long id,long orderId,String traceId,String kind,String status,int attempts,String error,LocalDateTime createdAt) {}
    record Totals(long pending,long sent,long failed,long delivered) {}
    record OrderImpact(long orderId, long cardId, String name, int price, long shopId, String shopName,
                       LocalDate day, Long noticeId, long reportOrders, long reportAmount) {}
    record Dashboard(long pending,long sent,long failed,long delivered,List<Event> events,OrderImpact order) {}
    record Metrics(String instance,double cacheHits,double cacheMisses,double cacheBypass,double venueQueries,
                   double eventsSent,double eventsApplied,double eventsDuplicate,double sqlActive,double sqlIdle,long requests) {}
    private final Auth auth;
    private final JdbcClient db;
    private final String instance;
    private final MeterRegistry meters;
    // At most four concurrent background reads per instance, sharing 16 Hikari connections.
    private final ExecutorService workers=new ThreadPoolExecutor(4,4,0,TimeUnit.SECONDS,new ArrayBlockingQueue<>(16),
        Thread.ofPlatform().name("event-board-",0).factory(),new ThreadPoolExecutor.AbortPolicy());

    Projections(Auth auth,JdbcClient db,MeterRegistry meters,@Value("${server.port}") String instance) {
        this.auth=auth;this.db=db;this.meters=meters;this.instance=instance;
    }
    @PreDestroy void stop(){ workers.shutdownNow(); }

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
        int n=db.sql("UPDATE sale_events SET status='PENDING',failure='',lease_version=lease_version+1,retry_at=UTC_TIMESTAMP(6) WHERE id=? AND status='DEAD'")
            .param(id).update();
        if(n!=1) throw new Fault(409,"仅可重放已失败的事件");
        auth.audit("EVENT_REPLAY","事件 #"+id);
    }
    List<Report> reports(long shop) {
        return db.sql("SELECT sales_day AS day,n AS orders,amount FROM daily_sales WHERE shop_id=? ORDER BY sales_day DESC LIMIT 30")
            .param(shop).query(Report.class).list();
    }
    private Totals totals() {
        return db.sql("""
            SELECT /*+ MAX_EXECUTION_TIME(1800) */ COUNT(IF(status='PENDING',1,NULL)) pending,
            COUNT(IF(status='SENT',1,NULL)) sent, COUNT(IF(status='DEAD',1,NULL)) failed,
            COUNT(IF(status='DONE',1,NULL)) delivered FROM sale_events
            """).query(Totals.class).single();
    }
    private static final String EVENT_FIELDS = """
        SELECT /*+ MAX_EXECUTION_TIME(1800) */ id,order_id,trace_id,kind,status,attempts,failure AS error,created_at
        FROM sale_events
        """;
    private List<Event> recent() {
        return db.sql(EVENT_FIELDS + "ORDER BY needs_replay DESC,id DESC LIMIT 100").query(Event.class).list();
    }

    // 精确查单走 (order_id,kind) 唯一索引。两次读取共享同一快照，避免把正在提交的投影视为漏发。
    @Transactional(readOnly=true, isolation=Isolation.REPEATABLE_READ)
    public Dashboard forOrder(long orderId) {
        var order = db.sql("""
            SELECT o.id order_id,c.id card_id,o.name,o.price,o.shop_id,s.name shop_name,
                   DATE(o.purchased_at) AS day,n.id notice_id,
                   COALESCE(d.n,0) report_orders,COALESCE(d.amount,0) report_amount
            FROM orders o JOIN shops s ON s.id=o.shop_id JOIN cards c ON c.order_id=o.id
            LEFT JOIN notices n ON n.order_id=o.id
            LEFT JOIN daily_sales d ON d.shop_id=o.shop_id AND d.sales_day=DATE(o.purchased_at)
            WHERE o.id=?
            """).param(orderId).query(OrderImpact.class).optional().orElse(null);
        var events = db.sql(EVENT_FIELDS + "WHERE order_id=? ORDER BY id")
            .param(orderId).query(Event.class).list();
        return new Dashboard(count(events,"PENDING"),count(events,"SENT"),count(events,"DEAD"),
                             count(events,"DONE"),events,order);
    }
    private static long count(List<Event> events, String status) {
        return events.stream().filter(e -> e.status().equals(status)).count();
    }
    // Dashboard is a pair of independent snapshots. No request-scope proxy or transaction crosses threads.
    Dashboard dashboard(boolean parallel) {
        CompletableFuture<List<Event>> task=null;
        try {
            if(parallel) task=CompletableFuture.supplyAsync(this::recent,workers);
            var t=totals();
            var items=task==null?recent():task.get(2200,TimeUnit.MILLISECONDS);
            return new Dashboard(t.pending,t.sent,t.failed,t.delivered,items,null);
        } catch(InterruptedException e) {
            Thread.currentThread().interrupt(); throw new Fault(503,"查询中断");
        } catch(ExecutionException|RejectedExecutionException|TimeoutException e) {
            meters.counter("climb.board.errors").increment();throw new Fault(503,"事件监控繁忙，请稍后重试");
        } finally {
            if(task!=null && !task.isDone()) task.cancel(false);
        }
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
            gauge("hikaricp.connections.idle"),meters.find("http.server.requests").timers().stream().mapToLong(t->t.count()).sum());
    }
}
