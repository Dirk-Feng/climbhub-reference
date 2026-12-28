package hub;

import hub.CommerceCheckout.Claim;
import hub.CommerceCheckout.Result;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class CommerceAdmissionTest {
    @Test void aHotCampaignLeavesSlotsForAnotherAndReleasesOnFailure() throws Exception {
        var checkout = mock(CommerceCheckout.class);
        var catalog = mock(CommerceCatalog.class);
        when(catalog.strategy(anyLong(), eq(true))).thenReturn(CommerceCatalog.Strategy.PAIRED);
        var payment = new Claim(7, 39, "same-user", 1, 1);
        var entered = new CountDownLatch(2);
        var release = new CountDownLatch(1);
        var calls = new AtomicInteger();
        when(checkout.campaign(1, payment, true, false)).thenAnswer(call -> {
            if (calls.incrementAndGet() <= 2) {
                entered.countDown();
                assertTrue(release.await(10, TimeUnit.SECONDS));
                throw new Fault(409, "已售罄");
            }
            return new Result(false, null);
        });
        when(checkout.campaign(2, payment, true, false)).thenReturn(new Result(false, null));
        var meters = new SimpleMeterRegistry();
        try (var threads = Executors.newVirtualThreadPerTaskExecutor()) {
            var gate = new CommerceAdmission(checkout, catalog, meters, mock(StringRedisTemplate.class), 300, true);
            Callable<Fault> blocked = () -> assertThrows(Fault.class, () -> gate.buy(1, payment));
            var first = threads.submit(blocked);
            var second = threads.submit(blocked);
            Future<Result> queued;
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS));
                queued = threads.submit(() -> gate.buy(1, payment));
                assertFalse(threads.submit(() -> gate.buy(2, payment)).get(5, TimeUnit.SECONDS).replay());
                assertThrows(TimeoutException.class, () -> queued.get(100, TimeUnit.MILLISECONDS));
            } finally {
                release.countDown();
            }
            assertEquals(409, first.get().status);
            assertEquals(409, second.get().status);
            assertFalse(queued.get(5, TimeUnit.SECONDS).replay());
        } finally {
            meters.close();
        }
    }
}
