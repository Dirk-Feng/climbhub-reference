package hub.messaging;

import java.nio.ByteBuffer;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;

class DeliveryHeaderTest {
    @Test void onlyTheCurrentDispatchCanReportAnExhaustedConsumer() {
        var headers = new RecordHeaders();
        assertEquals(0, KafkaDelivery.failureLease(headers));
        headers.add("climb-lease", new byte[]{2});
        assertEquals(-2, KafkaDelivery.failureLease(headers));
        headers.add("climb-lease", ByteBuffer.allocate(8).putLong(17L).array());
        assertEquals(17, KafkaDelivery.failureLease(headers));
        headers.add("climb-lease", ByteBuffer.allocate(8).putLong(-1L).array());
        assertEquals(-2, KafkaDelivery.failureLease(headers));
    }
}
