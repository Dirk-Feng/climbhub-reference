package hub;

import java.time.LocalDateTime;
import java.util.List;
import org.apache.ibatis.annotations.*;

@Mapper
interface CommerceStore {
    record Offer(long id, long shopId, String name, String type, int price, Integer uses, int days, boolean enabled, long revision) {}
    record ShopRef(long id, String name) {}

    @Select("SELECT LAST_INSERT_ID()")
    long insertedId();

    @Select("""
        SELECT id,shop_id,name,type,price,uses,days,enabled,revision FROM products
        WHERE shop_id=#{shopId} AND (enabled OR NOT #{onlyPublic}) ORDER BY id
        """)
    List<Offer> offers(long shopId, boolean onlyPublic);

    @Select("""
        SELECT s.id,s.name FROM product_scope ps JOIN shops s ON s.id=ps.shop_id
        WHERE ps.product_id=#{productId} AND (s.published OR NOT #{onlyPublic}) ORDER BY s.id
        """)
    List<ShopRef> productShops(long productId, boolean onlyPublic);

    @Select("SELECT org_id FROM shops WHERE id=#{shopId}")
    Long shopOrg(long shopId);

    @Select("SELECT revision FROM products WHERE id=#{id} AND shop_id=#{shopId} FOR UPDATE")
    Long lockOfferForEdit(long id, long shopId);

    @Insert("""
        INSERT INTO products(shop_id,name,type,price,uses,days,enabled)
        VALUES(#{shopId},#{name},#{type},#{price},#{uses},#{days},#{enabled})
        """)
    void insertOffer(Offer p);

    @Update("""
        UPDATE products SET name=#{name},type=#{type},price=#{price},uses=#{uses},days=#{days},enabled=#{enabled},revision=#{revision}
        WHERE id=#{id} AND shop_id=#{shopId}
        """)
    void updateOffer(Offer p);

    @Delete("DELETE FROM product_scope WHERE product_id=#{id}")
    void clearScope(long id);

    @Insert("INSERT INTO product_scope(product_id,shop_id) VALUES(#{id},#{shopId})")
    void addShop(long id, long shopId);

    record Purchase(long id, long productId, int price) {}

    @Select("SELECT id FROM accounts WHERE id=#{id} FOR UPDATE")
    long lockBuyer(long id);

    @Select("SELECT id,product_id,price FROM orders WHERE consumer_id=#{buyer} AND request_id=#{requestId}")
    Purchase purchase(long buyer, String requestId);

    @Select("""
        SELECT p.id,p.shop_id,p.name,p.type,p.price,p.uses,p.days,p.enabled,p.revision
        FROM products p JOIN shops s ON p.shop_id=s.id JOIN orgs g ON s.org_id=g.id
        WHERE p.id=#{id} AND p.enabled AND s.published AND g.active FOR SHARE
        """)
    Offer lockOfferForSale(long id);

    @Insert("""
        INSERT INTO members(org_id,consumer_id,joined_at) VALUES(#{org},#{buyer},#{now})
        ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """)
    void ensureMember(long org, long buyer, LocalDateTime now);

    @Insert("""
        INSERT INTO orders(member_id,consumer_id,request_id,product_id,shop_id,name,type,price,uses,days,purchased_at)
        VALUES(#{member},#{buyer},#{requestId},#{p.id},#{p.shopId},#{p.name},#{p.type},#{p.price},#{p.uses},
               #{p.days},#{now})
        """)
    void issueOrder(long member, long buyer, String requestId, Offer p, LocalDateTime now);

    @Insert("INSERT INTO cards(order_id,remaining,activate_by) VALUES(#{orderId},#{uses},#{activateBy})")
    void issueCard(long orderId, Integer uses, LocalDateTime activateBy);

    @Insert("""
        INSERT INTO card_scope(card_id,shop_id)
        SELECT #{cardId},shop_id FROM product_scope WHERE product_id=#{productId}
        """)
    int copyScope(long cardId, long productId);

    record Balance(long id, long orderId, long memberId, long shopId, String shopName, String name,
                   String type, int price, Integer uses, Integer remaining, int days,
                   LocalDateTime purchasedAt, LocalDateTime activatedAt, LocalDateTime activateBy) {
        LocalDateTime expiresAt() {
            return activatedAt == null ? activateBy : activatedAt.plusDays(days);
        }

        String status(LocalDateTime at) {
            if (at.isBefore(purchasedAt)) return "NOT_YET_PURCHASED";
            if (!at.isBefore(expiresAt())) return "EXPIRED";
            if (remaining != null && remaining == 0) return "EXHAUSTED";
            return activatedAt == null ? "UNUSED" : "ACTIVE";
        }
    }

    String BALANCES = """
        SELECT c.id,o.id order_id,o.member_id,o.shop_id,s.name shop_name,o.name,o.type,o.price,o.uses,c.remaining,
               o.days,o.purchased_at,c.activated_at,c.activate_by
        FROM cards c JOIN orders o ON c.order_id=o.id JOIN shops s ON s.id=o.shop_id
        """;

    @Select(BALANCES + " WHERE o.consumer_id=#{buyer} ORDER BY c.id DESC")
    List<Balance> wallet(long buyer);

    @Select(BALANCES + " WHERE o.id=#{orderId}")
    Balance issued(long orderId);

    @Select(BALANCES + " WHERE o.member_id=#{memberId} ORDER BY c.id DESC")
    List<Balance> memberCards(long memberId);

    @Select("""
        SELECT s.id,s.name FROM card_scope cs JOIN shops s ON s.id=cs.shop_id JOIN orgs g ON g.id=s.org_id
        WHERE cs.card_id=#{id} AND (NOT #{onlyPublic} OR (s.published AND g.active)) ORDER BY s.id
        """)
    List<ShopRef> cardShops(long id, boolean onlyPublic);

    // An operator can inspect a same-organization card without necessarily being able to redeem it.
    @Select(BALANCES + """
        JOIN members m ON m.id=o.member_id
        WHERE c.id=#{id} AND m.org_id=#{org} AND s.org_id=#{org} FOR UPDATE OF c
        """)
    Balance lockBalance(long id, long org);

    @Select("SELECT COUNT(*) FROM card_scope WHERE card_id=#{id} AND shop_id=#{shop}")
    boolean allows(long id, long shop);

    @Update("""
        UPDATE cards SET activated_at=COALESCE(activated_at,#{now}),remaining=remaining-1
        WHERE id=#{id} AND (remaining IS NULL OR remaining>0)
        """)
    void activateAndDebit(long id, LocalDateTime now);

    record Member(long id, String name) {}

    @Select("""
        SELECT m.id,a.name FROM members m JOIN accounts a ON a.id=m.consumer_id
        WHERE m.org_id=#{org} AND (
            LOCATE(#{q},a.name)>0 OR m.id=#{number} OR EXISTS (
                SELECT 1 FROM orders o JOIN cards c ON c.order_id=o.id
                WHERE o.member_id=m.id AND c.id=#{number}
            )
        ) ORDER BY m.id DESC LIMIT 50
        """)
    List<Member> members(long org, String q, Long number);

    record Sale(long id, long memberId, long cardId, long shopId, String name, int price, LocalDateTime purchasedAt) {}

    @Select("""
        SELECT o.id,o.member_id,c.id card_id,o.shop_id,o.name,o.price,o.purchased_at
        FROM orders o JOIN cards c ON c.order_id=o.id WHERE o.shop_id=#{shop} ORDER BY o.id DESC
        """)
    List<Sale> sales(long shop);

    record Visit(long id, long shopId, String shopName, long cardId, long memberId, String name,
                 LocalDateTime usedAt, boolean reversed, LocalDateTime reversedAt, String reason, boolean reviewed) {}

    String VISITS = """
        SELECT v.id,v.shop_id,s.name shop_name,v.card_id,o.member_id,o.name,v.used_at,
               r.visit_id IS NOT NULL reversed,r.reversed_at,r.reason,w.visit_id IS NOT NULL reviewed
        FROM visits v JOIN cards c ON c.id=v.card_id JOIN orders o ON o.id=c.order_id JOIN shops s ON s.id=v.shop_id
        LEFT JOIN reversals r ON r.visit_id=v.id LEFT JOIN reviews w ON w.visit_id=v.id
        """;

    @Select(VISITS + " WHERE v.id=#{id}")
    Visit visit(long id);

    @Select(VISITS + " WHERE o.consumer_id=#{buyer} ORDER BY v.id DESC")
    List<Visit> ownVisits(long buyer);

    @Select(VISITS + " WHERE o.member_id=#{member} ORDER BY v.id DESC")
    List<Visit> memberVisits(long member);

    @Select(VISITS + " WHERE v.shop_id=#{shop} ORDER BY v.id DESC")
    List<Visit> shopVisits(long shop);

    record Receipt(long id, long cardId, long shopId, long operatorId) {}

    @Select("""
        SELECT id,card_id,shop_id,operator_id FROM visits
        WHERE (card_id=#{card} OR operator_id=#{actor}) AND request_id=#{request}
        """)
    List<Receipt> receipts(long card, long actor, String request);

    @Insert("""
        INSERT INTO visits(card_id,shop_id,operator_id,request_id,used_at)
        VALUES(#{card},#{shop},#{actor},#{request},#{now})
        """)
    void use(long card, long shop, long actor, String request, LocalDateTime now);

    @Select("SELECT card_id FROM visits WHERE id=#{id} AND shop_id=#{shop}")
    Long originalCard(long id, long shop);

    @Insert("INSERT INTO reversals(visit_id,operator_id,reversed_at,reason) VALUES(#{id},#{actor},#{now},#{reason})")
    void reverse(long id, long actor, LocalDateTime now, String reason);

    // Under the card row lock re-derive both fields from effective visits, including the all-reversed case.
    @Update("""
        UPDATE cards c JOIN orders o ON o.id=c.order_id
        JOIN (
            SELECT MIN(v.used_at) first_use,COUNT(*) used_count
            FROM visits v LEFT JOIN reversals r ON r.visit_id=v.id
            WHERE v.card_id=#{cardId} AND r.visit_id IS NULL
        ) usage_summary
        SET c.activated_at=usage_summary.first_use,c.remaining=o.uses-usage_summary.used_count
        WHERE c.id=#{cardId}
        """)
    void recompute(long cardId);
}
