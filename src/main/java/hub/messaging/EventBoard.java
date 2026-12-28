package hub.messaging;

import hub.Fault;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** Summary counts respect all filters except status, so each count can open its own drill-down. */
@Service
class EventBoard {
    enum State { PENDING, SENT, DEAD, DONE }
    enum Kind { NOTICE, REPORT }
    record Event(long id,long orderId,String traceId,String kind,String status,int attempts,String error,
                 LocalDateTime createdAt,String receiver,Long lagMs) {}
    record Totals(long pending,long sent,long failed,long delivered) {}
    record OrderImpact(long orderId,long cardId,String name,int price,long shopId,String shopName,
                       LocalDate day,Long noticeId,long reportOrders,long reportAmount) {}
    record Dashboard(Long pending,Long sent,Long failed,Long delivered,List<Event> events,OrderImpact order,
                     int page,int size,boolean hasMore,boolean partial) {}

    record Filter(Long orderId,State status,Kind kind,LocalDate from,LocalDate to,String q,int page,int size) {
        Filter {
            Fault.check(orderId==null || orderId>0,"订单编号必须为正数");
            Fault.check(page>0 && page<=1000000 && size>=1 && size<=100,"分页范围无效");
            Fault.check((from==null || from.getYear()>=1000 && from.getYear()<=9998)
                && (to==null || to.getYear()>=1000 && to.getYear()<=9998)
                && (from==null || to==null || !from.isAfter(to)),"请检查业务日期范围");
            Fault.check(q==null || q.matches("[A-Za-z0-9-]{0,36}"),"请使用订单号、事件号或追踪编号");
        }

        JdbcClient.StatementSpec query(JdbcClient db,String select,boolean count) {
            var sql = new StringBuilder(select).append(" WHERE 1=1");
            var args = new ArrayList<Object>();
            if (orderId!=null) { sql.append(" AND e.order_id=?"); args.add(orderId); }
            if (kind!=null) { sql.append(" AND e.kind=?"); args.add(kind.name()); }
            if (from!=null) { sql.append(" AND e.created_at>=?"); args.add(from.atStartOfDay()); }
            if (to!=null) { sql.append(" AND e.created_at<?"); args.add(to.plusDays(1).atStartOfDay()); }
            if (q!=null && !q.isEmpty()) {
                sql.append(" AND (e.trace_id LIKE ?");
                args.add(q+"%");
                if (q.matches("[1-9][0-9]{0,17}")) {
                    sql.append(" OR e.order_id=? OR e.id=?");
                    args.add(Long.parseLong(q));
                    args.add(Long.parseLong(q));
                }
                sql.append(")");
            }
            if (!count) {
                if (status!=null) {
                    sql.append(" AND e.status=? ORDER BY e.id DESC");
                    args.add(status.name());
                } else {
                    sql.append(" ORDER BY e.needs_replay DESC,e.id DESC");
                }
                sql.append(" LIMIT ? OFFSET ?");
                args.add(size+1);
                args.add((page-1)*size);
            }
            return db.sql(sql.toString()).params(args);
        }
    }

    private final JdbcClient db;
    private final BoardWorkers workers;

    EventBoard(JdbcClient db,BoardWorkers workers) {
        this.db=db;
        this.workers=workers;
    }

    private Totals totals(Filter filter) {
        return filter.query(db,"""
            SELECT /*+ MAX_EXECUTION_TIME(1800) */ COUNT(IF(e.status='PENDING',1,NULL)) pending,
            COUNT(IF(e.status='SENT',1,NULL)) sent, COUNT(IF(e.status='DEAD',1,NULL)) failed,
            COUNT(IF(e.status='DONE',1,NULL)) delivered FROM sale_events e
            """,true).query(Totals.class).single();
    }

    private List<Event> events(Filter filter) {
        return filter.query(db,"""
            SELECT /*+ MAX_EXECUTION_TIME(1800) */ e.id,e.order_id,e.trace_id,e.kind,e.status,e.attempts,
                e.failure AS error,e.created_at,r.instance AS receiver,
                TIMESTAMPDIFF(MICROSECOND,e.enqueued_at,r.received_at) DIV 1000 AS lag_ms
            FROM sale_events e LEFT JOIN event_receipts r ON r.event_id=e.id
            """,false).query(Event.class).list();
    }

    private Dashboard result(Filter filter,List<Event> rows,Totals t,OrderImpact order) {
        boolean hasMore = rows.size()>filter.size;
        var page = hasMore ? rows.subList(0,filter.size) : rows;
        return new Dashboard(t==null ? null : t.pending,t==null ? null : t.sent,t==null ? null : t.failed,
            t==null ? null : t.delivered,page,order,filter.page,filter.size,hasMore,t==null);
    }

    // The list and aggregate can reflect adjacent instants. A single order always uses one snapshot.
    Dashboard dashboard(Filter filter,BoardWorkers.Mode mode) {
        var r=workers.read(mode,() -> events(filter),() -> totals(filter));
        return result(filter,r.rows(),r.totals(),null);
    }

    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public Dashboard forOrder(Filter filter) {
        var order = db.sql("""
            SELECT o.id order_id,c.id card_id,o.name,o.price,o.shop_id,s.name shop_name,
                   DATE(o.purchased_at) AS day,n.id notice_id,
                   COALESCE(d.n,0) report_orders,COALESCE(d.amount,0) report_amount
            FROM orders o JOIN shops s ON s.id=o.shop_id JOIN cards c ON c.order_id=o.id
            LEFT JOIN notices n ON n.order_id=o.id
            LEFT JOIN daily_sales d ON d.shop_id=o.shop_id AND d.sales_day=DATE(o.purchased_at)
            WHERE o.id=?
            """).param(filter.orderId).query(OrderImpact.class).optional().orElse(null);
        return result(filter,events(filter),totals(filter),order);
    }
}
