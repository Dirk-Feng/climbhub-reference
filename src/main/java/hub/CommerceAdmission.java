package hub;

import io.micrometer.core.instrument.MeterRegistry;
import java.util.*;
import java.util.concurrent.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;
import hub.CommerceCheckout.*;

/** The local queue and shared rate counter are outside the transaction. Neither holds nor grants stock. */
@Service
class CommerceAdmission {
    private static final DefaultRedisScript<Long> COUNTER = new DefaultRedisScript<>("""
        local visits = redis.call('INCR',KEYS[1])
        if visits == 1 or redis.call('PTTL',KEYS[1]) < 0 then
          redis.call('PEXPIRE',KEYS[1],1000)
        end
        return visits
        """, Long.class);
    private final Semaphore slots = new Semaphore(4, true);
    private final CommerceCheckout checkout;
    private final CommerceCatalog catalog;
    private final MeterRegistry metrics;
    private final StringRedisTemplate redis;
    private final int limit;

    CommerceAdmission(CommerceCheckout checkout, CommerceCatalog catalog, MeterRegistry metrics,
                      StringRedisTemplate redis, @Value("${demo.flash.limit:300}") int limit) {
        this.checkout = checkout;
        this.catalog = catalog;
        this.metrics = metrics;
        this.redis = redis;
        this.limit = limit;
    }

    private boolean throttled(long id) {
        try {
            var count = redis.execute(COUNTER, List.of("chref:promo:rate:" + id));
            return count != null && count > limit;
        } catch (DataAccessException failure) {
            metrics.counter("climbhub.promotion.redis.fallback").increment();
            return false;
        }
    }

    private Result guarded(long id, Claim requested) {
        boolean slowDown = throttled(id);
        try {
            if (!slots.tryAcquire(8, TimeUnit.SECONDS)) throw new Fault(429, "抢购繁忙，请保留编号重试");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new Fault(503, "处理被中断，请查询订单后重试");
        }
        try {
            return checkout.campaign(id, requested, true, slowDown);
        } finally {
            slots.release();
        }
    }

    public Result buy(long id, Claim requested) {
        String outcome = "failure";
        try {
            CommerceCheckout.checkRequest(requested.requestId());
            Boolean baseline = catalog.baseline(id);
            if (baseline == null) throw new Fault(404, "活动不可用");
            Result result = baseline ? checkout.campaign(id, requested, false, false) : guarded(id, requested);
            outcome = result.replay() ? "replay" : "success";
            return result;
        } catch (Fault e) {
            if (e.status == 429) outcome = "throttled";
            else if (e.status < 500) outcome = e.getMessage().equals("已售罄") ? "sold_out" : "rejected";
            throw e;
        } finally {
            metrics.counter("climbhub.promotion.requests", "result", outcome).increment();
        }
    }
}
