package hub;

import java.time.LocalDateTime;
import java.util.*;
import org.apache.ibatis.annotations.*;
import org.springframework.transaction.annotation.*;
import org.springframework.stereotype.Service;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.json.JsonMapper;

@Mapper
interface CommerceFeedback {
    record Feedback(long id, long visitId, long shopId, String shopName, String discipline, String level,
                    String tags, String text, boolean hidden, boolean valid, LocalDateTime createdAt) {}

    @Select("""
        SELECT v.card_id FROM visits v JOIN cards c ON c.id=v.card_id JOIN orders o ON c.order_id=o.id
        WHERE v.id=#{visit} AND o.consumer_id=#{buyer}
        """)
    Long myVisit(long buyer, long visit);

    @Select("SELECT id FROM cards WHERE id=#{id} FOR UPDATE")
    long lockForReview(long id);

    @Insert("""
        INSERT INTO reviews(visit_id,discipline,level,tags,body,created_at)
        VALUES(#{visit},#{discipline},#{level},#{tags},#{body},#{now})
        """)
    void write(long visit, String discipline, String level, String tags, String body, LocalDateTime now);

    // Revoking a visit invalidates feedback regardless of moderation state. No cached totals to repair.
    String FEEDBACK = """
        SELECT w.id,v.id visit_id,v.shop_id,s.name shop_name,w.discipline,w.level,w.tags,w.body,
               w.hidden,r.visit_id IS NULL valid,w.created_at
        FROM reviews w JOIN visits v ON w.visit_id=v.id JOIN shops s ON s.id=v.shop_id
        LEFT JOIN reversals r ON r.visit_id=v.id
        """;

    @Select(FEEDBACK + " WHERE w.id=#{id}")
    Feedback get(long id);

    @Select(FEEDBACK + """
        WHERE v.shop_id=#{shop} AND NOT w.hidden AND r.visit_id IS NULL
        ORDER BY w.id DESC LIMIT #{size} OFFSET #{offset}
        """)
    List<Feedback> visible(long shop, int size, long offset);

    record TagCount(String discipline, String level, String tag, int occurrences, int samples) {}

    // Count reviews before expanding their tags, so a multi-tag review contributes only one sample.
    @Select("""
        WITH visible AS (
            SELECT w.discipline, w.level, w.tags, COUNT(*) OVER (PARTITION BY w.discipline,w.level) samples
            FROM reviews w JOIN visits v ON v.id=w.visit_id LEFT JOIN reversals r ON r.visit_id=v.id
            WHERE v.shop_id=#{shop} AND NOT w.hidden AND r.visit_id IS NULL
        )
        SELECT discipline,level,t.tag,COUNT(*),MAX(samples) FROM visible
        CROSS JOIN JSON_TABLE(tags, '$[*]' COLUMNS(tag VARCHAR(16) COLLATE utf8mb4_bin PATH '$')) AS t
        GROUP BY discipline,level,t.tag ORDER BY discipline,level,t.tag
        """)
    List<TagCount> counts(long shop);

    @Select(FEEDBACK + " ORDER BY w.id DESC LIMIT #{size} OFFSET #{offset}")
    List<Feedback> all(int size, long offset);

    @Update("UPDATE reviews SET hidden=#{hidden} WHERE id=#{id}")
    void moderate(long id, boolean hidden);
}

@Service
class CommerceReviews {
    private final Auth auth;
    private final Timebox clock;
    private final CommerceStore store;
    private final CommerceFeedback feedback;
    private final JsonMapper json;

    CommerceReviews(Auth auth, Timebox clock, CommerceStore store, CommerceFeedback feedback, JsonMapper json) {
        this.auth = auth;
        this.clock = clock;
        this.store = store;
        this.feedback = feedback;
        this.json = json;
    }

    record Review(long id, Long visitId, long shopId, String shopName, String discipline, String level,
                  List<String> tags, String text, boolean hidden, boolean valid, LocalDateTime createdAt) {}

    private Review view(CommerceFeedback.Feedback row, boolean publicView) {
        if (row == null) throw new Fault(404, "未找到该评价");
        return new Review(row.id(), publicView ? null : row.visitId(), row.shopId(), row.shopName(),
                row.discipline(), row.level(), Arrays.asList(json.readValue(row.tags(), String[].class)),
                row.text(), row.hidden(), row.valid(), row.createdAt());
    }

    record Submission(long visitId, String discipline, String level, List<String> tags, String text) {}

    @Transactional
    public Review submit(Submission in) {
        long user = auth.require("USER").id();
        if (!"BOULDER".equals(in.discipline()) && !"ROPE".equals(in.discipline()))
            throw new Fault(400, "请选择抱石或难度攀岩");
        String level = Fault.required(in.level(), 16).toUpperCase(Locale.ROOT);
        if (level.length() > 16 || in.tags() == null || in.tags().isEmpty() || in.tags().size() > 5)
            throw new Fault(400, "请填写水平并选择 1~5 个标签");
        var tags = in.tags().stream().map(t -> Fault.required(t, 16)).distinct().toList();
        String text = in.text() == null ? "" : in.text().strip();
        if (text.length() > 300) throw new Fault(400, "评价请控制在 300 字以内");

        Long card = feedback.myVisit(user, in.visitId());
        if (card == null) throw new Fault(404, "未找到本人的到店记录");
        feedback.lockForReview(card); // Same lock as reversal, then a fresh eligibility check.
        var visit = store.visit(in.visitId());
        if (visit.reversed()) throw new Fault(409, "本次到店已撤销，无法评价");
        if (visit.reviewed()) throw new Fault(409, "本次到店已评价");
        feedback.write(in.visitId(), in.discipline(), level, json.writeValueAsString(tags), text, clock.now());
        long id = store.insertedId();
        auth.audit("REVIEW", "visit=" + in.visitId() + " review=" + id);
        return view(feedback.get(id), false);
    }

    record Bucket(String discipline, String level) {}

    record Group(String discipline, String level, int samples, Map<String,Integer> tags) {}
    record Summary(List<Group> groups, List<Review> reviews) {}

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Summary publicReviews(long shop, Commerce.Window page) {
        auth.publicShop(shop);
        var reviews = feedback.visible(shop, page.size(), page.offset()).stream().map(r -> view(r, true)).toList();
        var groups = new LinkedHashMap<Bucket,Group>();
        for (var row : feedback.counts(shop)) {
            Group group = groups.computeIfAbsent(new Bucket(row.discipline(), row.level()), key ->
                    new Group(key.discipline(), key.level(), row.samples(), new LinkedHashMap<>()));
            group.tags().put(row.tag(), row.occurrences());
        }
        return new Summary(List.copyOf(groups.values()), reviews);
    }

    public List<Review> platform(Commerce.Window page) {
        auth.require("PLATFORM");
        return feedback.all(page.size(), page.offset()).stream().map(r -> view(r, false)).toList();
    }

    record Moderation(Boolean hidden) {}

    @Transactional
    public Review moderate(long id, Moderation change) {
        auth.require("PLATFORM");
        if (change.hidden() == null) throw new Fault(400, "需要指定隐藏状态");
        feedback.moderate(id, change.hidden());
        var result = view(feedback.get(id), false);
        auth.audit("MODERATE", "review=" + id + " hidden=" + change.hidden());
        return result;
    }
}

@RestController
@RequestMapping("/api")
class CommerceReviewApi {
    private final CommerceReviews service;
    CommerceReviewApi(CommerceReviews service) { this.service = service; }

    @PostMapping("/reviews")
    CommerceReviews.Review submit(@RequestBody CommerceReviews.Submission body) { return service.submit(body); }

    @GetMapping("/shops/{shop}/reviews")
    CommerceReviews.Summary reviews(@PathVariable long shop, @RequestParam(defaultValue="1") int page,
                                    @RequestParam(defaultValue="50") int size) {
        return service.publicReviews(shop, new Commerce.Window(page, size));
    }

    @GetMapping("/platform/reviews")
    List<CommerceReviews.Review> platform(@RequestParam(defaultValue="1") int page,
                                          @RequestParam(defaultValue="50") int size) {
        return service.platform(new Commerce.Window(page, size));
    }

    @PostMapping("/platform/reviews/{id}")
    CommerceReviews.Review moderate(@PathVariable long id, @RequestBody CommerceReviews.Moderation body) {
        return service.moderate(id, body);
    }
}
