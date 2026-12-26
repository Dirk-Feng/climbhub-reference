package hub;

import java.time.LocalDateTime;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;
import hub.CommerceStore.*;

@Service
class Commerce {
    private final CommerceStore store;

    Commerce(CommerceStore store) { this.store = store; }

    /** Used after the caller has established visibility of the selling shop. */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> products(long shopId) {
        return products(shopId, true);
    }

    List<Map<String,Object>> products(long shopId, boolean onlyPublic) {
        return store.offers(shopId, onlyPublic).stream().map(p -> offer(p, onlyPublic)).toList();
    }

    Map<String,Object> offer(Offer p, boolean onlyPublic) {
        var shops = store.productShops(p.id(), onlyPublic);
        var result = new LinkedHashMap<String,Object>();
        result.put("id", p.id());
        result.put("revision", p.revision());
        result.put("shopId", p.shopId());
        result.put("name", p.name());
        result.put("type", p.type());
        result.put("price", p.price());
        result.put("uses", p.uses());
        result.put("days", p.days());
        result.put("enabled", p.enabled());
        result.put("shopIds", shops.stream().map(ShopRef::id).toList());
        result.put("shopNames", shops.stream().map(ShopRef::name).toList());
        return result;
    }

    record Card(long id, long orderId, long memberId, long shopId, String shopName, String name, String type,
                int price, Integer uses, Integer remaining, int days, List<Long> shopIds, List<String> shopNames,
                LocalDateTime purchasedAt, LocalDateTime activatedAt, LocalDateTime activateBy,
                LocalDateTime expiresAt, String status) {}

    Card card(Balance b, LocalDateTime at) {
        var shops = store.cardShops(b.id(), false);
        return new Card(b.id(), b.orderId(), b.memberId(), b.shopId(), b.shopName(), b.name(), b.type(), b.price(),
                b.uses(), b.remaining(), b.days(), shops.stream().map(ShopRef::id).toList(),
                shops.stream().map(ShopRef::name).toList(), b.purchasedAt(), b.activatedAt(), b.activateBy(),
                b.expiresAt(), b.status(at));
    }

    /** Never send card, member, buyer, order or visit identifiers to the guide. */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> eligible(long userId, LocalDateTime at) {
        List<Map<String,Object>> result = new ArrayList<>();
        for (var b : store.wallet(userId)) {
            if (!"COUNT".equals(b.type()) || !Set.of("UNUSED", "ACTIVE").contains(b.status(at))) continue;
            var ids = store.cardShops(b.id(), true).stream().map(ShopRef::id).toList();
            if (!ids.isEmpty()) result.add(Map.of(
                    "shopIds", ids, "remaining", b.remaining(), "expiresAt", b.expiresAt()));
        }
        return result;
    }
}
