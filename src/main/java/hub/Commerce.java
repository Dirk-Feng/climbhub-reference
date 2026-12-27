package hub;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.LocalDateTime;
import java.util.*;
import java.util.stream.Collectors;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;
import hub.CommerceStore.*;
import hub.CommerceCatalog.*;

@Service
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
class Commerce {
    private final CommerceStore store;
    private final CommerceCatalog catalog;
    private final CommerceReports reports;
    private final Auth auth;
    private final Timebox clock;

    Commerce(CommerceStore store, CommerceCatalog catalog, CommerceReports reports, Auth auth, Timebox clock) {
        this.store = store;
        this.catalog = catalog;
        this.reports = reports;
        this.auth = auth;
        this.clock = clock;
    }

    record Window(int page, int size) {
        Window {
            Fault.check(page > 0 && size > 0 && size <= 100, "页码从 1 开始，每页 1 至 100 条");
        }
        long offset() { return ((long)page - 1) * size; }
        <T> Page<T> result(List<T> rows, long total) { return new Page<>(rows, page, size, total); }
    }
    record Page<T>(List<T> items, int page, int size, long total) {}

    record Item(long id, long revision, long shopId, String shopName, String name, String type,
                int price, Integer uses, int days, List<Long> shopIds, List<String> shopNames,
                boolean enabled, boolean hidden, Integer stock,
                @JsonInclude(JsonInclude.Include.NON_NULL) Integer sold, Integer remaining) {
        boolean available() { return enabled && !hidden && (remaining == null || remaining > 0); }
    }

    static Integer minPrice(List<Item> products) {
        return products.stream().filter(p -> "SINGLE".equals(p.type()) && p.available())
                .map(Item::price).min(Integer::compareTo).orElse(null);
    }

    private List<Item> items(List<Product> products, boolean open) {
        if (products.isEmpty()) return List.of();
        var ids = products.stream().map(Product::id).toList();
        var scopes = catalog.productScope(ids, open).stream().collect(Collectors.groupingBy(Scope::ownerId));
        return products.stream().map(p -> {
            var shops = scopes.getOrDefault(p.id(), List.of());
            return new Item(p.id(), p.revision(), p.shopId(), p.shopName(), p.name(), p.type(),
                    p.price(), p.uses(), p.days(), shops.stream().map(Scope::shopId).toList(),
                    shops.stream().map(Scope::name).toList(), p.enabled(), p.hidden(),
                    p.stock(), open ? null : p.sold(), p.stock() == null ? null : p.stock() - p.sold());
        }).toList();
    }

    public Map<Long,List<Item>> productsBatch(List<Long> shopIds) {
        if (shopIds.isEmpty()) return Map.of();
        return items(catalog.forShops(shopIds), true).stream().collect(Collectors.groupingBy(Item::shopId));
    }

    public List<Item> products(long shop) {
        auth.publicShop(shop);
        return productsBatch(List.of(shop)).getOrDefault(shop, List.of());
    }

    public List<Item> staffProducts(long shop) {
        auth.shop(shop);
        return items(catalog.catalog(shop, null, false, Integer.MAX_VALUE, 0), false);
    }

    public Page<Item> products(Long shop, String type, boolean open, Window w) {
        if (!open) auth.require("PLATFORM");
        var rows = catalog.catalog(shop, type, open, w.size(), w.offset());
        return w.result(items(rows, open), catalog.productCount(shop, type, open));
    }

    public Item item(long id, boolean open) {
        Product row = catalog.item(id, open);
        if (row == null) throw new Fault(404, "未找到该商品");
        return items(List.of(row), open).getFirst();
    }

    record Campaign(long id, long revision, long productId, Item product, long shopId, String title, int price,
                    LocalDateTime start, LocalDateTime end, int stock,
                    @JsonInclude(JsonInclude.Include.NON_NULL) Integer sold, int remaining, int limitPerUser,
                    boolean enabled, boolean hidden, String status,
                    @JsonInclude(JsonInclude.Include.NON_NULL) Long revenue) {}
    record Eligibility(boolean eligible, String status, int bought, int limitPerUser) {}

    private List<Campaign> campaigns(List<Promotion> rows, boolean open) {
        if (rows.isEmpty()) return List.of();
        var ids = rows.stream().map(Promotion::productId).distinct().toList();
        var products = catalog.forProducts(ids);
        var visible = products.stream().filter(Product::shopVisible).map(Product::id).collect(Collectors.toSet());
        var items = items(products, open).stream().collect(Collectors.toMap(Item::id, p -> p));
        var now = clock.now();
        return rows.stream().map(c -> {
            Item p = items.get(c.productId());
            String status = c.status(now, visible.contains(p.id()) && p.enabled() && !p.hidden() && c.price() <= p.price());
            return new Campaign(c.id(), c.revision(), c.productId(), p, p.shopId(), c.title(), c.price(),
                    c.start(), c.end(), c.stock(), open ? null : c.sold(), c.stock()-c.sold(), c.limitPerUser(),
                    c.enabled(), c.hidden(), status, open ? null : (long)c.price()*c.sold());
        }).toList();
    }

    public Page<Campaign> promotions(Long shop, boolean open, Window w) {
        if (!open) auth.require("PLATFORM");
        var rows = catalog.promotions(shop, open, w.size(), w.offset());
        return w.result(campaigns(rows, open), catalog.promotionCount(shop, open));
    }

    public List<Campaign> staffCampaigns(long shop) {
        auth.shop(shop);
        return campaigns(catalog.promotions(shop, false, Integer.MAX_VALUE, 0), false);
    }

    public Campaign campaign(long id, boolean open) {
        var offer = catalog.promotion(id, open);
        if (offer == null) throw new Fault(404, "未找到该活动");
        return campaigns(List.of(offer), open).getFirst();
    }

    public Eligibility eligibility(long id) {
        long buyer = auth.require("USER").id();
        var offer = campaign(id, true);
        int bought = catalog.bought(id, buyer);
        String status = bought >= offer.limitPerUser() ? "LIMIT_REACHED" : offer.status();
        return new Eligibility(status.equals("LIVE"), status, bought, offer.limitPerUser());
    }

    record Card(long id, long orderId, long memberId, long shopId, String shopName, String name, String type,
                int price, Integer uses, Integer remaining, int days, List<Long> shopIds, List<String> shopNames,
                LocalDateTime purchasedAt, LocalDateTime activatedAt, LocalDateTime activateBy,
                LocalDateTime expiresAt, String status) {}

    private Map<Long,List<Scope>> scopes(List<Balance> rows, boolean open) {
        if (rows.isEmpty()) return Map.of();
        var ids = rows.stream().map(Balance::id).toList();
        return catalog.cardScope(ids, open).stream().collect(Collectors.groupingBy(Scope::ownerId));
    }

    private List<Card> cards(List<Balance> balances) {
        var scopes = scopes(balances, false);
        var at = clock.now();
        return balances.stream().map(b -> {
            var shops = scopes.getOrDefault(b.id(), List.of());
            return new Card(b.id(), b.orderId(), b.memberId(), b.shopId(), b.shopName(), b.name(), b.type(), b.price(),
                    b.uses(), b.remaining(), b.days(), shops.stream().map(Scope::shopId).toList(),
                    shops.stream().map(Scope::name).toList(), b.purchasedAt(), b.activatedAt(), b.activateBy(),
                    b.expiresAt(), b.status(at));
        }).toList();
    }

    Card issued(long orderId) { return cards(List.of(store.issued(orderId))).getFirst(); }

    record Wallet(List<Card> cards, List<Visit> visits, long cardCount, long visitCount) {}
    record Customer(long id, String name, List<Card> cards, List<Visit> visits) {}

    public Wallet wallet(Window w) {
        long buyer = auth.require("USER").id();
        return new Wallet(cards(store.wallet(buyer, w.size(), w.offset())),
                store.ownVisits(buyer, w.size(), w.offset()), reports.orderCount(buyer, null, null),
                store.visitCount(buyer));
    }

    enum SearchBy { ANY, MEMBER, CARD, NAME }

    public List<Customer> members(long shop, String q, SearchBy by, Window w) {
        var actor = auth.shop(shop);
        String text = q.strip();
        Long id = by != SearchBy.NAME && text.matches("[0-9]{1,18}") ? Long.valueOf(text) : null;
        if (by == SearchBy.CARD || by == SearchBy.MEMBER)
            Fault.check(id != null && id > 0, "请输入 1 至 18 位正整数编号");
        // 会员与卡券是两个编号空间，未指定类型时保留双方命中，交给前台核对。
        var members = store.members(actor.orgId(), text, by == SearchBy.CARD ? null : id,
                by == SearchBy.MEMBER ? null : id, w.size(), w.offset());
        if (members.isEmpty()) return List.of();
        var ids = members.stream().map(Member::id).toList();
        var cards = cards(store.memberCards(ids)).stream().collect(Collectors.groupingBy(Card::memberId));
        var visits = store.memberVisits(ids).stream().collect(Collectors.groupingBy(Visit::memberId));
        return members.stream().map(m -> new Customer(m.id(), m.name(), cards.getOrDefault(m.id(), List.of()),
                visits.getOrDefault(m.id(), List.of()))).toList();
    }

    record Benefit(String key, String type, List<Long> shopIds, Integer remaining,
                   LocalDateTime startsAt, LocalDateTime expiresAt, Integer activationDays, boolean eligible) {}

    // Preserve the same alias only inside this turn, including reads on a second JVM.
    // Include an unused card after its activation deadline if a prior simulated visit
    // could activate it. It cannot be used at that later date without that visit.
    public List<Benefit> benefits(long user, LocalDateTime at, String grant) {
        var rows = store.benefits(user,clock.now());
        if (rows.size()>256) throw new Fault(409,"票卡过多，请在票夹中核对");
        var scopes = scopes(rows,true);
        var usable = Set.of("UNUSED","ACTIVE");
        return rows.stream().filter(b -> usable.contains(b.status(at)) ||
                    b.activatedAt()==null && b.status(at).equals("EXPIRED"))
                .map(b -> new Benefit(Auth.digest(grant + ":" + b.id()), b.type(),
                    scopes.getOrDefault(b.id(),List.of()).stream().map(Scope::shopId).toList(),
                    b.remaining(), b.activatedAt()==null ? b.purchasedAt() : b.activatedAt(),
                    b.expiresAt(), b.activatedAt()==null ? b.days() : null, usable.contains(b.status(at))))
                .filter(b -> !b.shopIds().isEmpty()).toList();
    }

    record Pass(List<Long> shopIds, int remaining, LocalDateTime expiresAt) {}

    /** Never send card, member, buyer, order or visit identifiers to the guide. */
    public List<Pass> eligible(long userId, LocalDateTime at) {
        var balances = store.passes(userId).stream().filter(b -> Set.of("UNUSED","ACTIVE").contains(b.status(at))).toList();
        var scopes = scopes(balances, true);
        return balances.stream().map(b -> new Pass(scopes.getOrDefault(b.id(), List.of()).stream().map(Scope::shopId).toList(),
                b.remaining(), b.expiresAt())).filter(p -> !p.shopIds().isEmpty()).toList();
    }
}
