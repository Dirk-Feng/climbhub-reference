package hub;

import com.sun.net.httpserver.HttpServer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.io.*;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import jakarta.servlet.http.HttpServletResponse;
import java.util.List;
import java.util.concurrent.*;
import org.junit.jupiter.api.*;
import org.springframework.test.util.ReflectionTestUtils;
import tools.jackson.databind.json.JsonMapper;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class GuideBridgeTest {
    private final GuideAccess access=mock(GuideAccess.class);
    private final GuidePreferences preferences=mock(GuidePreferences.class);
    private final SimpleMeterRegistry meters=new SimpleMeterRegistry();
    private final JsonMapper json=JsonMapper.builder().build();
    private final GuideBridge bridge=new GuideBridge(access,preferences,json,meters,new Timebox("2026-06-10T10:00"),"test");
    private final GuideBridge.Question q=new GuideBridge.Question("找馆",List.of(),false,false,null,null,null);

    @AfterEach void closeClient() {
        bridge.shutdown();
    }

    @Test void invalidProtocolsDoNotOpenThreads() {
        for (String version : List.of("0","3","2.5","\"2\"","true")) {
            var request=new GuideBridge.Question("找馆",List.of(),false,false,null,"dynamic",json.readTree(version));
            assertEquals(400,assertThrows(Fault.class,()->bridge.chat(request,null)).status);
        }
        var request=new GuideBridge.Question("找馆",List.of(),false,false,null,"discover",json.readTree("1"));
        assertEquals(400,assertThrows(Fault.class,()->bridge.chat(request,null)).status);
        verifyNoInteractions(access,preferences);
    }

    @Test void v2ForwardsOnlyTheProfileAndTurnGrantAndDiscardsFailedRecommendations() throws Exception {
        var turn=new GuideAccess.Turn("id","key",1,json.createObjectNode(),"one-round");
        String auth="Bearer session-never-forwarded";
        var request=new GuideBridge.Question("找馆",List.of(),true,true,null,"discover",json.readTree("2"));
        when(access.begin(null,auth,true,true,2)).thenReturn(turn);
        when(preferences.read()).thenReturn(new GuidePreferences.Profile(true,"V3","抱石","平衡",null,
            false,null,false,100,"杭州"));
        var intent=json.readTree("""
            {"plan":{"city":"杭州"},"turns":1}
            """);
        when(access.recover(turn,intent,true)).thenReturn(true);
        var input=new AtomicReference<String>();
        var budget=new AtomicLong();
        var statuses=new LinkedBlockingQueue<>(List.of("timeout","none","partial"));
        var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/v2/chat/stream",exchange->{
            try (exchange) {
                input.set(new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8));
                budget.set(Long.parseLong(exchange.getRequestHeaders().getFirst("X-Guide-Budget-Ms")));
                String status=statuses.remove();
                var reply=json.createObjectNode();
                reply.put("type","result");
                reply.putObject("memory").put("opted_in",true);
                var data=reply.putObject("data").put("answer","本轮结果");
                data.putObject("trace").put("status",status);
                if ("timeout".equals(status)) {
                    reply.set("recovery",intent);
                    data.put("shopId",2).putArray("candidates").add(2);
                    data.putObject("plan").putArray("sessions").add(1);
                }
                exchange.sendResponseHeaders(200,0);
                exchange.getResponseBody().write((json.writeValueAsString(reply)+"\n").getBytes(StandardCharsets.UTF_8));
            }
        });
        server.start();
        try {
            ReflectionTestUtils.setField(bridge,"guidePort",server.getAddress().getPort());
            ReflectionTestUtils.setField(bridge,"timeoutMs",9000);
            var result=bridge.chat(request,auth);
            assertTrue(budget.get()>0 && budget.get()<=8750);
            assertFalse(input.get().contains("session-never-forwarded"));
            var payload=json.readTree(input.get());
            assertEquals("杭州",payload.path("profile").path("city").asString());
            assertEquals("one-round",payload.path("grant").asString());
            assertEquals("discover",payload.path("strategy").asString());
            assertTrue(result.path("access").path("revoked").asBoolean(false));
            assertFalse(result.path("access").path("allowed").asBoolean(true));
            assertTrue(result.path("plan").isNull());
            assertTrue(result.path("shopId").isNull());
            assertTrue(result.path("candidates").isEmpty());
            assertFalse(result.has("recovery"));
            verify(access).recover(turn,intent,true);
            verify(access,never()).complete(any(),any());
            for (String status : List.of("none","partial")) {
                assertEquals(status,bridge.chat(request,auth).path("trace").path("status").asString());
                assertEquals(1,meters.get("climb.guide.outcome").tag("result",status).counter().count());
            }
            verify(access,times(2)).complete(eq(turn),any());
            verify(access,times(3)).release(turn);
        } finally {
            server.stop(0);
        }
    }

    @Test void boundedLinesRejectTruncationAndOverlongData() throws Exception {
        assertEquals("完成",GuideBridge.nextEvent(new StringReader("完成\n")));
        assertThrows(Fault.class,()-> GuideBridge.nextEvent(new StringReader("{}")));
        assertThrows(Fault.class,()-> GuideBridge.nextEvent(new StringReader("a".repeat(65537)+"\n")));
    }

    @Test void incompleteOrStalledBodyReleasesGrantWithoutCommittingConversation() throws Exception {
        var turn=new GuideAccess.Turn("id","key",1,json.createObjectNode(),null);
        when(access.begin(null,null,false,false,1)).thenReturn(turn);
        var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        var sent=new CountDownLatch(1);
        var release=new CountDownLatch(1);
        server.createContext("/chat/stream",exchange->{
            try (exchange) {
                exchange.getRequestBody().readAllBytes();
                exchange.sendResponseHeaders(200,0);
                var body=exchange.getResponseBody();
                body.write("{".getBytes());
                body.flush();
                sent.countDown();
                try { release.await(10,TimeUnit.SECONDS); }
                catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            }
        });
        server.start();
        ReflectionTestUtils.setField(bridge,"guidePort",server.getAddress().getPort());
        // Budget includes cold HttpClient, DNS and class loading. The server never finishes the body.
        ReflectionTestUtils.setField(bridge,"timeoutMs",4000);
        try (var requests=Executors.newVirtualThreadPerTaskExecutor()) {
            var response=requests.submit(()->assertThrows(Fault.class,()->bridge.chat(q,null)));
            assertTrue(sent.await(5,TimeUnit.SECONDS));
            assertEquals(503,response.get(5,TimeUnit.SECONDS).status);
            assertEquals(1,meters.get("climb.guide.degraded").counter().count());
            verify(access).release(turn);
            verify(access,never()).complete(any(),any());
        } finally {
            release.countDown();
            server.stop(0);
        }
    }

    @Test void budgetIsForwardedAndDegradedTurnsCannotRenewWithdrawnAccess() throws Exception {
        var turn=new GuideAccess.Turn("id","key",1,json.createObjectNode(),"temporary");
        when(access.begin(null,null,false,false,1)).thenReturn(turn);
        when(access.recover(turn,null,false)).thenReturn(true);
        var budget=new AtomicLong();
        var deadline=new AtomicLong();
        var businessNow=new AtomicReference<String>();
        var bodies=new LinkedBlockingQueue<String>();
        String terminal="""
            {"type":"result","data":{"trace":{"status":"timeout"},"answer":"查询超时","access":{"allowed":true}},"memory":{}}
            """;
        bodies.add(terminal);
        bodies.add(terminal+terminal);
        bodies.add("""
            {"type":"progress","stage":"查询"}
            """+terminal);
        bodies.add(terminal.replace("timeout","ok"));
        var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/chat/stream",exchange->{
            try (exchange) {
                exchange.getRequestBody().readAllBytes();
                var header=exchange.getRequestHeaders().getFirst("X-Guide-Budget-Ms");
                budget.set(header==null ? -1 : Long.parseLong(header));
                deadline.set(Long.parseLong(exchange.getRequestHeaders().getFirst("X-Guide-Deadline-Ms")));
                businessNow.set(exchange.getRequestHeaders().getFirst("X-Guide-Now"));
                exchange.sendResponseHeaders(200,0);
                exchange.getResponseBody().write(bodies.remove().getBytes(StandardCharsets.UTF_8));
            }
        });
        server.start();
        try {
            ReflectionTestUtils.setField(bridge,"guidePort",server.getAddress().getPort());
            ReflectionTestUtils.setField(bridge,"timeoutMs",9000);
            long before=System.currentTimeMillis();
            var degraded=bridge.chat(q,null);
            assertTrue(budget.get()>0 && budget.get()<=8750);
            assertEquals("2026-06-10T10:00",businessNow.get());
            assertTrue(deadline.get()-budget.get()>=before);
            assertTrue(deadline.get()-budget.get()<=System.currentTimeMillis());
            assertEquals(1,meters.get("climb.guide.outcome").tag("result","timeout").counter().count());
            assertFalse(degraded.path("access").path("allowed").asBoolean(true));
            assertTrue(degraded.path("access").path("revoked").asBoolean(false));
            assertEquals("timeout",degraded.path("trace").path("status").asString());
            assertEquals(1,meters.get("climb.guide.degraded").tag("reason","tool_timeout").counter().count());

            // A second terminal frame and a disconnected browser both invalidate the response.
            assertEquals(503,assertThrows(Fault.class,()->bridge.chat(q,null)).status);
            var browser=mock(HttpServletResponse.class);
            when(browser.getOutputStream()).thenThrow(new IOException("disconnected"));
            assertEquals(503,assertThrows(Fault.class,()->bridge.stream(q,null,browser)).status);
            verify(access,never()).complete(any(),any());
            verify(access,times(3)).release(turn);
            assertEquals(0,meters.get("climb.guide.active").gauge().value());

            // No leaked permit or poisoned stream on the next healthy request.
            assertEquals("ok",bridge.chat(q,null).path("trace").path("status").asString());
            verify(access).complete(eq(turn),any());
            verify(access,times(4)).release(turn);
            assertEquals(1,meters.get("climb.guide.outcome").tag("result","ok").counter().count());
            assertEquals(2,meters.get("climb.guide.outcome").tag("result","unavailable").counter().count());
            assertEquals(4,meters.get("climb.guide.phase").tag("step","body").timer().count());
        } finally {
            server.stop(0);
        }
    }
}
