package hub;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.sql.SQLException;
import org.junit.jupiter.api.Test;
import org.springframework.dao.CannotAcquireLockException;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class OrderSubmissionTest {
    private final CommerceCheckout checkout=mock(CommerceCheckout.class);
    private final OrderSubmission service=new OrderSubmission(checkout,new SimpleMeterRegistry());
    private final CommerceCheckout.Payment payment=new CommerceCheckout.Payment(1,88,"same",1L);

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
