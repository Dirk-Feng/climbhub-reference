package hub.messaging;

import java.time.LocalDateTime;
import java.util.*;
import io.micrometer.core.instrument.MeterRegistry;
import org.slf4j.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** Short claim transaction; no network send under a DB lock. Same local commit for receipt and projection. */
@Service
public class EventStore {
    public record Dispatch(long id,String kind,long routingKey,String traceId) {}
    private record Sale(long id,long orderId,String kind,String status,String traceId,long consumerId,
                        long shopId,int price,String name,LocalDateTime purchasedAt) {}
    private final JdbcClient db;
    private final MeterRegistry meters;
    private final String instance;
    private static final Logger LOG=LoggerFactory.getLogger(EventStore.class);

    public EventStore(JdbcClient db,MeterRegistry meters,@Value("${server.port}") String instance) {
        this.db=db;this.meters=meters;this.instance=instance;
    }
    @Transactional(propagation=Propagation.MANDATORY)
    public void enqueue(long order,String trace) {
        int n=db.sql("""
            INSERT INTO sale_events(order_id,kind,routing_key,trace_id,created_at,retry_at,enqueued_at)
            SELECT o.id,t.kind,IF(t.kind='NOTICE',o.consumer_id,o.shop_id),?,o.purchased_at,UTC_TIMESTAMP(6),UTC_TIMESTAMP(6)
            FROM orders o CROSS JOIN (SELECT 'NOTICE' kind UNION ALL SELECT 'REPORT') t WHERE o.id=?
            """).params(trace,order).update();
        if(n!=2) throw new IllegalStateException("missing order");
    }

    @Transactional
    public List<Dispatch> claim() {
        var batch=db.sql("""
            SELECT id,kind,routing_key,trace_id FROM sale_events
            WHERE status IN ('PENDING','SENT') AND retry_at<=UTC_TIMESTAMP(6)
            ORDER BY retry_at,id LIMIT 32 FOR UPDATE SKIP LOCKED
            """).query(Dispatch.class).list();
        if(!batch.isEmpty()) db.sql("""
            UPDATE sale_events SET attempts=attempts+1,retry_at=UTC_TIMESTAMP(6)+INTERVAL 12 SECOND
            WHERE id IN (:ids)
            """).param("ids",batch.stream().map(Dispatch::id).toList()).update();
        return batch;
    }

    public void published(long id,boolean ok) {
        // A fast consumer may already have committed. Never regress DONE or DEAD.
        db.sql("""
            UPDATE sale_events SET status=?,failure=?,
                retry_at=TIMESTAMPADD(SECOND,IF(?,90,LEAST(30,attempts*2)),UTC_TIMESTAMP(6))
            WHERE id=? AND status IN ('PENDING','SENT')
            """).params(ok?"SENT":"PENDING",ok?"":"BROKER_UNAVAILABLE",ok,id).update();
        meters.counter(ok?"climb.events.sent":"climb.events.send.errors").increment();
    }

    // Synchronous comparator is reachable only in the isolated lab profile.
    @Transactional(propagation=Propagation.MANDATORY)
    public void applyInline(long order) {
        db.sql("SELECT id FROM sale_events WHERE order_id=? ORDER BY id").param(order)
            .query(Long.class).list().forEach(id->apply(id,null));
    }

    @Transactional
    public void apply(long id,String expectedKind) {
        Sale sale=db.sql("""
            SELECT e.id,e.order_id,e.kind,e.status,e.trace_id,o.consumer_id,o.shop_id,o.price,o.name,o.purchased_at
            FROM sale_events e JOIN orders o ON o.id=e.order_id WHERE e.id=? FOR UPDATE OF e
            """).param(id).query(Sale.class).single();
        if(expectedKind!=null && !sale.kind.equals(expectedKind)) throw new IllegalArgumentException("channel mismatch");
        boolean duplicate=db.sql("SELECT COUNT(*) FROM event_receipts WHERE event_id=?").param(id).query(Long.class).single()>0;
        LOG.atInfo().addKeyValue("traceId",sale.traceId).addKeyValue("order",sale.orderId)
           .addKeyValue("event",id).addKeyValue("instance",instance).addKeyValue("kind",sale.kind)
           .addKeyValue("duplicate",duplicate).log("project-sale");
        if(duplicate) { meters.counter("climb.events.duplicate").increment(); return; }
        if(sale.status.equals("DEAD")) return;
        db.sql("INSERT INTO event_receipts VALUES(?,?,UTC_TIMESTAMP(6))").params(id,instance).update();
        if(sale.kind.equals("NOTICE")) {
            db.sql("""
                INSERT INTO notices(consumer_id,order_id,title,body,created_at)
                VALUES(?,?,'票卡已到账',?,?)
                """).params(sale.consumerId,sale.orderId,"模拟订单 #"+sale.orderId+" · "+sale.name+"，可前往票夹查看。",sale.purchasedAt).update();
        } else {
            db.sql("""
                INSERT INTO daily_sales VALUES(?,DATE(?),1,?)
                ON DUPLICATE KEY UPDATE n=n+1,amount=amount+?
                """).params(sale.shopId,sale.purchasedAt,sale.price,sale.price).update();
        }
        db.sql("UPDATE sale_events SET status='DONE',failure='' WHERE id=?").param(id).update();
        // 统计提交成功的投影，事务回滚时不能计作送达。真实延迟由两列数据库 UTC 时间相减。
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCommit() {
                meters.counter("climb.events.applied", "kind", sale.kind).increment();
            }
        });
    }

    @Transactional
    public void dead(String channel,int shard,long offset,String payload) {
        String kind=channel.equals(KafkaDelivery.NOTICE)?"NOTICE":"REPORT";
        long id;
        try { id=Long.parseLong(payload); } catch(NumberFormatException e) { id=-1; }
        int n=db.sql("""
            UPDATE sale_events SET status='DEAD',failure='CONSUMER_RETRIES_EXHAUSTED'
            WHERE id=? AND kind=? AND status IN ('PENDING','SENT')
            """).params(id,kind).update();
        if(n==1) {
            meters.counter("climb.events.dead").increment();
        } else if(db.sql("SELECT COUNT(*) FROM sale_events WHERE id=? AND kind=?").params(id,kind)
                    .query(Integer.class).single()==0) {
            db.sql("""
                INSERT INTO message_rejections VALUES(?,?,?,UTC_TIMESTAMP(6),'INVALID_ENVELOPE')
                ON DUPLICATE KEY UPDATE reason='INVALID_ENVELOPE'
                """).params(channel,shard,offset).update();
            meters.counter("climb.events.invalid").increment();
        }
    }
}
