package hub;

import java.time.LocalDateTime;
import java.util.List;
import org.apache.ibatis.annotations.*;

/** Public and staff read models, and the locking operations used by checkout. */
@Mapper
interface CommerceCatalog {
    record Product(long id, long shopId, String shopName, String name, String type, int price, Integer uses,
                   int days, boolean enabled, long revision, boolean hidden, Integer stock, int sold, boolean shopVisible) {}
    record Scope(long ownerId, long shopId, String name) {}
    record Promotion(long id, long productId, String title, int price, LocalDateTime start, LocalDateTime end,
                     int stock, int sold, int limitPerUser, long revision, boolean enabled, boolean hidden) {
        String status(LocalDateTime now, boolean offerAvailable) {
            if (!enabled || hidden || !offerAvailable) return "DISABLED";
            if (now.isBefore(start)) return "UPCOMING";
            if (!now.isBefore(end)) return "ENDED";
            return sold >= stock ? "SOLD_OUT" : "LIVE";
        }
    }

    String PRODUCTS = """
        SELECT p.id,p.shop_id,s.name shop_name,p.name,p.type,p.price,p.uses,p.days,p.enabled,p.revision,
               p.hidden,p.stock,p.sold,(s.published AND g.active) shop_visible
        FROM products p JOIN shops s ON s.id=p.shop_id JOIN orgs g ON g.id=s.org_id
        """;
    String VISIBLE = " p.enabled AND NOT p.hidden AND s.published AND g.active ";
    String PROMO_VISIBLE = VISIBLE + " AND c.enabled AND NOT c.hidden AND c.price <= p.price ";
    String BATCH = "<foreach collection='ids' item='id' open='(' separator=',' close=')'>#{id}</foreach>";
    String PRODUCT_FILTER = """
        WHERE (#{shop} IS NULL OR p.shop_id=#{shop}) AND (#{type} IS NULL OR p.type=#{type})
          AND (NOT #{open} OR
        """ + VISIBLE + ") ";

    @Select("<script>" + PRODUCTS + " WHERE " + VISIBLE + " AND p.shop_id IN " + BATCH + " ORDER BY p.id</script>")
    List<Product> forShops(List<Long> ids);

    @Select("<script>" + PRODUCTS + " WHERE p.id IN " + BATCH + "</script>")
    List<Product> forProducts(List<Long> ids);

    @Select(PRODUCTS + " WHERE p.id=#{id} AND (NOT #{open} OR " + VISIBLE + ")")
    Product item(long id, boolean open);

    @Select(PRODUCTS + PRODUCT_FILTER + "ORDER BY p.id LIMIT #{size} OFFSET #{offset}")
    List<Product> catalog(Long shop, String type, boolean open, int size, long offset);

    @Select("""
        SELECT COUNT(*) FROM products p JOIN shops s ON s.id=p.shop_id JOIN orgs g ON g.id=s.org_id
        """ + PRODUCT_FILTER)
    long productCount(Long shop, String type, boolean open);

    @Select("<script>SELECT ps.product_id owner_id,s.id shop_id,s.name FROM product_scope ps JOIN shops s ON s.id=ps.shop_id"
          + " WHERE ps.product_id IN " + BATCH + " AND (NOT #{open} OR s.published) ORDER BY ps.product_id,s.id</script>")
    List<Scope> productScope(List<Long> ids, boolean open);

    @Select("<script>SELECT cs.card_id owner_id,s.id shop_id,s.name FROM card_scope cs JOIN shops s ON s.id=cs.shop_id"
          + " JOIN orgs g ON g.id=s.org_id WHERE cs.card_id IN " + BATCH
          + " AND (NOT #{open} OR (s.published AND g.active)) ORDER BY cs.card_id,s.id</script>")
    List<Scope> cardScope(List<Long> ids, boolean open);

    @Select(PRODUCTS + " WHERE p.id=#{id} AND p.shop_id=#{shop} FOR UPDATE OF p")
    Product lockProduct(long id, long shop);

    @Update("UPDATE products SET stock=#{stock},revision=revision+1 WHERE id=#{id}")
    void inventory(long id, Integer stock);

    @Update("UPDATE products SET hidden=#{hidden},revision=revision+1 WHERE id=#{id}")
    int moderateProduct(long id, boolean hidden);

    @Update("UPDATE campaigns SET hidden=#{hidden},revision=revision+1 WHERE id=#{id}")
    int moderateCampaign(long id, boolean hidden);

    String PROMO_FIELDS = """
        SELECT c.id,c.product_id,c.title,c.price,c.starts,c.ends,c.stock,c.sold,c.per_user,
               c.revision,c.enabled,c.hidden
        """;
    String PROMO_FROM = """
        FROM campaigns c JOIN products p ON p.id=c.product_id JOIN shops s ON s.id=p.shop_id
        JOIN orgs g ON g.id=s.org_id
        """;
    String PROMO_FILTER = " WHERE (#{shop} IS NULL OR p.shop_id=#{shop}) AND (NOT #{open} OR " + PROMO_VISIBLE + ") ";

    @Select(PROMO_FIELDS + PROMO_FROM + PROMO_FILTER + " ORDER BY c.id LIMIT #{size} OFFSET #{offset}")
    List<Promotion> promotions(Long shop, boolean open, int size, long offset);

    @Select("SELECT COUNT(*) " + PROMO_FROM + PROMO_FILTER)
    long promotionCount(Long shop, boolean open);

    @Select(PROMO_FIELDS + PROMO_FROM + " WHERE c.id=#{id} AND (NOT #{open} OR " + PROMO_VISIBLE + ")")
    Promotion promotion(long id, boolean open);

    @Insert("""
        INSERT INTO campaigns(product_id,title,price,starts,ends,stock,per_user,enabled)
        VALUES(#{productId},#{title},#{price},#{start},#{end},#{stock},#{limitPerUser},#{enabled})
        """)
    void create(Promotion offer);

    @Update("""
        UPDATE campaigns SET title=#{title},price=#{price},starts=#{start},ends=#{end},stock=#{stock},
              per_user=#{limitPerUser},enabled=#{enabled},revision=revision+1 WHERE id=#{id}
        """)
    void edit(Promotion offer);

    // The checkout lock order is account → product → campaign. Only regular sales mutate product inventory.
    @Select(PRODUCTS + " WHERE p.id=#{id} AND " + VISIBLE + " FOR UPDATE OF p FOR SHARE OF s,g")
    Product ordinary(long id);

    @Select(PRODUCTS + " WHERE p.id=#{id} AND " + VISIBLE + " FOR SHARE")
    Product promoted(long id);

    @Select(PROMO_FIELDS + " FROM campaigns c WHERE c.id=#{id} AND c.product_id=#{productId} FOR UPDATE")
    Promotion lockPromotion(long id, long productId);

    @Select("SELECT COUNT(*) FROM orders WHERE campaign_id=#{id} AND consumer_id=#{buyer}")
    int bought(long id, long buyer);

    @Update("UPDATE products SET sold=sold+1 WHERE id=#{id} AND (stock IS NULL OR sold<stock)")
    int sell(long id);

    @Update("""
        UPDATE campaigns SET sold=sold+1 WHERE id=#{id} AND enabled AND NOT hidden
          AND starts<=#{now} AND ends>#{now} AND sold<stock
        """)
    int claim(long id, LocalDateTime now);

    enum Strategy { DIRECT, GUARDED, PAIRED }

    // Keep the lab selector in the original single lookup. HTTP cannot select the strategy.
    @Select("""
        <script>
        SELECT CASE WHEN c.strategy='DIRECT' THEN 'DIRECT'
        <if test="lab">
          WHEN EXISTS (SELECT 1 FROM lab_switches WHERE point=CONCAT('PAIR_',c.id)) THEN 'PAIRED'
        </if>
        ELSE 'GUARDED' END FROM campaigns c WHERE c.id=#{id}
        </script>
        """)
    Strategy strategy(long id, boolean lab);

    // This reads a consistent committed snapshot. A request with a receipt *always* enters replay handling.
    @Select("SELECT COUNT(*) " + PROMO_FROM + " WHERE " + PROMO_VISIBLE + """
          AND c.id=#{id} AND c.product_id=#{product} AND c.price=#{price}
          AND c.revision=#{revision} AND p.revision=#{productRevision} AND c.sold=c.stock
          AND c.starts<=#{now} AND c.ends>#{now}
          AND NOT EXISTS (SELECT 1 FROM orders WHERE consumer_id=#{buyer} AND request_id=#{request})
          AND NOT EXISTS (SELECT 1 FROM orders WHERE campaign_id=#{id} AND consumer_id=#{buyer})
        """)
    boolean closed(long id, long product, int price, long revision, long productRevision, long buyer,
                   String request, LocalDateTime now);
}
