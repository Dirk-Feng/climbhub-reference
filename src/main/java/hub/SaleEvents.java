package hub;

import hub.messaging.EventStore;
import hub.messaging.FaultLab;
import org.slf4j.MDC;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;

@Service
class SaleEvents {
    private final EventStore events;
    private final FaultLab lab;
    SaleEvents(EventStore events,FaultLab lab) {this.events=events;this.lab=lab;}

    @Transactional(propagation=Propagation.MANDATORY)
    public void record(long orderId) {
        events.enqueue(orderId,MDC.get("traceId"));
        if (lab.enabled("SYNC")) events.applyInline(orderId);
    }
}
