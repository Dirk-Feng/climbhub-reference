package hub.messaging;

import hub.Fault;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.annotation.PreDestroy;
import java.util.concurrent.*;
import java.util.function.Supplier;
import org.slf4j.MDC;
import org.springframework.dao.TransientDataAccessException;
import org.springframework.stereotype.Component;

/** Only the expensive aggregate can be omitted. Rows are always required. */
@Component
class BoardWorkers {
    enum Mode { serial, pool, virtual }
    record Result<R,T>(R rows,T totals) {}

    private final MeterRegistry meters;
    private final Semaphore requests = new Semaphore(8);
    private final Semaphore virtualSlots = new Semaphore(4);
    private final ExecutorService workers = new ThreadPoolExecutor(4,4,0,TimeUnit.SECONDS,
        new ArrayBlockingQueue<>(4),Thread.ofPlatform().name("event-board-",0).factory(),
        new ThreadPoolExecutor.AbortPolicy());
    private final ExecutorService virtual = Executors.newVirtualThreadPerTaskExecutor();

    BoardWorkers(MeterRegistry meters) { this.meters=meters; }

    @PreDestroy void stop() {
        workers.shutdownNow();
        virtual.shutdownNow();
    }

    <R,T> Result<R,T> read(Mode mode,Supplier<R> rows,Supplier<T> totals) {
        if (!requests.tryAcquire()) {
            meters.counter("climb.board.rejected").increment();
            throw new Fault(503,"消息查询繁忙，请稍后重试");
        }
        long start=System.nanoTime();
        long deadline=start+TimeUnit.MILLISECONDS.toNanos(2200);
        CompletableFuture<T> task=null;
        try {
            if (mode!=Mode.serial) {
                String trace=MDC.get("traceId"); // Do not propagate SecurityContext, JDBC or request-scoped objects.
                try {
                    task=CompletableFuture.supplyAsync(() -> aggregate(mode,totals,trace,deadline),
                        mode==Mode.virtual ? virtual : workers);
                } catch (RejectedExecutionException full) {
                    return partial(rows.get(),mode);
                }
            }
            R page=rows.get();
            try {
                T counts=task==null ? totals.get() : task.get(deadline-System.nanoTime(),TimeUnit.NANOSECONDS);
                return new Result<>(page,counts);
            } catch (TimeoutException|TransientDataAccessException e) {
                return partial(page,mode);
            } catch (ExecutionException e) {
                if (e.getCause() instanceof TransientDataAccessException || e.getCause() instanceof TimeoutException)
                    return partial(page,mode);
                throw new IllegalStateException("event totals unavailable",e.getCause());
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new Fault(503,"消息查询中断");
        } catch (TransientDataAccessException e) {
            throw new Fault(503,"消息查询超时，请稍后重试");
        } finally {
            // Cancellation may only discard late JDBC results. Each SELECT also has a server-side time limit.
            if (task!=null && !task.isDone()) task.cancel(false);
            requests.release();
            meters.timer("climb.board.read","mode",mode.name()).record(System.nanoTime()-start,TimeUnit.NANOSECONDS);
        }
    }

    private <T> T aggregate(Mode mode,Supplier<T> totals,String trace,long deadline) {
        boolean acquired=false;
        try {
            if (trace!=null) MDC.put("traceId",trace);
            if (mode==Mode.virtual) {
                acquired=virtualSlots.tryAcquire(deadline-System.nanoTime(),TimeUnit.NANOSECONDS);
                if (!acquired) throw new CompletionException(new TimeoutException());
            }
            if (System.nanoTime()>=deadline) throw new CompletionException(new TimeoutException());
            return totals.get();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new CompletionException(e);
        } finally {
            if (acquired) virtualSlots.release();
            MDC.remove("traceId");
        }
    }

    private <R,T> Result<R,T> partial(R page,Mode mode) {
        meters.counter("climb.board.partial","mode",mode.name()).increment();
        return new Result<>(page,null);
    }
}
