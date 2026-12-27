package hub;

import java.time.LocalDateTime;
import java.util.Objects;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import hub.CommerceCatalog.Product;
import hub.CommerceCatalog.Promotion;

/** Single commit boundary for both ordinary tickets and time-limited campaigns. */
@Service
class CommerceCheckout {
    private final Auth auth;
    private final Timebox clock;
    private final CommerceStore store;
    private final CommerceCatalog catalog;
    private final Commerce commerce;
    private final SaleEvents events;

    CommerceCheckout(Auth auth, Timebox clock, CommerceStore store, CommerceCatalog catalog,
                     Commerce commerce, SaleEvents events) {
        this.auth = auth;
        this.clock = clock;
        this.store = store;
        this.catalog = catalog;
        this.commerce = commerce;
        this.events = events;
    }

    record Payment(long productId, int price, String requestId, Long revision) {}
    record Claim(long productId, int price, String requestId, long revision, long productRevision) {}
    record Result(boolean replay, Commerce.Card card) {}

    static void checkRequest(String id) {
        if (id == null || !id.matches("[a-zA-Z0-9_-]{1,80}")) throw new Fault(400, "需要有效请求编号");
    }

    private long lockBuyer(String request) {
        long buyer = auth.require("USER").id();
        checkRequest(request);
        if (store.lockBuyer(buyer) == null) throw Auth.denied();
        return buyer;
    }

    private Result replay(long buyer, String request, long product, int price, Long campaign) {
        var paid = store.purchase(buyer, request);
        if (paid == null) return null;
        if (paid.productId() != product || paid.price() != price || !Objects.equals(paid.campaignId(), campaign))
            throw new Fault(409, "支付编号已用于其他订单");
        return new Result(true, commerce.issued(paid.id()));
    }

    @Transactional
    public Result ordinary(Payment in) {
        long buyer = lockBuyer(in.requestId());
        Result prior = replay(buyer, in.requestId(), in.productId(), in.price(), null);
        if (prior != null) return prior;
        var product = catalog.ordinary(in.productId());
        if (product == null) throw new Fault(404, "该票卡暂不可购买");
        if (product.price() != in.price()) throw new Fault(409, "票价已变化，请刷新后重新确认");
        Fault.check(in.revision() != null, "缺少商品版本，请刷新后重新确认权益");
        if (product.revision() != in.revision()) throw new Fault(409, "权益已变化，请刷新后重新确认");
        if (catalog.sell(product.id()) != 1) throw soldOut();
        return issue(buyer, product, in.requestId(), product.price(), clock.now(), null, null);
    }

    private static Fault soldOut() { return new Fault(409, "已售罄"); }

    @Transactional
    public Result campaign(long id, Claim in, boolean guarded, boolean throttled) {
        long buyer = auth.require("USER").id();
        // Fast rejection never confirms an order. MySQL must agree even when Redis is unavailable or stale.
        if (guarded && catalog.closed(id, in.productId(), in.price(), in.revision(), in.productRevision(),
                buyer, in.requestId(), clock.now())) throw soldOut();
        if (throttled && store.purchase(buyer, in.requestId()) == null)
            throw new Fault(429, "当前抢购请求较多，请保留请求编号稍后重试");
        if (store.lockBuyer(buyer) == null) throw Auth.denied();
        Result prior = replay(buyer, in.requestId(), in.productId(), in.price(), id);
        if (prior != null) return prior;

        Product p = catalog.promoted(in.productId());
        if (p == null) throw new Fault(404, "该票卡暂不可购买");
        Promotion c = catalog.lockPromotion(id, p.id());
        if (c == null || c.hidden() || !c.enabled() || c.price() > p.price()) throw new Fault(404, "活动不可用");
        if (c.price() != in.price() || c.revision() != in.revision() || p.revision() != in.productRevision())
            throw new Fault(409, "活动或商品已更新，请刷新后重新确认");
        int slot = catalog.bought(id, buyer) + 1;
        if (slot > c.limitPerUser()) throw new Fault(409, "已达到本活动限购数量，请查看已有订单");
        LocalDateTime now = clock.now(); // Determine eligibility AFTER waiting for the row lock.
        switch (c.status(now, true)) {
            case "UPCOMING" -> throw new Fault(409, "活动尚未开始");
            case "ENDED" -> throw new Fault(409, "活动已结束");
            case "SOLD_OUT" -> throw soldOut();
            case "LIVE" -> { }
            default -> throw new Fault(404, "活动不可用");
        }
        if (catalog.claim(id, now) != 1) throw new Fault(409, "活动状态变化，请重试");
        return issue(buyer, p, in.requestId(), c.price(), now, c, slot);
    }

    private Result issue(long buyer, Product p, String request, int price, LocalDateTime now,
                         Promotion campaign, Integer slot) {
        store.ensureMember(store.shopOrg(p.shopId()), buyer, now);
        long member = store.insertedId();
        store.issueOrder(member, buyer, request, p, price, now, campaign == null ? null : campaign.id(),
                campaign == null ? null : campaign.title(), slot, campaign == null ? null : campaign.limitPerUser());
        long order = store.insertedId();
        store.issueCard(order, p.uses(), now.plusDays(30));
        long card = store.insertedId();
        if (store.copyScope(card, p.id()) == 0) throw new Fault(409, "票卡缺少适用门店");
        events.record(order);
        auth.audit("MOCK_PAY", "shop=" + p.shopId() + " order=" + order + " card=" + card);
        return new Result(false, commerce.issued(order));
    }
}
