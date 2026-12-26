package hub;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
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

    record ReceiptView(boolean replay, Visit visit, Integer remaining) {}
    record Redemption(long cardId, String requestId, Long memberId, Long orderId) {}

    // 同一快照读取撤销状态和当前余额。未查询到可能仍在处理，GET 绝不补写核销。
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public ReceiptView result(long shop, String request) {
        var actor = auth.shop(shop);
        checkRequest(request);
        var visit = store.submitted(shop, actor.id(), request);
        if (visit == null) throw new Fault(404, "暂未查到本人在本店的这笔核销");
        return new ReceiptView(true, visit, store.remaining(visit.cardId()));
    }

    @Transactional
    public ReceiptView verify(long shop, Redemption in) {
        var actor = auth.shop(shop);
        checkRequest(in.requestId());
        // Redemptions and reversals at all shops serialize on this same row, never on a local shop balance.
        var b = store.lockBalance(in.cardId(), actor.orgId());
        if (b == null) throw new Fault(404, "未找到本主体卡券");
        if ((in.memberId() != null && in.memberId() != b.memberId()) ||
                (in.orderId() != null && in.orderId() != b.orderId()))
            throw new Fault(409, "会员或订单与卡券不一致，请重新核对");
        if (!store.allows(b.id(), shop)) throw new Fault(403, "该卡不适用于本店");
        var prior = store.receipts(b.id(), actor.id(), in.requestId());
        if (!prior.isEmpty()) {
            var receipt = prior.getFirst();
            if (receipt.cardId() != b.id() || receipt.shopId() != shop || receipt.operatorId() != actor.id())
                throw new Fault(409, "核销编号已用于其他请求");
            return new ReceiptView(true, store.visit(receipt.id()), b.remaining());
        }

        var now = clock.now();
        switch (b.status(now)) {
            case "UNUSED", "ACTIVE" -> { }
            case "EXHAUSTED" -> throw new Fault(409, "该卡已无剩余次数");
            default -> throw new Fault(409, "不在卡券有效期内");
        }
        try {
            store.use(b.id(), shop, actor.id(), in.requestId(), now);
        } catch (DuplicateKeyException duplicate) {
            throw new Fault(409, "核销编号已用于其他请求");
        }
        long visit = store.insertedId();
        if (store.activateAndDebit(b.id(), now) != 1) throw new Fault(409, "余额变化，请核对");
        auth.audit("VERIFY", "shop=" + shop + " card=" + b.id() + " visit=" + visit);
        return new ReceiptView(false, store.visit(visit), store.remaining(b.id()));
    }

    record Reversal(long visitId, String reason) {}

    @Transactional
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
