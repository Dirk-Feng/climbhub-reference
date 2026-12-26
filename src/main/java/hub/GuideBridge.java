package hub;

import java.net.URI;
import java.net.http.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.json.JsonMapper;
import static hub.Fault.*;

@RestController
@RequestMapping("/api")
class GuideBridge {
    private final Auth auth;
    private final Commerce commerce;
    private final JdbcClient db;
    private final JsonMapper json;
    private final HttpClient http=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();

    // Only this process can associate the random, request-scoped capability with a login.
    private record Grant(long user,String session,Instant expiry) {}
    private final Map<String,Grant> grants=new ConcurrentHashMap<>();
    record Question(String message,List<String> history,Boolean consent) {}

    GuideBridge(Auth auth,Commerce commerce,JdbcClient db,JsonMapper json) {
        this.auth=auth;this.commerce=commerce;this.db=db;this.json=json;
    }

    @PostMapping("/chat")
    Object chat(@RequestBody Question question) {
        Map<String,Object> body=new HashMap<>();
        body.put("message",required(question.message,500));
        if (question.history!=null) {
            check(question.history.size()<=6,"对话过长");
            body.put("history",question.history.stream().map(s->required(s,500)).toList());
        }
        String grant=Auth.secret(32);
        if (Boolean.TRUE.equals(question.consent)) {
            var user=auth.require("USER");
            grants.put(grant,new Grant(user.id(),Auth.digest(auth.bearer()),Instant.now().plusSeconds(40)));
            body.put("grant",grant);
        }
        try {
            var request=HttpRequest.newBuilder(URI.create("http://127.0.0.1:18741/chat"))
                .version(HttpClient.Version.HTTP_1_1).timeout(Duration.ofSeconds(30))
                .header("Content-Type","application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(body))).build();
            var response=http.send(request,HttpResponse.BodyHandlers.ofByteArray());
            if (response.statusCode()==200) return json.readTree(response.body());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (java.io.IOException | tools.jackson.core.JacksonException e) {
            // Keep transport details and credential-bearing bodies out of logs.
        } finally {
            grants.remove(grant);
        }
        throw new Fault(503,"找馆助手暂时不可用，请稍后再试");
    }

    @GetMapping("/guide/cards")
    List<Map<String,Object>> cards(@RequestParam LocalDateTime at,HttpServletRequest request) {
        Grant g=grants.get(auth.bearer());
        if (g==null || !Instant.now().isBefore(g.expiry) ||
            db.sql("SELECT account_id FROM sessions WHERE digest=? AND account_id=? AND expires_at>UTC_TIMESTAMP()")
              .params(g.session,g.user).query(Long.class).optional().isEmpty()) throw Auth.denied();
        check(request.getParameterMap().size()==1 && request.getParameterValues("at").length==1,"只允许指定查询时间");
        return commerce.eligible(g.user,at);
    }
}
