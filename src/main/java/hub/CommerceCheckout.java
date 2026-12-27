package hub;

import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Objects;
import java.util.function.Supplier;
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

    // 只有进入买家锁、先查过原单后作出的业务裁决，才通知普通购票端结束本次确认。
    static final class Rejected extends Fault {
        Rejected(int status, String message) { super(status, message); }
    }

    static void checkRequest(String id) {
        if (id == null || !id.matches("[a-zA-Z0-9_-]{1,80}")) throw new Fault(400, "需要有效请求编号");
    }

    // These intervals include network, driver, mapper and possible lock waits.
    private static <T> T timed(String stage, Supplier<T> work) {
        try (var ignored = Diagnostics.stage(stage)) {
            return work.get();
        }
    }

    private void lockBuyer(long buyer) {
        if (timed("buyer", () -> store.lockBuyer(buyer)) == null) throw Auth.denied();
    }

    private Result replay(long buyer, String request, long product, int price, Long campaign) {
        var paid = timed("receipt", () -> store.purchase(buyer, request));
        if (paid == null) return null;
        if (paid.productId() != product || paid.price() != price || !Objects.equals(paid.campaignId(), campaign))
            throw new Rejected(409, "支付编号已用于其他订单");
        return new Result(true, timed("replay", () -> commerce.issued(paid.id())));
    }

    @Transactional
    public Result ordinary(Payment in) {
        long buyer = auth.require("USER").id();
        checkRequest(in.requestId());
        lockBuyer(buyer);
        Result prior = replay(buyer, in.requestId(), in.productId(), in.price(), null);
        if (prior != null) return prior;
        var product = timed("product", () -> catalog.ordinary(in.productId()));
        if (product == null) throw new Rejected(404, "该票卡暂不可购买");
        Diagnostics.mark("productlocked");
        if (product.price() != in.price()) throw new Rejected(409, "票价已变化，请刷新后重新确认");
        if (in.revision() == null) throw new Rejected(400, "缺少商品版本，请刷新后重新确认权益");
        if (product.revision() != in.revision()) throw new Rejected(409, "权益已变化，请刷新后重新确认");
        if (timed("stock", () -> catalog.sell(product.id())) != 1) throw new Rejected(409, "已售罄");
        return issue(buyer, product, in.requestId(), product.price(), clock.now(), null, null);
    }

    private static Fault soldOut() { return new Fault(409, "已售罄"); }

    @Transactional
    public Result campaign(long id, Claim in, boolean guarded, boolean throttled) {
        long buyer = auth.require("USER").id();
        // Fast rejection never confirms an order. MySQL must agree even when Redis is unavailable or stale.
        if (guarded && timed("precheck", () -> catalog.closed(id, in.productId(), in.price(), in.revision(),
                in.productRevision(), buyer, in.requestId(), clock.now()))) {
            Diagnostics.mark("fastreject");
            throw soldOut();
        }
        if (throttled && store.purchase(buyer, in.requestId()) == null)
            throw new Fault(429, "当前抢购请求较多，请保留请求编号稍后重试");
        lockBuyer(buyer);
        Result prior = replay(buyer, in.requestId(), in.productId(), in.price(), id);
        if (prior != null) return prior;

        Product p = timed("product", () -> catalog.promoted(in.productId()));
        if (p == null) throw new Fault(404, "该票卡暂不可购买");
        Diagnostics.mark("productlocked");
        // Every checkout for this buyer already holds the account row. Read their count
        // before contending for the campaign, but compare to the limit from the locked row.
        int slot = timed("quota", () -> catalog.bought(id, buyer)) + 1;
        Promotion c = timed("promotion", () -> catalog.lockPromotion(id, p.id()));
        if (c != null) Diagnostics.mark("locked");
        if (c == null || c.hidden() || !c.enabled() || c.price() > p.price()) throw new Fault(404, "活动不可用");
        if (c.price() != in.price() || c.revision() != in.revision() || p.revision() != in.productRevision())
            throw new Fault(409, "活动或商品已更新，请刷新后重新确认");
        if (slot > c.limitPerUser()) throw new Fault(409, "已达到本活动限购数量，请查看已有订单");
        LocalDateTime now = clock.now(); // Determine eligibility AFTER waiting for the row lock.
        switch (c.status(now, true)) {
            case "UPCOMING" -> throw new Fault(409, "活动尚未开始");
            case "ENDED" -> throw new Fault(409, "活动已结束");
            case "SOLD_OUT" -> throw soldOut();
            case "LIVE" -> { }
            default -> throw new Fault(404, "活动不可用");
        }
        if (timed("stock", () -> catalog.claim(id, now)) != 1) throw new Fault(409, "活动状态变化，请重试");
        return issue(buyer, p, in.requestId(), c.price(), now, c, slot);
    }

    private Result issue(long buyer, Product p, String request, int price, LocalDateTime chargedAt,
                         Promotion campaign, Integer slot) {
        // MySQL DATETIME(6) 与首个 HTTP 回执共用微秒精度，避免实时模式重放时出现纳秒差异。
        var now = chargedAt.truncatedTo(ChronoUnit.MICROS);
        var activateBy = now.plusDays(30);
        long member, order, card;
        try (var ignored = Diagnostics.stage("member")) {
            // The member upsert can reuse an existing id. Keep LAST_INSERT_ID(id) for that case.
            store.ensureMember(p.shopId(), buyer, now);
            member = store.insertedId();
        }
        try (var ignored = Diagnostics.stage("order")) {
            var id = new CommerceStore.GeneratedId();
            store.issueOrder(id, member, buyer, request, p, price, now, campaign == null ? null : campaign.id(),
                    campaign == null ? null : campaign.title(), slot, campaign == null ? null : campaign.limitPerUser());
            order = id.require();
        }
        try (var ignored = Diagnostics.stage("card")) {
            var id = new CommerceStore.GeneratedId();
            store.issueCard(id, order, p.uses(), activateBy);
            card = id.require();
            if (store.copyScope(card, p.id()) == 0) throw new Fault(409, "票卡缺少适用门店");
        }
        try (var ignored = Diagnostics.stage("outbox")) {
            events.record(order);
        }
        try (var ignored = Diagnostics.stage("audit")) {
            auth.audit("MOCK_PAY", "shop=" + p.shopId() + " order=" + order + " card=" + card);
        }
        // 新卡在提交前无人能核销。直接使用已锁定商品和刚写入的订单快照，仅读取实际复制的门店范围。
        // 原单重放仍从数据库读取当前卡余额、激活时间，不能复用首次发卡时的状态。
        var initial = new CommerceStore.Balance(card, order, member, p.shopId(), p.shopName(), p.name(),
                p.type(), price, p.uses(), p.uses(), p.days(), now, null, activateBy);
        return new Result(false, timed("issued", () -> commerce.cards(List.of(initial)).getFirst()));
    }
}
