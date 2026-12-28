package hub.messaging;

import java.nio.ByteBuffer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import static org.mockito.Mockito.*;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertEquals;

class DeliveryHeaderTest {
    @Test void idlePollsRemainBoundedAndLocalCommitWakesNextTick() {
        var store=mock(EventStore.class);
        var meters = new SimpleMeterRegistry();
        try {
            var relay=new KafkaDelivery(null,store,null,meters,"notice","report");
            for (int i=0;i<4;i++) relay.relay();
            verify(store).claim();
            relay.relay();
            verify(store,times(2)).claim();
            when(store.consumeWakeup()).thenReturn(true);
            relay.relay();
            verify(store,times(3)).claim();
        } finally {
            meters.close();
        }
    }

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
