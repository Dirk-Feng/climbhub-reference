package hub;

import io.micrometer.core.instrument.MeterRegistry;
import java.sql.SQLException;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.ConcurrencyFailureException;
import org.springframework.stereotype.Service;

/** 普通购票的事务外入口。活动抢购使用独立的 CommerceAdmission。 */
@Service
final class OrderSubmission {
    private final CommerceCheckout checkout;
    private final MeterRegistry meters;
    private final Semaphore slots;
    private final long waitMillis;

    @Autowired
    OrderSubmission(CommerceCheckout checkout, MeterRegistry meters) {
        // 每个 JVM 有 16 个连接。普通交易至多占一半，等候时不持有交易连接或行锁。
        this(checkout, meters, 8, 3000);
    }

    OrderSubmission(CommerceCheckout checkout, MeterRegistry meters, int capacity, long waitMillis) {
        this.checkout = checkout;
        this.meters = meters;
        this.slots = new Semaphore(capacity, true);
        this.waitMillis = waitMillis;
    }

    CommerceCheckout.Result ordinary(CommerceCheckout.Payment payment) {
        CommerceCheckout.checkRequest(payment.requestId());
        try (var ignored = Diagnostics.stage("admission")) {
            if (!slots.tryAcquire(waitMillis, TimeUnit.MILLISECONDS)) {
                meters.counter("climb.purchase.busy", "stage", "ordinary").increment();
                throw new Fault(503, "购票繁忙，请保留原编号，查询结果后再重试");
            }
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw new Fault(503, "购票等待中断，请用原编号核对订单");
        }
        try {
            return submit(payment);
        } finally {
            slots.release();
        }
    }

    private CommerceCheckout.Result submit(CommerceCheckout.Payment payment) {
        // 仅对 MySQL 已回滚的死锁牺牲者重新进一次事务代理。超时或提交结果不明不能自动重发。
        try {
            return checkout.ordinary(payment);
        } catch (ConcurrencyFailureException e) {
            if (!(e.getMostSpecificCause() instanceof SQLException sql)
                    || sql.getErrorCode() != 1213 || !"40001".equals(sql.getSQLState())) throw e;
            meters.counter("climb.purchase.deadlock.retry").increment();
            return checkout.ordinary(payment);
        }
    }
}
