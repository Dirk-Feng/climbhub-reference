package hub;

import com.sun.net.httpserver.HttpServer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.io.*;
import java.net.InetSocketAddress;
import java.util.List;
import java.util.concurrent.*;
import org.junit.jupiter.api.*;
import org.springframework.test.util.ReflectionTestUtils;
import tools.jackson.databind.json.JsonMapper;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class GuideBridgeTest {
    private final GuideAccess access=mock(GuideAccess.class);
    private final SimpleMeterRegistry meters=new SimpleMeterRegistry();
    private final JsonMapper json=JsonMapper.builder().build();
    private final GuideBridge bridge=new GuideBridge(access,json,meters,"test");
    private final GuideBridge.Question q=new GuideBridge.Question("找馆",List.of(),false,false,null,null);

    @Test void boundedLinesRejectTruncationAndOverlongData() throws Exception {
        assertEquals("完成",GuideBridge.nextEvent(new StringReader("完成\n")));
        assertThrows(Fault.class,()-> GuideBridge.nextEvent(new StringReader("{}")));
        assertThrows(Fault.class,()-> GuideBridge.nextEvent(new StringReader("a".repeat(65537)+"\n")));
    }

    @Test void incompleteOrStalledBodyReleasesGrantWithoutCommittingConversation() throws Exception {
        var turn=new GuideAccess.Turn("id","key",1,json.createObjectNode(),null);
        when(access.begin(null,null,false,false)).thenReturn(turn);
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
}
