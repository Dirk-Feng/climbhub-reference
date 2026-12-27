package hub.messaging;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import java.nio.ByteBuffer;
import java.util.LinkedHashMap;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.header.Headers;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import org.apache.kafka.clients.admin.NewTopic;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.*;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.config.TopicBuilder;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.*;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.util.backoff.FixedBackOff;

@Configuration
@org.springframework.boot.autoconfigure.condition.ConditionalOnProperty(name="climb.relay",matchIfMissing=true)
class KafkaDelivery {
    private static final String PREFIX = "climbhub-reference.${CLIMB_INSTANCE:v11}.";
    private final String noticeTopic;
    private final String reportTopic;
    private final KafkaTemplate<String,String> kafka;
    private final EventStore store;
    private final FaultLab lab;
    private final Timer sendTimer;

    KafkaDelivery(KafkaTemplate<String,String> kafka, EventStore store, FaultLab lab, MeterRegistry meters,
                  @Value(PREFIX + "notice.v1") String noticeTopic,
                  @Value(PREFIX + "report.v1") String reportTopic) {
        this.kafka = kafka;
        this.store = store;
        this.lab = lab;
        this.sendTimer = meters.timer("climb.events.send");
        this.noticeTopic = noticeTopic;
        this.reportTopic = reportTopic;
    }

    @Bean NewTopic notices() { return TopicBuilder.name(noticeTopic).partitions(4).replicas(1).build(); }
    @Bean NewTopic reports() { return TopicBuilder.name(reportTopic).partitions(4).replicas(1).build(); }

    private static final String LEASE_HEADER = "climb-lease";

    // Payloads remain decimal ids. Legacy records have no header and may only fail
    // an untouched legacy row. Malformed headers have no authority over a dispatch.
    static long failureLease(Headers headers) {
        var value=headers.lastHeader(LEASE_HEADER);
        if (value==null) return 0;
        if (value.value()==null || value.value().length!=Long.BYTES) return -2;
        long lease=ByteBuffer.wrap(value.value()).getLong();
        return lease>=2 && lease<Long.MAX_VALUE ? lease : -2;
    }

    @Bean static CommonErrorHandler retries(EventStore store) {
        return new DefaultErrorHandler((r,ex)->store.dead(r.topic(),r.partition(),r.offset(),
                String.valueOf(r.value()),failureLease(r.headers())),
            new FixedBackOff(350,2));
    }

    // Only the fixed-delay scheduler touches this field. There is no concurrent relay invocation.
    private int idleTicks;

    @Scheduled(fixedDelay=150,initialDelay=1200)
    void relay() {
        if (!store.consumeWakeup() && idleTicks>0) {
            idleTicks--;
            return;
        }
        idleTicks=0;
        var batch=store.claim();
        if (batch.isEmpty()) {
            idleTicks=3; // Keep polling for peer crashes, manual replays and expiring leases.
            return;
        }
        lab.barrier("BEFORE_SEND",batch.getFirst().id());
        // Never do JDBC in the producer I/O callback. Settle each lease on the scheduler thread.
        Map<EventStore.Dispatch,CompletableFuture<Boolean>> pending=new LinkedHashMap<>();
        for (var event:batch) {
            Timer.Sample latency = Timer.start();
            try {
                var message=new ProducerRecord<>(event.kind().equals("NOTICE") ? noticeTopic : reportTopic,
                    Long.toString(event.routingKey()),Long.toString(event.id()));
                message.headers().add(LEASE_HEADER,ByteBuffer.allocate(Long.BYTES).putLong(event.leaseVersion()).array());
                var sent=kafka.send(message);
                pending.put(event,sent.handle((r,error)->{
                    latency.stop(sendTimer);
                    return error == null;
                }));
            } catch (RuntimeException ex) {
                latency.stop(sendTimer);
                store.published(event,false);
                break; // Lease expiration recovers the rest. Don't wait on a broken broker N times.
            }
        }
        pending.forEach((event,future)->store.published(event,future.join()));
    }

    @Scheduled(fixedDelay=15000,initialDelay=3000)
    void sampleBacklog() { store.sampleBacklog(); }

    @KafkaListener(topics=PREFIX + "notice.v1",groupId=PREFIX + "inbox.v1")
    void notifyBuyer(String payload) {
        long id=Long.parseLong(payload);
        if (lab.enabled("POISON_NOTICE")) throw new IllegalStateException("injected notice failure");
        store.apply(id,"NOTICE");
        lab.barrier("BEFORE_ACK",id);
    }
    @KafkaListener(topics=PREFIX + "report.v1",groupId=PREFIX + "analytics.v1")
    void aggregate(String payload) {
        store.apply(Long.parseLong(payload),"REPORT");
    }
}
