package hub;

import io.micrometer.core.instrument.MeterRegistry;
import java.sql.SQLException;
import org.springframework.dao.ConcurrencyFailureException;
import org.springframework.stereotype.Service;

/** Outside the transaction proxy. Only retry a MySQL deadlock victim, never an ambiguous commit. */
@Service
final class OrderSubmission {
    private final CommerceCheckout checkout;
    private final MeterRegistry meters;

    OrderSubmission(CommerceCheckout checkout, MeterRegistry meters) {
        this.checkout=checkout;
        this.meters=meters;
    }

    CommerceCheckout.Result ordinary(CommerceCheckout.Payment payment) {
        try {
            return checkout.ordinary(payment);
        } catch (ConcurrencyFailureException e) {
            if (!(e.getMostSpecificCause() instanceof SQLException sql)
                    || sql.getErrorCode()!=1213 || !"40001".equals(sql.getSQLState())) throw e;
            meters.counter("climb.purchase.deadlock.retry").increment();
            return checkout.ordinary(payment);
        }
    }
}
