package hub;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;
import static hub.Fault.*;

/**
 * Session digests and random thread IDs are distinct. A guest knows only a thread ID;
 * a member must additionally own the exact login session on every read and update.
 * No database transaction spans Python or a model call.
 */
@Service
class GuideAccess {
    record Turn(String conversationId, String key, long revision, JsonNode memory, String grant) {}
    private record Summary(long revision, String summary) {}

    private final Auth auth;
    private final JdbcClient db;
    private final JsonMapper json;
    private final Commerce commerce;

    GuideAccess(Auth auth, JdbcClient db, JsonMapper json, Commerce commerce) {
        this.auth = auth;
        this.db = db;
        this.json = json;
        this.commerce = commerce;
    }

    private String owner(String authorization, boolean required) {
        if (!required && authorization == null) return null;
        auth.require("USER");
        return Auth.digest(auth.bearer());
    }

    @Transactional
    public Turn begin(String conversationId, String authorization, boolean consent, boolean renew) {
        var owner = owner(authorization, consent);
        var id = conversationId == null ? Auth.secret(32) : required(conversationId, 64);
        String key = Auth.digest(id);
        ObjectNode memory;
        long revision;
        if (conversationId == null) {
            // A fresh random primary key has no predecessor, grants or summary to invalidate.
            db.sql("DELETE FROM guide_threads WHERE expires_at <= UTC_TIMESTAMP(6) LIMIT 32").update();
            db.sql("""
                INSERT INTO guide_threads(digest,owner_digest,summary,revision,expires_at)
                VALUES (?, ?, JSON_OBJECT(), 1, UTC_TIMESTAMP(6) + INTERVAL 20 MINUTE)
                """).params(key, owner).update();
            memory = json.createObjectNode();
            revision = 1;
        } else {
            Summary previous = db.sql("""
                SELECT revision, summary FROM guide_threads
                WHERE digest=? AND owner_digest <=> ? AND expires_at>UTC_TIMESTAMP(6) FOR UPDATE
                """).params(key, owner).query(Summary.class).optional().orElseThrow(GuideAccess::expired);
            // 筛选条件归 plan 管理。拒绝读卡是会话级偏好，不能随 plan 清空或由旧的 consent=true 恢复。
            memory = (ObjectNode) json.readTree(previous.summary());
            if (!consent && memory.path("opted_in").asBoolean(false)) {
                memory.put("revoked", true);
                memory.put("opted_in", false);
                if (memory.path("plan") instanceof ObjectNode plan) plan.put("card", false);
            }
            // Superseding a turn, including withdrawal of consent, invalidates any in-flight access.
            db.sql("DELETE FROM guide_grants WHERE thread_digest=?").param(key).update();
            db.sql("""
                UPDATE guide_threads SET summary=?, revision=revision+1, expires_at=UTC_TIMESTAMP(6)+INTERVAL 20 MINUTE
                WHERE digest=?
                """).params(json.writeValueAsString(memory),key).update();
            revision = previous.revision() + 1;
        }
        String grant = null;
        if (consent && (renew || !memory.path("revoked").asBoolean(false))) {
            // 同意只对当轮签发凭据。续授权需本轮成功提交后才改变持久状态。
            memory.put("revoked", false);
            grant = Auth.secret(32);
            db.sql("""
                INSERT INTO guide_grants(digest,thread_digest,expires_at)
                VALUES (?,?,UTC_TIMESTAMP(6)+INTERVAL 35 SECOND)
                """).params(Auth.digest(grant), key).update();
        }
        return new Turn(id, key, revision, memory, grant);
    }

    @Transactional
    public void complete(Turn turn, JsonNode memory) {
        check(memory instanceof ObjectNode, "摘要无效");
        ObjectNode result = (ObjectNode) memory;
        if (turn.memory().path("revoked").asBoolean(false)) result.put("revoked", true);
        result.put("opted_in", turn.grant()!=null && !result.path("revoked").asBoolean(false));
        String summary = json.writeValueAsString(result);
        check(summary.length() <= 4096, "摘要无效");
        // A stale result must never overwrite a new turn or be returned after logout.
        int n = db.sql("""
            UPDATE guide_threads h LEFT JOIN sessions s ON s.digest=h.owner_digest
            SET h.summary=?,h.revision=h.revision+1
            WHERE h.digest=? AND h.revision=? AND h.expires_at>UTC_TIMESTAMP(6)
              AND (h.owner_digest IS NULL OR s.expires_at>UTC_TIMESTAMP())
            """).params(summary,turn.key(),turn.revision()).update();
        if (n != 1) throw expired();
    }

    // begin() already persisted an explicit withdrawal. On a degraded answer use that state,
    // not the in-memory version prepared for a possible one-turn renewal.
    @Transactional(readOnly=true)
    public boolean revokedAfterFailure(Turn turn) {
        String summary=db.sql("""
            SELECT h.summary FROM guide_threads h LEFT JOIN sessions s ON s.digest=h.owner_digest
            WHERE h.digest=? AND h.revision=? AND h.expires_at>UTC_TIMESTAMP(6)
              AND (h.owner_digest IS NULL OR s.expires_at>UTC_TIMESTAMP())
            """).params(turn.key(),turn.revision()).query(String.class).optional().orElseThrow(GuideAccess::expired);
        return json.readTree(summary).path("revoked").asBoolean(false);
    }

    public void release(Turn turn) {
        if (turn.grant() != null)
            db.sql("DELETE FROM guide_grants WHERE digest=?").param(Auth.digest(turn.grant())).update();
    }

    @Transactional
    public void forget(String id, String authorization) {
        if (db.sql("DELETE FROM guide_threads WHERE digest=? AND owner_digest <=> ?")
            .params(Auth.digest(required(id,64)),owner(authorization,false)).update()!=1) throw expired();
    }

    @Transactional(readOnly=true, isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public List<Commerce.Pass> cards(LocalDateTime at, GuideReadDeadline deadline) {
        long user = db.sql("""
            SELECT a.id FROM guide_grants g
              JOIN guide_threads h ON h.digest=g.thread_digest
              JOIN sessions s ON s.digest=h.owner_digest
              JOIN accounts a ON a.id=s.account_id
            WHERE g.digest=? AND g.expires_at>UTC_TIMESTAMP(6) AND h.expires_at>UTC_TIMESTAMP(6)
              AND s.expires_at>UTC_TIMESTAMP() AND a.enabled AND a.role='USER' AND NOT a.must_change
            """).param(Auth.digest(auth.bearer())).query(Long.class).optional().orElseThrow(Auth::denied);
        deadline.check();
        return commerce.eligible(user,at);
    }

    private static Fault expired() {
        return new Fault(409, "对话已过期、被更新或身份已变化，请新建对话");
    }
}
