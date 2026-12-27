package hub;

import io.micrometer.core.instrument.MeterRegistry;
import jakarta.annotation.PreDestroy;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.*;
import java.net.URI;
import java.net.http.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;
import static hub.Fault.*;

@RestController
@RequestMapping("/api")
class GuideBridge {
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
    private final ScheduledThreadPoolExecutor timeouts = new ScheduledThreadPoolExecutor(1,
        Thread.ofPlatform().daemon(true).name("guide-response-timeout").factory());
    // Two instances share one Python process with twelve seats. Reject overflow before issuing a grant.
    private static final int SLOTS = 6;
    private final Semaphore turns = new Semaphore(SLOTS);
    @Value("${climb.guide.timeout-ms:30000}") private int timeoutMs;
    private final JsonMapper json;
    private final GuideAccess access;
    private final Timebox clock;
    private final GuidePreferences preferences;
    private final MeterRegistry meters;
    private final String instance;
    @Value("${climb.guide.port:18741}") private int guidePort;

    record Question(String message, List<String> history, Boolean consent, Boolean renewConsent, String conversationId, String strategy, JsonNode version) {}
    record Forget(String conversationId) {}
    private record Request(String message, List<String> history, String grant, JsonNode memory,
                           String strategy, String traceId) {}
    private record Event(String type, String stage, ObjectNode data, JsonNode memory, JsonNode recovery) {}

    GuideBridge(GuideAccess access, GuidePreferences preferences, JsonMapper json, MeterRegistry meters, Timebox clock,
                @Value("${server.port}") String instance) {
        this.access=access;
        this.preferences=preferences;
        this.clock=clock;
        this.json=json;
        this.meters=meters;
        this.instance=instance;
        timeouts.setRemoveOnCancelPolicy(true);
        meters.gauge("climb.guide.active",turns,s->SLOTS-s.availablePermits());
    }

    @PreDestroy
    void shutdown() {
        http.shutdownNow();
        timeouts.shutdownNow();
    }

    @PostMapping("/chat")
    ObjectNode chat(@RequestBody Question question, @RequestHeader(value="Authorization",required=false) String auth) {
        return exchange(question, auth, null);
    }

    @PostMapping(value="/chat/stream", produces="application/x-ndjson")
    void stream(@RequestBody Question question, @RequestHeader(value="Authorization",required=false) String auth,
                HttpServletResponse output) throws IOException {
        output.setContentType("application/x-ndjson;charset=UTF-8");
        output.setHeader("X-Accel-Buffering", "no");
        output.setHeader("Cache-Control", "no-store");
        try {
            ObjectNode reply = exchange(question, auth, output);
            send(output, Map.of("type","result","data",reply));
        } catch (Fault fault) {
            if (!output.isCommitted()) throw fault;
            send(output,Map.of("type","error","message",fault.getMessage()));
        }
    }

    private void send(HttpServletResponse output, Object event) throws IOException {
        var stream = output.getOutputStream();
        stream.write(json.writeValueAsBytes(event));
        stream.write('\n');
        stream.flush();
    }

    private ObjectNode exchange(Question question, String auth, HttpServletResponse output) {
        if (!turns.tryAcquire()) {
            outcome("busy");
            meters.counter("climb.guide.degraded","reason","busy").increment();
            throw new Fault(503,"找馆助手繁忙，可继续直接找馆");
        }
        try {
            var answer=invoke(question,auth,output);
            String status=answer.path("trace").path("status").asString();
            // 业务结果与 Servlet 状态独立。进度帧会提前提交 HTTP 200，未知失败不能当作成功。
            outcome(switch (status) {
                case "ok", "clarify", "denied", "none", "partial", "timeout" -> status;
                default -> "degraded";
            });
            return answer;
        } catch (Fault failure) {
            outcome(failure.status>=500 ? "unavailable" : "rejected");
            if (failure.status==503) meters.counter("climb.guide.degraded","reason","upstream").increment();
            throw failure;
        } catch (RuntimeException failure) {
            outcome("error");
            throw failure;
        } finally {
            turns.release();
        }
    }

    private void outcome(String status) {
        meters.counter("climb.guide.outcome","result",status).increment();
    }

    // Bound each NDJSON event before allocating a String, even without a newline.
    static String nextEvent(Reader input) throws IOException {
        var line = new StringBuilder();
        int c;
        while ((c=input.read())!=-1) {
            if (c=='\n') return line.toString();
            if (line.length()==65536) break;
            line.append((char)c);
        }
        throw unavailable();
    }

    private ObjectNode invoke(Question question, String auth, HttpServletResponse output) {
        String message=required(question.message(),500);
        String strategy=Objects.requireNonNullElse(question.strategy(),"dynamic");
        JsonNode requested=question.version();
        check(requested==null || requested.isNull() || requested.isIntegralNumber()
              && requested.canConvertToInt() && (requested.intValue()==1 || requested.intValue()==2),"助手版本无效");
        boolean v2=requested!=null && requested.asInt(1)==2;
        check(List.of("full","dynamic").contains(strategy) || v2 && "discover".equals(strategy),"工具模式无效");
        List<String> history=Objects.requireNonNullElse(question.history(),List.of());
        check(history.size()<=6,"对话过长");
        history=history.stream().map(s->required(s,500)).toList();
        boolean consent=Boolean.TRUE.equals(question.consent());
        boolean renew=Boolean.TRUE.equals(question.renewConsent()) || message.matches("(?:我)?(?:重新|再次)授权[。！!]?");
        long started=System.nanoTime();
        long deadline=started+TimeUnit.MILLISECONDS.toNanos(Math.min(30000,timeoutMs));
        var turn=meters.timer("climb.guide.phase","step","begin")
                .record(()->access.begin(question.conversationId(),auth,consent,renew,v2 ? 2 : 1));
        try {
            String trace=Objects.requireNonNullElseGet(MDC.get("traceId"),()->UUID.randomUUID().toString());
            ObjectNode payload=json.valueToTree(new Request(message,history,turn.grant(),turn.memory(),strategy,trace));
            if (v2 && auth!=null) {
                var profile=preferences.read();
                if (profile.enabled()) payload.set("profile",json.valueToTree(profile));
            }
            var request=prepare(payload,deadline,v2);
            var result=readResponse(request,deadline,output);
            if (deadline-System.nanoTime()<=0) throw unavailable();
            return meters.timer("climb.guide.phase","step","complete").record(()->finish(result,turn,strategy,v2));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (IOException | tools.jackson.core.JacksonException e) {
            // Responses, URLs and request objects may contain private data.
        } finally {
            try {
                meters.timer("climb.guide.phase","step","release").record(()->access.release(turn));
            } finally {
                meters.timer("climb.guide.turn","strategy",strategy).record(System.nanoTime()-started,TimeUnit.NANOSECONDS);
            }
        }
        throw unavailable();
    }

    private HttpRequest prepare(ObjectNode payload,long deadline,boolean v2) {
        byte[] bytes=json.writeValueAsBytes(payload);
        // 业务时间沿用入口的北京时间。真实截止点仅扣除本机传输与排队，不能使用演示时钟。
        String businessNow=clock.now().toString();
        long sentMs=System.currentTimeMillis();
        long remaining=deadline-System.nanoTime();
        // Keep room for transport, final validation and grant cleanup.
        long pythonMs=TimeUnit.NANOSECONDS.toMillis(remaining)-250;
        if (pythonMs<=0) throw unavailable();
        String path=v2 ? "/v2/chat/stream" : "/chat/stream";
        return HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+guidePort+path))
            .version(HttpClient.Version.HTTP_1_1).timeout(Duration.ofNanos(remaining))
            .header("Content-Type","application/json")
            .header("X-Guide-Budget-Ms",Long.toString(pythonMs))
            .header("X-Guide-Deadline-Ms",Long.toString(sentMs+pythonMs))
            .header("X-Guide-Now",businessNow)
            .POST(HttpRequest.BodyPublishers.ofByteArray(bytes)).build();
    }

    private Event readResponse(HttpRequest request,long deadline,HttpServletResponse output)
            throws IOException, InterruptedException {
        long sent=System.nanoTime();
        HttpResponse<InputStream> response;
        try {
            response=http.send(request,HttpResponse.BodyHandlers.ofInputStream());
        } finally {
            meters.timer("climb.guide.phase","step","headers").record(System.nanoTime()-sent,TimeUnit.NANOSECONDS);
        }
        long headers=System.nanoTime();
        try (var stream=response.body();
             var lines=new BufferedReader(new InputStreamReader(stream,java.nio.charset.StandardCharsets.UTF_8))) {
            long left=deadline-System.nanoTime();
            if (response.statusCode()!=200 || left<=0) throw unavailable();
            // The JDK InputStream handler returns on headers. Bound the response body and EOF too.
            ScheduledFuture<?> limit=timeouts.schedule(()->{
                try { stream.close(); } catch (IOException ignored) { }
            },left,TimeUnit.NANOSECONDS);
            try {
                for (int i=0;i<48;i++) {
                    var event=json.readValue(nextEvent(lines),Event.class);
                    if (event==null || deadline-System.nanoTime()<=0) throw unavailable();
                    if ("progress".equals(event.type()) && event.stage()!=null) {
                        if (output!=null) send(output,Map.of("type","progress","stage",event.stage()));
                    } else if ("result".equals(event.type()) && event.data()!=null
                            && event.memory()!=null && event.memory().isObject()
                            && event.data().path("trace").path("status").isString()
                            && event.data().path("answer").isString()) {
                        // Drain the HTTP framing before reusing the connection and committing this turn.
                        if (lines.read()!=-1) throw unavailable();
                        return event;
                    } else throw unavailable();
                }
                throw unavailable();
            } finally {
                limit.cancel(false);
            }
        } finally {
            meters.timer("climb.guide.phase","step","body").record(System.nanoTime()-headers,TimeUnit.NANOSECONDS);
        }
    }

    private ObjectNode finish(Event event,GuideAccess.Turn turn,String strategy,boolean v2) {
        ObjectNode data=event.data();
        var stats=(ObjectNode)data.path("trace");
        String status=stats.path("status").asString();
        if (List.of("ok","clarify","denied").contains(status) || v2 && List.of("none","partial").contains(status)) {
            access.complete(turn,event.memory());
            boolean revoked=turn.memory().path("revoked").asBoolean(false) || event.memory().path("revoked").asBoolean(false);
            data.putObject("access").put("allowed",turn.grant()!=null && !revoked).put("revoked",revoked);
        } else {
            // A valid Python timeout is an explicit degraded reply. Never apply its proposed
            // memory or accidentally renew a previously withdrawn authorization.
            boolean revoked=access.recover(turn,event.recovery() instanceof ObjectNode intent ? intent : null,v2);
            var permission=json.createObjectNode();
            permission.put("allowed",false);
            permission.put("revoked",revoked);
            data.set("access",permission);
            data.putNull("shopId");
            data.putArray("candidates");
            if (v2) {
                data.putNull("plan");
                data.putNull("suggestedProfile");
                data.putArray("followUps");
                data.putArray("citations");
            }
            meters.counter("climb.guide.degraded","reason","timeout".equals(status)?"tool_timeout":"tool_error")
                  .increment();
        }
        data.put("conversationId",turn.conversationId());
        stats.put("instance",instance);
        meters.summary("climb.guide.rounds","strategy",strategy).record(stats.path("rounds").asInt(0));
        meters.summary("climb.guide.calls","strategy",strategy).record(stats.path("callCount").asInt(0));
        return data;
    }

    private static Fault unavailable() { return new Fault(503,"找馆助手暂时不可用，请稍后再试"); }

    @PostMapping("/chat/forget")
    Map<String,Boolean> forget(@RequestBody Forget body,@RequestHeader(value="Authorization",required=false) String auth) {
        access.forget(body.conversationId(),auth);
        return Map.of("ok",true);
    }

    @GetMapping("/guide/benefits")
    List<Commerce.Benefit> benefits(@RequestParam LocalDateTime at,HttpServletRequest request,HttpServletResponse response) {
        check(request.getParameterMap().size()==1 && request.getParameterValues("at").length==1,"只允许指定查询时间");
        response.setHeader("X-Guide-Instance",instance);
        response.setHeader("Cache-Control","no-store");
        return access.benefits(at,GuideReadDeadline.from(request));
    }

    @GetMapping("/guide/cards")
    List<Commerce.Pass> cards(@RequestParam LocalDateTime at,HttpServletRequest request,HttpServletResponse response) {
        check(request.getParameterMap().size()==1 && request.getParameterValues("at").length==1,"只允许指定查询时间");
        response.setHeader("X-Guide-Instance",instance);
        response.setHeader("Cache-Control","no-store");
        return access.cards(at,GuideReadDeadline.from(request));
    }
}
