package hub;

import java.time.LocalDateTime;
import java.util.List;
import org.apache.ibatis.annotations.*;

@Mapper
interface CommerceStore {
    record Offer(long id, long shopId, String name, String type, int price, Integer uses, int days, boolean enabled, long revision) {}

    @Select("SELECT LAST_INSERT_ID()")
    long insertedId();

    // MyBatis fills one fresh holder from the JDBC insert result. Never reuse an earlier key.
    final class GeneratedId {
        private long id;
        public void setId(long value) { id=value; }
        long require() {
            if (id<=0) throw new IllegalStateException("missing generated id");
            return id;
        }
    }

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

    // 单条语句限定主体并写入真实门店。调用方必须核对行数。
    @Insert("<script>INSERT INTO product_scope(product_id,shop_id) "
          + "SELECT #{product},id FROM shops WHERE org_id=#{org} AND id IN "
          + CommerceCatalog.BATCH + " ORDER BY id</script>")
    int assignScope(long product, long org, List<Long> ids);

    record Purchase(long id, long productId, int price, Long campaignId) {}

    @Select("SELECT id FROM accounts WHERE id=#{id} AND enabled AND role='USER' FOR UPDATE")
    Long lockBuyer(long id);

    @Select("SELECT id,product_id,price,campaign_id FROM orders WHERE consumer_id=#{buyer} AND request_id=#{requestId}")
    Purchase purchase(long buyer, String requestId);

    @Insert("""
        INSERT INTO members(org_id,consumer_id,joined_at) VALUES((SELECT org_id FROM shops WHERE id=#{shopId}),#{buyer},#{now})
        ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """)
    void ensureMember(long shopId, long buyer, LocalDateTime now);

    @Insert("""
        INSERT INTO orders(member_id,consumer_id,request_id,product_id,shop_id,name,type,price,uses,days,purchased_at,
                           campaign_id,campaign_title,quota_no,quota_limit)
        VALUES(#{member},#{buyer},#{requestId},#{p.id},#{p.shopId},#{p.name},#{p.type},#{price},#{p.uses},
               #{p.days},#{now},#{campaignId},#{title},#{slot},#{quota})
        """)
    @Options(useGeneratedKeys=true,keyProperty="key.id")
    void issueOrder(GeneratedId key, long member, long buyer, String requestId, CommerceCatalog.Product p, int price, LocalDateTime now,
                    Long campaignId, String title, Integer slot, Integer quota);

    @Insert("INSERT INTO cards(order_id,remaining,activate_by) VALUES(#{orderId},#{uses},#{activateBy})")
    @Options(useGeneratedKeys=true,keyProperty="key.id")
    void issueCard(GeneratedId key, long orderId, Integer uses, LocalDateTime activateBy);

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

    @Select(BALANCES + " WHERE o.consumer_id=#{buyer} ORDER BY o.id DESC LIMIT #{size} OFFSET #{offset}")
    List<Balance> wallet(long buyer, int size, long offset);

    @Select(BALANCES + " WHERE o.consumer_id=#{buyer} AND o.type='COUNT' AND c.remaining>0 ORDER BY o.id DESC")
    List<Balance> passes(long buyer);

    @Select(BALANCES + """
        WHERE o.consumer_id=#{buyer} AND (c.remaining>0 OR c.remaining IS NULL)
          AND COALESCE(DATE_ADD(c.activated_at,INTERVAL o.days DAY),c.activate_by)>#{now}
        ORDER BY o.id LIMIT 257
        """)
    List<Balance> benefits(long buyer, LocalDateTime now);

    @Select(BALANCES + " WHERE o.id=#{orderId}")
    Balance issued(long orderId);

    @Select("<script>" + BALANCES + """
        WHERE o.member_id=#{member}
        <if test="cardId != null">AND c.id=#{cardId}</if>
        <if test="before != null">AND o.id &lt; #{before}</if>
        ORDER BY o.id DESC LIMIT #{size}
        </script>
        """)
    List<Balance> memberCards(long member, Long cardId, Long before, int size);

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
    int activateAndDebit(long id, LocalDateTime now);

    record Member(long id, String name, LocalDateTime joinedAt) {}
    record MemberName(long id, String name) {}

    @Select("""
        SELECT m.id,a.name,m.joined_at FROM members m JOIN accounts a ON a.id=m.consumer_id
        WHERE m.org_id=#{org} AND m.id=#{member}
        """)
    Member member(long org, long member);

    @Select("""
        SELECT m.id FROM cards c JOIN orders o ON o.id=c.order_id JOIN members m ON m.id=o.member_id
        WHERE c.id=#{id} AND m.org_id=#{org}
        """)
    Long cardOwner(long org, long id);

    @Select("""
        <script>
        SELECT m.id,a.name FROM members m JOIN accounts a ON a.id=m.consumer_id
        WHERE m.org_id=#{org}
        <choose>
          <when test="memberNumber != null or cardOwner != null">
            AND (m.id=#{memberNumber} OR m.id=#{cardOwner})
          </when>
          <when test="q.length() > 0">AND LOCATE(#{q},a.name)>0</when>
        </choose>
        ORDER BY m.id DESC LIMIT #{size} OFFSET #{offset}
        </script>
        """)
    List<MemberName> members(long org, String q, Long memberNumber, Long cardOwner, int size, long offset);

    record Visit(long id, long shopId, String shopName, long cardId, long memberId, String name,
                 LocalDateTime usedAt, boolean reversed, LocalDateTime reversedAt, String reason, boolean reviewed) {}

    String VISIT_COLUMNS = """
        v.id,v.shop_id,s.name shop_name,v.card_id,o.member_id,o.name,v.used_at,
               r.visit_id IS NOT NULL reversed,r.reversed_at,r.reason,w.visit_id IS NOT NULL reviewed
        """;
    String VISIT_JOINS = """
        JOIN cards c ON c.id=v.card_id JOIN orders o ON o.id=c.order_id JOIN shops s ON s.id=v.shop_id
        LEFT JOIN reversals r ON r.visit_id=v.id LEFT JOIN reviews w ON w.visit_id=v.id
        """;

    String VISITS = "SELECT " + VISIT_COLUMNS + " FROM visits v " + VISIT_JOINS;

    @Select("SELECT remaining FROM cards WHERE id=#{card}")
    Integer remaining(long card);

    @Select(VISITS + " WHERE v.id=#{id}")
    Visit visit(long id);

    @Select(VISITS + " WHERE o.consumer_id=#{buyer} ORDER BY v.id DESC LIMIT #{size} OFFSET #{offset}")
    List<Visit> ownVisits(long buyer, int size, long offset);

    @Select("""
        SELECT COUNT(*) FROM visits v JOIN cards c ON c.id=v.card_id JOIN orders o ON c.order_id=o.id
        WHERE o.consumer_id=#{buyer}
        """)
    long visitCount(long buyer);

    // Page ids before fetching display rows. A hot member can own almost all visits
    // immediately after an import. Do not let a global reversals scan drive this page.
    @Select("<script>SELECT STRAIGHT_JOIN " + VISIT_COLUMNS + """
        FROM (
            SELECT x.id FROM visits x FORCE INDEX (ix_member_visit)
            <if test="reversedOnly">STRAIGHT_JOIN reversals rx ON rx.visit_id=x.id</if>
            WHERE x.member_id=#{member}
            <if test="before != null">AND x.id &lt; #{before}</if>
            ORDER BY x.id DESC LIMIT #{size}
        ) page_ids JOIN visits v ON v.id=page_ids.id
        """ + VISIT_JOINS + """
        WHERE o.member_id=v.member_id ORDER BY v.id DESC
        </script>
        """)
    List<Visit> memberVisits(long member, boolean reversedOnly, Long before, int size);

    @Select(VISITS + " WHERE v.shop_id=#{shop} ORDER BY v.id DESC LIMIT #{size} OFFSET #{offset}")
    List<Visit> shopVisits(long shop, int size, long offset);

    record Attempt(long cardId, long shopId, long memberId, long orderId, Integer remaining,
                   Long visitId, String rejection, boolean cancelled) {}

    @Select("""
        SELECT a.card_id,a.shop_id,o.member_id,c.order_id,c.remaining,a.visit_id,a.rejection,a.cancelled
        FROM redemption_attempts a JOIN cards c ON c.id=a.card_id JOIN orders o ON o.id=c.order_id
        WHERE a.operator_id=#{actor} AND a.request_id=#{request}
        """)
    Attempt attempt(long actor, String request);

    @Insert("""
        INSERT INTO redemption_attempts(operator_id,request_id,card_id,shop_id,visit_id,rejection,cancelled,decided_at)
        VALUES(#{actor},#{request},#{a.cardId},#{a.shopId},#{a.visitId},#{a.rejection},#{a.cancelled},#{now})
        """)
    void decide(long actor, String request, Attempt a, LocalDateTime now);

    @Update("""
        UPDATE redemption_attempts SET visit_id=#{a.visitId},rejection=#{a.rejection},
            cancelled=#{a.cancelled},decided_at=#{now}
        WHERE operator_id=#{actor} AND request_id=#{request} AND card_id=#{a.cardId}
          AND shop_id=#{a.shopId} AND rejection IS NOT NULL
        """)
    int retry(long actor, String request, Attempt a, LocalDateTime now);

    @Insert("""
        INSERT INTO visits(card_id,shop_id,operator_id,request_id,used_at,member_id)
        VALUES(#{card},#{shop},#{actor},#{request},#{now},#{member})
        """)
    void use(long card, long shop, long actor, String request, LocalDateTime now, long member);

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
