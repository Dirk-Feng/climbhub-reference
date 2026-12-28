package hub;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.StringJoiner;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.MethodParameter;
import org.springframework.http.MediaType;
import org.springframework.http.converter.HttpMessageConverter;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.transaction.TransactionExecution;
import org.springframework.transaction.TransactionExecutionListener;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.servlet.mvc.method.annotation.ResponseBodyAdvice;

/** Only the lab records per-request spans. Never carry transaction state onto executor threads. */
@RestControllerAdvice
@ConditionalOnProperty(name="climb.lab",havingValue="true")
public final class Diagnostics implements ResponseBodyAdvice<Object>, TransactionExecutionListener {
    private static final ThreadLocal<Sample> CURRENT = new ThreadLocal<>();
    private static final org.slf4j.Logger LOG = LoggerFactory.getLogger(Diagnostics.class);

    @FunctionalInterface
    public interface Scope extends AutoCloseable {
        Scope NONE = () -> {};
        @Override void close();
    }

    private static final class Sample {
        final long start = System.nanoTime();
        final long epoch = System.currentTimeMillis();
        final Map<String,Long> spans = new LinkedHashMap<>();
        long begin, commit, prepared;

        void add(String name, long nanos) {
            spans.merge(name,nanos,Long::sum);
        }

        String header() {
            var output = new StringJoiner(", ");
            spans.forEach((name,nanos) -> output.add(name+";dur="+(Math.round(nanos/1000.0)/1000.0)));
            return output.toString();
        }
    }

    public static Scope open(String client, String instance) {
        if (client==null || !client.matches("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")) return Scope.NONE;
        var sample = new Sample();
        CURRENT.set(sample);
        return () -> {
            CURRENT.remove();
            long end=System.nanoTime();
            if (sample.prepared!=0) sample.add("write",end-sample.prepared);
            sample.add("total",end-sample.start);
            if (end-sample.start>=250_000_000L || sample.spans.containsKey("promotion")) {
                LOG.atInfo().addKeyValue("client",client).addKeyValue("instance",instance)
                    .addKeyValue("startMs",sample.epoch).addKeyValue("timing",sample.header()).log("lab-sample");
            }
        };
    }

    public static Scope stage(String name) {
        Sample s=CURRENT.get();
        if (s==null) return Scope.NONE;
        long start=System.nanoTime();
        return () -> s.add(name,System.nanoTime()-start);
    }

    public static void mark(String name) {
        Sample s=CURRENT.get();
        if (s!=null) s.spans.put(name,System.nanoTime()-s.start);
    }

    @Override public void beforeBegin(TransactionExecution tx) {
        Sample s=CURRENT.get();
        if (s!=null) s.begin=System.nanoTime();
    }

    @Override public void afterBegin(TransactionExecution tx,Throwable failure) {
        Sample s=CURRENT.get();
        if (s!=null) s.add("begin",System.nanoTime()-s.begin);
    }

    @Override public void beforeCommit(TransactionExecution tx) {
        Sample s=CURRENT.get();
        if (s!=null) s.commit=System.nanoTime();
    }

    @Override public void afterCommit(TransactionExecution tx,Throwable failure) { finish(true); }
    @Override public void afterRollback(TransactionExecution tx,Throwable failure) { finish(false); }

    private void finish(boolean committed) {
        Sample s=CURRENT.get();
        if (s==null) return;
        long end=System.nanoTime();
        if (committed && s.commit!=0) s.add("commit",end-s.commit);
        s.add("tx",end-s.begin);
        s.spans.put("txend",end-s.start);
    }

    @Override public boolean supports(MethodParameter p,Class<? extends HttpMessageConverter<?>> converter) {
        return CURRENT.get()!=null;
    }

    @Override public Object beforeBodyWrite(Object body,MethodParameter p,MediaType media,
            Class<? extends HttpMessageConverter<?>> converter,ServerHttpRequest request,ServerHttpResponse response) {
        Sample s=CURRENT.get();
        if (s!=null) {
            s.prepared=System.nanoTime();
            s.spans.put("prepared",s.prepared-s.start);
            response.getHeaders().set("Server-Timing",s.header());
        }
        return body;
    }
}
