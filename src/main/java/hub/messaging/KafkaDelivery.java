package hub.messaging;

import java.util.*;
import java.util.concurrent.*;
import org.apache.kafka.clients.admin.NewTopic;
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
    static final String NOTICE="climbhub-reference.notice.v1",REPORT="climbhub-reference.report.v1";
    private final KafkaTemplate<String,String> kafka;
    private final EventStore store;
    private final FaultLab lab;
    KafkaDelivery(KafkaTemplate<String,String> kafka,EventStore store,FaultLab lab) {
        this.kafka=kafka;this.store=store;this.lab=lab;
    }
    @Bean NewTopic notices(){ return TopicBuilder.name(NOTICE).partitions(4).replicas(1).build(); }
    @Bean NewTopic reports(){ return TopicBuilder.name(REPORT).partitions(4).replicas(1).build(); }

    @Bean static CommonErrorHandler retries(EventStore store) {
        return new DefaultErrorHandler((r,ex)->store.dead(r.topic(),r.partition(),r.offset(),String.valueOf(r.value())),
            new FixedBackOff(350,2));
    }

    @Scheduled(fixedDelay=150,initialDelay=1200)
    void relay() {
        var batch=store.claim();
        if (batch.isEmpty()) return;
        lab.barrier("BEFORE_SEND",batch.getFirst().id());
        // Never do JDBC in the producer I/O callback. Settle each lease on the scheduler thread.
        Map<Long,CompletableFuture<Boolean>> pending=new LinkedHashMap<>();
        for (var event:batch) {
            try {
                var sent=kafka.send(event.kind().equals("NOTICE")?NOTICE:REPORT,
                    Long.toString(event.routingKey()),Long.toString(event.id()));
                pending.put(event.id(),sent.handle((r,error)->error==null));
            } catch (RuntimeException ex) {
                store.published(event.id(),false);
                break; // Lease expiration recovers the rest. Don't wait on a broken broker N times.
            }
        }
        pending.forEach((id,future)->store.published(id,future.join()));
    }

    @KafkaListener(topics=NOTICE,groupId="climbhub-reference.inbox.v1")
    void notifyBuyer(String payload) {
        long id=Long.parseLong(payload);
        if (lab.enabled("POISON_NOTICE")) throw new IllegalStateException("injected notice failure");
        store.apply(id,"NOTICE");
        lab.barrier("BEFORE_ACK",id);
    }
    @KafkaListener(topics=REPORT,groupId="climbhub-reference.analytics.v1")
    void aggregate(String payload) {
        store.apply(Long.parseLong(payload),"REPORT");
    }
}
