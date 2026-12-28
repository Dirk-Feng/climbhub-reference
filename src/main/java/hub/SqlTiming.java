package hub;

import io.micrometer.core.instrument.MeterRegistry;
import java.util.concurrent.TimeUnit;
import org.apache.ibatis.executor.Executor;
import org.apache.ibatis.mapping.MappedStatement;
import org.apache.ibatis.plugin.*;
import org.apache.ibatis.session.ResultHandler;
import org.apache.ibatis.session.RowBounds;
import org.springframework.stereotype.Component;

/** MyBatis statement including mapping. No SQL text, parameters or per-user labels. */
@Component
@Intercepts({
    @Signature(type=Executor.class,method="query",
        args={MappedStatement.class,Object.class,RowBounds.class,ResultHandler.class}),
    @Signature(type=Executor.class,method="update",args={MappedStatement.class,Object.class})
})
final class SqlTiming implements Interceptor {
    private final MeterRegistry meters;

    SqlTiming(MeterRegistry meters) { this.meters=meters; }

    @Override public Object intercept(Invocation invocation) throws Throwable {
        long start=System.nanoTime();
        try (var timing=Diagnostics.stage("sql")) {
            return invocation.proceed();
        } finally {
            var statement=(MappedStatement)invocation.getArgs()[0];
            meters.timer("climb.mybatis","operation",statement.getSqlCommandType().name())
                .record(System.nanoTime()-start,TimeUnit.NANOSECONDS);
        }
    }
}
