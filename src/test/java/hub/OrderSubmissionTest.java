package hub;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.sql.SQLException;
import java.util.concurrent.*;
import org.junit.jupiter.api.Test;
import org.springframework.dao.CannotAcquireLockException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class OrderSubmissionTest {
    private final CommerceCheckout checkout=mock(CommerceCheckout.class);
    private final OrderSubmission service=new OrderSubmission(checkout,new SimpleMeterRegistry());
    private final CommerceCheckout.Payment payment=new CommerceCheckout.Payment(1,88,"same",1L);

    @Test void queuedRequestDoesNotEnterTheTransactionAndFailureReleasesAdmission() throws Exception {
        var gate = new OrderSubmission(checkout, new SimpleMeterRegistry(), 1, 0);
        var entered = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var result = new CommerceCheckout.Result(true, null);
        when(checkout.ordinary(payment)).thenAnswer(call -> {
            entered.countDown();
            assertTrue(release.await(10, TimeUnit.SECONDS));
            throw new Fault(409, "本次请求已拒绝");
        }).thenReturn(result);
        try (var pool = Executors.newSingleThreadExecutor()) {
            var first = pool.submit(() -> assertThrows(Fault.class, () -> gate.ordinary(payment)));
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS));
                assertEquals(503, assertThrows(Fault.class, () -> gate.ordinary(payment)).status);
                verify(checkout, times(1)).ordinary(same(payment));
            } finally {
                release.countDown();
            }
            assertEquals(409, first.get(5, TimeUnit.SECONDS).status);
            assertSame(result, gate.ordinary(payment));
        }
    }

    @Test void onlyOneRetryThroughTransactionProxy() {
        var deadlock=new CannotAcquireLockException("victim",new SQLException("deadlock","40001",1213));
        when(checkout.ordinary(payment)).thenThrow(deadlock);
        assertThrows(CannotAcquireLockException.class,()->service.ordinary(payment));
        verify(checkout,times(2)).ordinary(same(payment));
    }

    @Test void retainRequestNumberAfterLockTimeout() {
        when(checkout.ordinary(payment)).thenThrow(new CannotAcquireLockException("wait",new SQLException("wait","HY000",1205)));
        assertThrows(CannotAcquireLockException.class,()->service.ordinary(payment));
        verify(checkout).ordinary(payment);
        assertEquals(503,new Errors().busy().getStatusCode().value());
    }
}
