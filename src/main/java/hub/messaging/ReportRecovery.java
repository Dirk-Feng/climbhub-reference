package hub.messaging;

import hub.Auth;
import hub.Fault;
import java.time.LocalDate;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** Rebuild one shop/day using immutable prices, including orders predating the outbox. */
@Service
class ReportRecovery {
    record Balance(long orders,long amount) {}
    record Comparison(long shopId,LocalDate day,Balance sales,Balance deferred,Balance expected,
                      Balance before,Balance after,boolean consistent) {}
    private record Source(long orders,long amount,long deferredOrders,long deferredAmount) {}

    private final JdbcClient db;
    private final Auth auth;
    ReportRecovery(JdbcClient db,Auth auth) {
        this.db=db;
        this.auth=auth;
    }

    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public Comparison check(long shop,LocalDate day) {
        authorize(shop,day);
        return compare(shop,day,false);
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Comparison rebuild(long shop,LocalDate day) {
        authorize(shop,day);
        // Same unique row as the REPORT consumer. Acquire its exclusive lock BEFORE taking
        // the statement snapshot. No event or order is locked while a consumer waits here.
        db.sql("""
            INSERT INTO daily_sales(shop_id,sales_day,n,amount) VALUES(?,?,0,0)
            ON DUPLICATE KEY UPDATE n=n
            """).params(shop,day).update();
        return compare(shop,day,true);
    }

    private void authorize(long shop,LocalDate day) {
        auth.require("PLATFORM");
        Fault.check(shop>0 && day!=null && day.getYear()>=1000 && day.getYear()<=9998,"请检查门店和业务日期");
        if (db.sql("SELECT id FROM shops WHERE id=?").param(shop).query(Long.class).optional().isEmpty())
            throw new Fault(404,"门店不存在");
    }

    private Balance balance(long shop,LocalDate day) {
        return db.sql("SELECT n AS orders,amount FROM daily_sales WHERE shop_id=? AND sales_day=?")
            .params(shop,day).query(Balance.class).optional().orElse(new Balance(0,0));
    }

    private Comparison compare(long shop,LocalDate day,boolean rewrite) {
        var before=balance(shop,day);
        // A REPORT without a committed receipt may still run. It will add its own amount later.
        // V10 bootstrapped earlier orders without events, so they always count.
        var source=db.sql("""
            SELECT /*+ MAX_EXECUTION_TIME(4000) */ COUNT(*) AS orders, COALESCE(SUM(o.price),0) AS amount,
                COUNT(IF(e.id IS NOT NULL AND r.event_id IS NULL,1,NULL)) AS deferred_orders,
                COALESCE(SUM(IF(e.id IS NOT NULL AND r.event_id IS NULL,o.price,0)),0) AS deferred_amount
            FROM orders o
            LEFT JOIN sale_events e ON e.order_id=o.id AND e.kind='REPORT'
            LEFT JOIN event_receipts r ON r.event_id=e.id
            WHERE o.shop_id=? AND o.purchased_at>=? AND o.purchased_at<?
            """).params(shop,day.atStartOfDay(),day.plusDays(1).atStartOfDay()).query(Source.class).single();
        var sales=new Balance(source.orders,source.amount);
        var deferred=new Balance(source.deferredOrders,source.deferredAmount);
        var expected=new Balance(sales.orders-deferred.orders,sales.amount-deferred.amount);
        Balance after=before;
        if (rewrite) {
            if (expected.orders==0) {
                db.sql("DELETE FROM daily_sales WHERE shop_id=? AND sales_day=?").params(shop,day).update();
            } else {
                db.sql("UPDATE daily_sales SET n=?,amount=? WHERE shop_id=? AND sales_day=?")
                    .params(expected.orders,expected.amount,shop,day).update();
            }
            after=balance(shop,day);
            if (!after.equals(expected)) throw new IllegalStateException("daily projection verification failed");
            auth.audit("REPORT_REBUILD","门店 #"+shop+" "+day+" 原值 "+before+" 修复后 "+after+" 待入账 "+deferred);
        }
        return new Comparison(shop,day,sales,deferred,expected,before,after,after.equals(expected));
    }
}
