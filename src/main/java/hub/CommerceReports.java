package hub;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.*;
import org.apache.ibatis.annotations.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;
import hub.Commerce.*;

@Mapper
interface CommerceReports {
    record TicketOrder(long id, long memberId, long cardId, long shopId, String name, int price,
                       LocalDateTime purchasedAt, String shopName, String type, long productId,
                       Long campaignId, String campaignTitle, String status) {}

    String FILTER = """
        WHERE (#{buyer} IS NULL OR o.consumer_id=#{buyer}) AND (#{shop} IS NULL OR o.shop_id=#{shop})
          AND (#{orderId} IS NULL OR o.id=#{orderId})
        """;
    String ORDERS = """
        SELECT o.id,o.member_id,c.id card_id,o.shop_id,o.name,o.price,o.purchased_at,s.name shop_name,o.type,
               o.product_id,o.campaign_id,o.campaign_title,'PAID' status
        FROM orders o JOIN cards c ON c.order_id=o.id JOIN shops s ON s.id=o.shop_id
        """;

    @Select(ORDERS + FILTER + " ORDER BY o.id DESC LIMIT #{size} OFFSET #{offset}")
    List<TicketOrder> orders(Long buyer, Long shop, Long orderId, int size, long offset);

    @Select("SELECT COUNT(*) FROM orders o " + FILTER)
    long orderCount(Long buyer, Long shop, Long orderId);

    @Select(ORDERS + " WHERE o.consumer_id=#{buyer} AND (o.id=#{orderId} OR o.request_id=#{request})")
    TicketOrder order(long buyer, Long orderId, String request);

    record Sales(long amount, long orders) {}
    record Footfall(long uses, long reversals) {}

    @Select("SELECT COALESCE(SUM(price),0), COUNT(*) FROM orders WHERE (#{shop} IS NULL OR shop_id=#{shop})")
    Sales sales(Long shop);

    @Select("""
        SELECT COUNT(*),COUNT(r.visit_id) FROM visits v LEFT JOIN reversals r ON r.visit_id=v.id
        WHERE (#{shop} IS NULL OR v.shop_id=#{shop})
        """)
    Footfall visits(Long shop);

    record SalesDay(LocalDate date, long sales, long orders) {}
    record VisitsDay(LocalDate date, long visits) {}

    @Select("""
        SELECT DATE(purchased_at),SUM(price),COUNT(*) FROM orders
        WHERE purchased_at>=#{from} AND purchased_at<#{until} AND (#{shop} IS NULL OR shop_id=#{shop})
        GROUP BY DATE(purchased_at)
        """)
    List<SalesDay> salesTrend(Long shop, LocalDate from, LocalDate until);

    @Select("""
        SELECT DATE(v.used_at),COUNT(*) FROM visits v LEFT JOIN reversals r ON r.visit_id=v.id
        WHERE v.used_at>=#{from} AND v.used_at<#{until} AND r.visit_id IS NULL
          AND (#{shop} IS NULL OR v.shop_id=#{shop}) GROUP BY DATE(v.used_at)
        """)
    List<VisitsDay> visitsTrend(Long shop, LocalDate from, LocalDate until);

    record ExceptionRow(long id, String shopName, String kind, String detail, LocalDateTime at) {}

    @Select("""
        (SELECT v.id,s.name shop_name,'到店撤销' kind,r.reason detail,r.reversed_at AS event_time
         FROM reversals r JOIN visits v ON v.id=r.visit_id JOIN shops s ON s.id=v.shop_id
         WHERE (#{shop} IS NULL OR v.shop_id=#{shop}) ORDER BY r.reversed_at DESC,v.id DESC LIMIT 10)
        UNION ALL
        (SELECT c.id,s.name,'活动余量',CONCAT(c.title,' · 剩余 ',c.stock-c.sold,' 张'),#{observed}
         FROM campaigns c JOIN products p ON c.product_id=p.id JOIN shops s ON s.id=p.shop_id
         WHERE c.enabled AND NOT c.hidden AND c.ends>#{observed} AND c.stock-c.sold<=3
           AND (#{shop} IS NULL OR p.shop_id=#{shop}) ORDER BY c.id DESC LIMIT 5)
        UNION ALL
        (SELECT p.id,s.name,'商品余量',CONCAT(p.name,' · 剩余 ',p.stock-p.sold,' 张'),#{observed}
         FROM products p JOIN shops s ON s.id=p.shop_id WHERE p.enabled AND NOT p.hidden AND p.stock-p.sold<=3
           AND (#{shop} IS NULL OR p.shop_id=#{shop}) ORDER BY p.id DESC LIMIT 5)
        ORDER BY event_time DESC,id DESC
        """)
    List<ExceptionRow> exceptions(Long shop, LocalDateTime observed);
}

@Service
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
class CommerceAnalytics {
    private final Auth auth;
    private final Timebox clock;
    private final CommerceReports reports;
    private final CommerceStore store;
    private final Commerce commerce;

    CommerceAnalytics(Auth auth, Timebox clock, CommerceReports reports, CommerceStore store, Commerce commerce) {
        this.auth = auth;
        this.clock = clock;
        this.reports = reports;
        this.store = store;
        this.commerce = commerce;
    }

    record Day(LocalDate date, long sales, long orders, long visits) {}
    record Report(long sales, long orderCount, long visitCount, long reversalCount, long validCount,
                  Collection<Day> trend, List<CommerceReports.ExceptionRow> exceptions) {}
    record Ledger(long sales, long orderCount, long visitCount, long reversalCount, long validCount,
                  List<CommerceReports.TicketOrder> orders, List<CommerceStore.Visit> visits) {}
    record Detail(CommerceReports.TicketOrder order, Card card) {}

    public Report report(Long shop) {
        if (shop == null) auth.require("PLATFORM"); else auth.shop(shop);
        var s = reports.sales(shop);
        var v = reports.visits(shop);
        var now = clock.now();
        LocalDate end = now.toLocalDate().plusDays(1), start = end.minusDays(7);
        var days = new TreeMap<LocalDate,Day>();
        start.datesUntil(end).forEach(d -> days.put(d, new Day(d, 0, 0, 0)));
        for (var d : reports.salesTrend(shop, start, end))
            days.put(d.date(), new Day(d.date(), d.sales(), d.orders(), 0));
        for (var d : reports.visitsTrend(shop, start, end)) {
            var old = days.get(d.date());
            days.put(d.date(), new Day(d.date(), old.sales(), old.orders(), d.visits()));
        }
        return new Report(s.amount(), s.orders(), v.uses(), v.reversals(), v.uses()-v.reversals(),
                days.values(), reports.exceptions(shop, now));
    }

    public Ledger ledger(long shop, Window sales, Window visits) {
        auth.shop(shop);
        var s = reports.sales(shop);
        var v = reports.visits(shop);
        return new Ledger(s.amount(), s.orders(), v.uses(), v.reversals(), v.uses()-v.reversals(),
                reports.orders(null, shop, null, sales.size(), sales.offset()),
                store.shopVisits(shop, visits.size(), visits.offset()));
    }

    public Page<CommerceReports.TicketOrder> orders(boolean platform, Long shop, Long id, Window w) {
        Long buyer = null;
        if (platform) auth.require("PLATFORM"); else buyer = auth.require("USER").id();
        return w.result(reports.orders(buyer, shop, id, w.size(), w.offset()), reports.orderCount(buyer, shop, id));
    }

    public Detail own(Long orderId, String request) {
        long buyer = auth.require("USER").id();
        var order = reports.order(buyer, orderId, request);
        if (order == null) throw new Fault(404,"未查到本人的成功订单，请稍后再次查询");
        return new Detail(order, commerce.issued(order.id()));
    }
}
