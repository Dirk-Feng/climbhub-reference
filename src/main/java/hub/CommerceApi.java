package hub;

import java.util.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import hub.CommerceStore.*;

@RestController
@RequestMapping("/api")
class CommerceApi {
    private final Auth auth;
    private final Timebox clock;
    private final CommerceStore store;
    private final Commerce commerce;

    CommerceApi(Auth auth, Timebox clock, CommerceStore store, Commerce commerce) {
        this.auth = auth;
        this.clock = clock;
        this.store = store;
        this.commerce = commerce;
    }

    @GetMapping("/shops/{shop}/products")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> products(@PathVariable long shop) {
        auth.publicShop(shop);
        return commerce.products(shop);
    }

    @GetMapping("/merchant/{shop}/products")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> offers(@PathVariable long shop) {
        auth.shop(shop);
        return commerce.products(shop, false);
    }

    record ProductInput(Long id, Long shopId, String name, String type, int price, Integer uses,
                        int days, Boolean enabled, List<Long> shopIds, List<String> shopNames, Long revision) {}

    @PostMapping("/merchant/{shop}/products")
    @Transactional
    public Map<String,Object> edit(@PathVariable long shop, @RequestBody ProductInput in) {
        var actor = auth.shop(shop);
        if (in.shopId() != null && in.shopId() != shop) throw new Fault(400, "销售门店不一致");
        if (in.name() == null || in.name().isBlank() || in.name().length() > 64)
            throw new Fault(400, "票卡名称需为 1~64 字");
        if (in.price() < 1 || in.price() > 999999 || in.days() < 1 || in.days() > 3650 || in.enabled() == null)
            throw new Fault(400, "请检查售价（1~999999 元）、有效期（1~3650 天）和在售状态");
        boolean valid = switch (in.type()) {
            case "SINGLE" -> Objects.equals(in.uses(), 1);
            case "COUNT" -> in.uses() != null && in.uses() >= 1 && in.uses() <= 1000;
            case "TIME" -> in.uses() == null;
            case null, default -> false;
        };
        if (!valid) throw new Fault(400, "单次票限 1 次，次卡 1~1000 次，时间卡无需次数");
        if (in.shopIds() == null || !in.shopIds().contains(shop) || in.shopIds().size() > 100
                || in.shopIds().size() != new HashSet<>(in.shopIds()).size())
            throw new Fault(400, "请包含销售店，适用店最多 100 家且不可重复");
        for (var id : in.shopIds()) {
            if (id == null || !actor.orgId().equals(store.shopOrg(id)))
                throw new Fault(403, "仅限本经营主体门店");
        }

        long revision=1;
        if (in.id()!=null) {
            Long previous=store.lockOfferForEdit(in.id(),shop);
            if (previous==null) throw new Fault(404,"本店无此票卡");
            if (in.revision()!=null && !previous.equals(in.revision())) throw new Fault(409,"票卡已更新，请刷新后编辑");
            revision=previous+1;
        }
        var p = new Offer(in.id()==null ? 0L : in.id(),shop,in.name().strip(),in.type(),in.price(),
                          in.uses(),in.days(),in.enabled(),revision);
        if (in.id()==null) {
            store.insertOffer(p);
            p = new Offer(store.insertedId(),shop,p.name(),p.type(),p.price(),p.uses(),p.days(),p.enabled(),revision);
        } else {
            store.updateOffer(p);
            store.clearScope(p.id());
        }
        for (var id : in.shopIds()) store.addShop(p.id(), id);
        auth.audit("PRODUCT", "shop=" + shop + " product=" + p.id() + " price=" + p.price() + " enabled=" + p.enabled());
        return commerce.offer(p, false);
    }

    private static void checkRequest(String id) {
        if (id == null || !id.matches("[a-zA-Z0-9_-]{1,80}")) throw new Fault(400, "需要有效请求编号");
    }

    record Payment(long productId, int price, String requestId, Long revision) {}

    @PostMapping("/pay")
    @Transactional
    public Map<String,Object> pay(@RequestBody Payment in) {
        long buyer = auth.require("USER").id();
        checkRequest(in.requestId());
        // Serialize retries even when no membership exists yet. Retries resolve before checking the live offer.
        store.lockBuyer(buyer);
        var paid = store.purchase(buyer, in.requestId());
        if (paid != null) {
            if (paid.productId() != in.productId() || paid.price() != in.price())
                throw new Fault(409, "支付编号已用于其他订单");
            return Map.of("replay", true, "card", commerce.card(store.issued(paid.id()), clock.now()));
        }

        var p = store.lockOfferForSale(in.productId());
        if (p == null) throw new Fault(404, "该票卡暂不可购买");
        if (p.price() != in.price()) throw new Fault(409, "票价已变化，请刷新后重新确认");
        if (in.revision()!=null && p.revision()!=in.revision()) throw new Fault(409,"权益已变化，请刷新后重新确认");
        var now = clock.now();
        store.ensureMember(store.shopOrg(p.shopId()), buyer, now);
        long member = store.insertedId();
        store.issueOrder(member, buyer, in.requestId(), p, now);
        long order = store.insertedId();
        store.issueCard(order, p.uses(), now.plusDays(30));
        long card = store.insertedId();
        if (store.copyScope(card, p.id()) == 0) throw new Fault(409, "票卡缺少适用门店");
        auth.audit("MOCK_PAY", "shop=" + p.shopId() + " order=" + order + " card=" + card);
        return Map.of("replay", false, "card", commerce.card(store.issued(order), now));
    }

    @GetMapping("/wallet")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Map<String,Object> wallet() {
        long buyer = auth.require("USER").id();
        var now = clock.now();
        return Map.of("cards", store.wallet(buyer).stream().map(b -> commerce.card(b, now)).toList(),
                      "visits", store.ownVisits(buyer));
    }

    @GetMapping("/merchant/{shop}/members")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> members(@PathVariable long shop, @RequestParam(defaultValue="") String q) {
        var actor = auth.shop(shop);
        String text = q.strip();
        Long id = text.matches("[0-9]{1,18}") ? Long.valueOf(text) : null;
        var now = clock.now();
        return store.members(actor.orgId(), text, id).stream().map(m -> Map.<String,Object>of(
                "id", m.id(), "name", m.name(),
                "cards", store.memberCards(m.id()).stream().map(b -> commerce.card(b, now)).toList(),
                "visits", store.memberVisits(m.id()))).toList();
    }

    record Redemption(long cardId, String requestId) {}

    @PostMapping("/merchant/{shop}/verify")
    @Transactional
    public Map<String,Object> verify(@PathVariable long shop, @RequestBody Redemption in) {
        var actor = auth.shop(shop);
        checkRequest(in.requestId());
        // Redemptions and reversals at all shops serialize on this same row, never on a local shop balance.
        var b = store.lockBalance(in.cardId(), actor.orgId());
        if (b == null) throw new Fault(404, "未找到本主体卡券");
        if (!store.allows(b.id(), shop)) throw new Fault(403, "该卡不适用于本店");
        var prior = store.receipts(b.id(), actor.id(), in.requestId());
        if (!prior.isEmpty()) {
            var receipt = prior.getFirst();
            if (receipt.cardId() != b.id() || receipt.shopId() != shop || receipt.operatorId() != actor.id())
                throw new Fault(409, "核销编号已用于其他请求");
            return Map.of("replay", true, "visit", store.visit(receipt.id()));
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
        store.activateAndDebit(b.id(), now);
        auth.audit("VERIFY", "shop=" + shop + " card=" + b.id() + " visit=" + visit);
        return Map.of("replay", false, "visit", store.visit(visit));
    }

    record Reversal(long visitId, String reason) {}

    @PostMapping("/merchant/{shop}/reverse")
    @Transactional
    public Visit reverse(@PathVariable long shop, @RequestBody Reversal in) {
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

    @GetMapping("/merchant/{shop}/ledger")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Map<String,Object> ledger(@PathVariable long shop) {
        auth.shop(shop);
        var sales = store.sales(shop);
        var visits = store.shopVisits(shop);
        long reversed = visits.stream().filter(Visit::reversed).count();
        return Map.of("sales", sales.stream().mapToLong(Sale::price).sum(), "orderCount", sales.size(),
                      "visitCount", visits.size(), "reversalCount", reversed, "validCount", visits.size() - reversed,
                      "orders", sales, "visits", visits);
    }
}
