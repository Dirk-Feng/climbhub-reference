package hub.security;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.util.Optional;
import java.util.concurrent.*;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.CannotGetJdbcConnectionException;
import org.springframework.mock.web.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class PurchaseAdmissionTest {
    private final SessionDirectory directory=mock(SessionDirectory.class);
    private final AccessPolicy.BearerFilter filter=new AccessPolicy.BearerFilter(
        directory,"test",new SimpleMeterRegistry(),1,30);

    private MockHttpServletRequest buy() {
        var request=new MockHttpServletRequest("POST","/api/campaigns/5/buy");
        request.addHeader("Authorization","Bearer test-only");
        return request;
    }

    @Test void saturationRefusesBeforeAuthAndReleasesOnExit() throws Exception {
        var entered=new CountDownLatch(1);
        var release=new CountDownLatch(1);
        when(directory.find("test-only",null)).thenReturn(Optional.empty());
        try (var executor=Executors.newVirtualThreadPerTaskExecutor()) {
            var first=executor.submit(()->{
                filter.doFilter(buy(),new MockHttpServletResponse(),(req,res)->{
                    entered.countDown();
                    try { assertTrue(release.await(10,TimeUnit.SECONDS)); }
                    catch(InterruptedException e) { throw new AssertionError(e); }
                });
                return true;
            });
            try {
                assertTrue(entered.await(5,TimeUnit.SECONDS));
                var busy=new MockHttpServletResponse();
                filter.doFilter(buy(),busy,(req,res)->fail("overload reached handler"));
                assertEquals(429,busy.getStatus());
                assertNotNull(busy.getHeader("X-Request-Id"));
                verify(directory,times(1)).find("test-only",null);
                var health=new MockHttpServletResponse();
                filter.doFilter(new MockHttpServletRequest("GET","/api/health"),health,new MockFilterChain());
                assertEquals(200,health.getStatus());
            } finally {
                release.countDown();
            }
            assertTrue(first.get());
        }
        filter.doFilter(buy(),new MockHttpServletResponse(),new MockFilterChain());
        verify(directory,times(2)).find("test-only",null);
    }

    @Test void unavailableSessionStoreFailsClosedWithoutLeakingThePermit() throws Exception {
        when(directory.find("test-only",null))
            .thenThrow(new CannotGetJdbcConnectionException("fixture")).thenReturn(Optional.empty());
        var unavailable=new MockHttpServletResponse();
        filter.doFilter(buy(),unavailable,(req,res)->fail("failed auth reached handler"));
        assertEquals(503,unavailable.getStatus());
        assertFalse(unavailable.getContentAsString().contains("fixture"));
        var next=new MockHttpServletResponse();
        filter.doFilter(buy(),next,new MockFilterChain());
        assertEquals(200,next.getStatus());
    }
}
