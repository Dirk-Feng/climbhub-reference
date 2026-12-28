package hub.messaging;

import hub.Fault;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.sql.SQLException;
import java.util.concurrent.*;
import org.junit.jupiter.api.*;
import org.slf4j.MDC;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.jdbc.UncategorizedSQLException;
import static org.junit.jupiter.api.Assertions.*;

class BoardWorkersTest {
    final SimpleMeterRegistry meters = new SimpleMeterRegistry();
    final BoardWorkers board = new BoardWorkers(meters);

    @AfterEach void stop() {
        board.stop();
        meters.close();
        MDC.clear();
    }

    @Test void contextAndPartialFailureAreExplicitAcrossModes() {
        for (var mode : BoardWorkers.Mode.values()) {
            MDC.put("traceId","request-1");
            MDC.put("sensitive","never-copy");
            var r = board.read(mode,() -> 42,() -> {
                if (mode!=BoardWorkers.Mode.serial) assertNull(MDC.get("sensitive"));
                return MDC.get("traceId");
            });
            assertEquals(42,r.rows());
            assertEquals("request-1",r.totals());
            assertEquals("request-1",MDC.get("traceId"));
            MDC.clear();
            assertNull(board.read(mode,() -> 1,() -> MDC.get("traceId")).totals());
            var partial=board.read(mode,() -> 42,() -> {throw new QueryTimeoutException("aggregate");});
            assertEquals(42,partial.rows());
            assertNull(partial.totals());
            assertEquals(1,meters.get("climb.board.partial").tag("mode",mode.name()).counter().count());
            assertThrows(Fault.class,() -> board.read(mode,() -> {throw new QueryTimeoutException("rows");},() -> 0));
        }
    }

    @Test void mysqlStatementBudgetOmitsOnlyTheAggregate() {
        for (var mode : BoardWorkers.Mode.values()) {
            var result=board.read(mode,() -> 42,() -> {
                throw new UncategorizedSQLException("aggregate","SELECT",new SQLException("budget","HY000",3024));
            });
            assertEquals(42,result.rows());
            assertNull(result.totals());
        }
    }

    @Test void admittedRequestsAreBoundedAndReleased() throws Exception {
        var entered=new CountDownLatch(8);
        var release=new CountDownLatch(1);
        try (var pool=Executors.newVirtualThreadPerTaskExecutor()) {
            try {
                for (int i=0;i<8;i++) pool.submit(() -> board.read(BoardWorkers.Mode.serial,() -> {
                    entered.countDown();
                    try { release.await(); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
                    return 0;
                },() -> 1));
                assertTrue(entered.await(10,TimeUnit.SECONDS));
                assertThrows(Fault.class,() -> board.read(BoardWorkers.Mode.virtual,() -> 0,() -> 1));
            } finally {
                release.countDown();
            }
        }
        assertEquals(1,board.read(BoardWorkers.Mode.pool,() -> 0,() -> 1).totals());
    }
}
