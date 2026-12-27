package hub;

import io.micrometer.core.instrument.MeterRegistry;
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
    private static final ScheduledExecutorService TIMEOUTS = Executors.newSingleThreadScheduledExecutor(
        Thread.ofPlatform().daemon(true).name("guide-response-timeout").factory());
    // Two instances share one Python process with twelve seats. Reject overflow before issuing a grant.
    private final Semaphore turns = new Semaphore(6);
    @Value("${climb.guide.timeout-ms:30000}") private int timeoutMs;
    private final JsonMapper json;
    private final GuideAccess access;
    private final MeterRegistry meters;
    private final String instance;
    @Value("${climb.guide.port:18741}") private int guidePort;

    record Question(String message, List<String> history, Boolean consent, Boolean renewConsent, String conversationId, String strategy) {}
    record Forget(String conversationId) {}
    private record Request(String message, List<String> history, String grant, JsonNode memory,
                           String strategy, String traceId) {}
    private record Event(String type, String stage, ObjectNode data, JsonNode memory) {}

    GuideBridge(GuideAccess access, JsonMapper json, MeterRegistry meters,
                @Value("${server.port}") String instance) {
        this.access=access;
        this.json=json;
        this.meters=meters;
        this.instance=instance;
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
            meters.counter("climb.guide.degraded","reason","busy").increment();
            throw new Fault(503,"找馆助手繁忙，可继续直接找馆");
        }
        try {
            return invoke(question, auth, output);
        } catch (Fault failure) {
            if (failure.status==503) meters.counter("climb.guide.degraded","reason","upstream").increment();
            throw failure;
        } finally {
            turns.release();
        }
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
        check(List.of("full","dynamic").contains(strategy),"工具模式无效");
        List<String> history=Objects.requireNonNullElse(question.history(),List.of());
        check(history.size()<=6,"对话过长");
        history=history.stream().map(s->required(s,500)).toList();
        boolean consent=Boolean.TRUE.equals(question.consent());
        boolean renew=Boolean.TRUE.equals(question.renewConsent()) || message.matches("(?:我)?(?:重新|再次)授权[。！!]?");
        long started=System.nanoTime();
        var turn=access.begin(question.conversationId(),auth,consent,renew);
        try {
            String trace=Objects.requireNonNullElseGet(MDC.get("traceId"),()->UUID.randomUUID().toString());
            var payload=new Request(message,history,turn.grant(),turn.memory(),strategy,trace);
            long remaining=TimeUnit.MILLISECONDS.toNanos(timeoutMs)-(System.nanoTime()-started);
            if (remaining<=0) throw unavailable();
            var request=HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+guidePort+"/chat/stream"))
                .version(HttpClient.Version.HTTP_1_1).timeout(Duration.ofNanos(remaining))
                .header("Content-Type","application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(payload))).build();
            var response=http.send(request,HttpResponse.BodyHandlers.ofInputStream());
            try (var stream=response.body(); var lines=new BufferedReader(new InputStreamReader(stream,java.nio.charset.StandardCharsets.UTF_8))) {
                if (response.statusCode()!=200) throw unavailable();
                // The JDK InputStream body handler returns on headers. Bound a stalled response body too.
                long left=TimeUnit.MILLISECONDS.toNanos(timeoutMs)-(System.nanoTime()-started);
                ScheduledFuture<?> limit=TIMEOUTS.schedule(()->{
                    try { stream.close(); } catch (IOException ignored) { }
                }, Math.max(0,left),TimeUnit.NANOSECONDS);
                try {
                    for (int i=0;i<48;i++) {
                        String line=nextEvent(lines);
                        var event=json.readValue(line,Event.class);
                        if ("progress".equals(event.type()) && event.stage()!=null) {
                            if (output!=null) send(output,Map.of("type","progress","stage",event.stage()));
                        } else if ("result".equals(event.type()) && event.data()!=null
                                && event.memory()!=null && event.memory().isObject()
                                && event.data().path("trace").isObject() && event.data().path("answer").isString()) {
                            access.complete(turn,event.memory());
                            ObjectNode data=event.data();
                            data.put("conversationId",turn.conversationId());
                            JsonNode stats=data.path("trace");
                            if (stats instanceof ObjectNode details) details.put("instance",instance);
                            meters.summary("climb.guide.rounds","strategy",strategy).record(stats.path("rounds").asInt(0));
                            meters.summary("climb.guide.calls","strategy",strategy).record(stats.path("callCount").asInt(0));
                            return data;
                        } else throw unavailable();
                    }
                } finally {
                    limit.cancel(false);
                }
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (IOException | tools.jackson.core.JacksonException e) {
            // Responses, URLs and request objects may contain private data.
        } finally {
            access.release(turn);
            meters.timer("climb.guide.turn","strategy",strategy).record(System.nanoTime()-started,TimeUnit.NANOSECONDS);
        }
        throw unavailable();
    }

    private static Fault unavailable() { return new Fault(503,"找馆助手暂时不可用，请稍后再试"); }

    @PostMapping("/chat/forget")
    Map<String,Boolean> forget(@RequestBody Forget body,@RequestHeader(value="Authorization",required=false) String auth) {
        access.forget(body.conversationId(),auth);
        return Map.of("ok",true);
    }

    @GetMapping("/guide/cards")
    List<Commerce.Pass> cards(@RequestParam LocalDateTime at,HttpServletRequest request,HttpServletResponse response) {
        check(request.getParameterMap().size()==1 && request.getParameterValues("at").length==1,"只允许指定查询时间");
        response.setHeader("X-Guide-Instance",instance);
        response.setHeader("Cache-Control","no-store");
        return access.cards(at);
    }
}
