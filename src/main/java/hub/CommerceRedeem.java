package hub;

import org.slf4j.MDC;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import hub.CommerceStore.Attempt;
import hub.CommerceStore.Balance;
import hub.CommerceStore.Visit;
import static hub.CommerceCheckout.checkRequest;

@Service
class CommerceRedeem {
    private final Auth auth;
    private final Timebox clock;
    private final CommerceStore store;

    CommerceRedeem(Auth auth, Timebox clock, CommerceStore store) {
        this.auth = auth;
        this.clock = clock;
        this.store = store;
    }

    enum Status { SUCCEEDED, REVERSED, REJECTED, CANCELLED }
    record ReceiptView(Status status, boolean replay, boolean retry, Visit visit, Integer remaining,
                       long cardId, long memberId, long orderId, String message, String traceId) {}
    record Redemption(long cardId, String requestId, Long memberId, Long orderId) {}

    private ReceiptView receipt(Attempt a, boolean replay, boolean retry) {
        Visit visit = a.visitId() == null ? null : store.visit(a.visitId());
        Status status = a.cancelled() ? Status.CANCELLED : a.rejection() != null ? Status.REJECTED
                : visit.reversed() ? Status.REVERSED : Status.SUCCEEDED;
        String message = a.cancelled() ? "该核销请求已取消，原编号不能再次核销" : a.rejection();
        return new ReceiptView(status, replay, retry, visit, a.remaining(), a.cardId(), a.memberId(), a.orderId(),
                message, MDC.get("traceId"));
    }

    // One snapshot for the attempt, any reversal and the current balance. 404 is never a decision.
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public ReceiptView result(long shop, String request) {
        var actor = auth.shop(shop);
        checkRequest(request);
        var attempt = store.attempt(actor.id(), request);
        if (attempt == null || attempt.shopId() != shop)
            throw new Fault(404, "暂未查到本人在本店的这笔核销，原请求可能仍在处理");
        return receipt(attempt, true, false);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public ReceiptView verify(long shop, Redemption in) {
        return decide(shop, in, false);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public ReceiptView cancel(long shop, Redemption in) {
        return decide(shop, in, true);
    }

    private Balance lockCard(long shop, Actor actor, Redemption in) {
        checkRequest(in.requestId());
        Balance b;
        try (var ignored = Diagnostics.stage("balance")) {
            b = store.lockBalance(in.cardId(), actor.orgId());
        }
        if (b == null) throw new Fault(404, "未找到本主体卡券");
        Diagnostics.mark("cardlocked");
        // Older clients can omit these immutable identifiers but cannot contradict the card.
        if ((in.memberId() != null && in.memberId() != b.memberId()) ||
                (in.orderId() != null && in.orderId() != b.orderId()))
            throw new Fault(409, "会员或订单与卡券不一致，请重新核对");
        if (!store.allows(b.id(), shop)) throw new Fault(403, "该卡不适用于本店");
        return b;
    }

    private ReceiptView decide(long shop, Redemption in, boolean cancel) {
        var actor = auth.shop(shop);
        // The card lock orders cancellation, verification and reversal across shops and JVMs.
        // READ COMMITTED sees the previous writer's decision even if we blocked acquiring the lock.
        var b = lockCard(shop, actor, in);
        String request = in.requestId();
        var prior = store.attempt(actor.id(), request);
        if (prior != null) {
            if (prior.cardId() != b.id() || prior.shopId() != shop) throw conflict();
            if (prior.rejection() == null) return receipt(prior, true, false);
        }

        var now = clock.now();
        String rejection = cancel ? null : switch (b.status(now)) {
            case "UNUSED", "ACTIVE" -> null;
            case "EXHAUSTED" -> "该卡已无剩余次数";
            default -> "不在卡券有效期内";
        };
        Long visit = null;
        Integer remaining = b.remaining();
        Attempt decision;
        try {
            if (!cancel && rejection == null) {
                store.use(b.id(), shop, actor.id(), request, now, b.memberId());
                visit = store.insertedId();
                if (store.activateAndDebit(b.id(), now) != 1) throw new Fault(409, "余额变化，请核对");
                remaining = store.remaining(b.id());
            }
            decision = new Attempt(b.id(), shop, b.memberId(), b.orderId(), remaining, visit, rejection, cancel);
            if (prior == null) store.decide(actor.id(), request, decision, now);
            else if (store.retry(actor.id(), request, decision, now) != 1) throw conflict();
        } catch (DuplicateKeyException duplicate) {
            // Another card under this operator or another operator on this card used the same ID.
            // Roll back even if the visit and debit already ran.
            throw conflict();
        }
        String action = cancel ? "VERIFY_CANCEL" : rejection == null ? "VERIFY" : "VERIFY_REJECT";
        auth.audit(action, "shop=" + shop + " card=" + b.id() + " request=" + request
                + (visit == null ? "" : " visit=" + visit) + (rejection == null ? "" : " reason=" + rejection));
        // Returning the rejection lets the proxy commit its durable identity before HTTP 409.
        return receipt(decision, false, !cancel && prior != null);
    }

    private static Fault conflict() { return new Fault(409, "核销编号已用于其他请求"); }

    record Reversal(long visitId, String reason) {}

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Visit reverse(long shop, Reversal in) {
        var actor = auth.shop(shop);
        if (in.reason() == null || in.reason().isBlank() || in.reason().length() > 200)
            throw new Fault(400, "请填写 1~200 字撤销原因");
        Long card = store.originalCard(in.visitId(), shop);
        if (card == null || store.lockBalance(card, actor.orgId()) == null)
            throw new Fault(404, "未找到本店核销流水");
        if (store.visit(in.visitId()).reversed()) throw new Fault(409, "该流水已撤销");
        store.reverse(in.visitId(), actor.id(), clock.now(), in.reason().strip());
        store.recompute(card);
        auth.audit("REVERSE", "shop=" + shop + " card=" + card + " visit=" + in.visitId());
        return store.visit(in.visitId());
    }
}
