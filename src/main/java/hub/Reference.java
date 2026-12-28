package hub;

import java.time.*;
import java.util.Map;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.dao.*;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.slf4j.MDC;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

@SpringBootApplication(exclude=org.springframework.boot.security.autoconfigure.UserDetailsServiceAutoConfiguration.class)
@EnableScheduling
public class Reference {
    public static void main(String[] args) {
        SpringApplication.run(Reference.class, args);
    }
}

@RestControllerAdvice
class Errors {
    @ExceptionHandler(Fault.class)
    ResponseEntity<?> error(Fault e) { return ResponseEntity.status(e.status).body(Map.of("message",e.getMessage(),"traceId",String.valueOf(MDC.get("traceId")))); }
    @ExceptionHandler({HttpMessageNotReadableException.class,MethodArgumentTypeMismatchException.class,
        org.springframework.web.bind.MissingServletRequestParameterException.class,DateTimeException.class,org.springframework.validation.BindException.class})
    ResponseEntity<?> bad() { return error(new Fault(400,"请检查请求字段与日期时间格式")); }
    @ExceptionHandler({ConcurrencyFailureException.class,org.springframework.jdbc.CannotGetJdbcConnectionException.class,
        org.springframework.transaction.CannotCreateTransactionException.class,java.sql.SQLTransientConnectionException.class})
    ResponseEntity<?> busy() {
        return error(new Fault(503,"系统繁忙，操作尚未确认。请先查询结果，支付或核销请使用原编号重试"));
    }
    @ExceptionHandler(DataIntegrityViolationException.class)
    ResponseEntity<?> conflict() { return error(new Fault(409,"记录重复或状态冲突，请刷新后重试")); }
}

@RestController
class Health {
    private final Timebox clock;
    private final JdbcClient db;
    Health(Timebox clock, JdbcClient db) { this.clock=clock; this.db=db; }
    @GetMapping("/api/public/clock")
    Map<String,Object> time() { return Map.of("now",clock.now(),"fixed",clock.fixed()); }
    // A slow database is shared by both JVMs. Use readiness for startup and diagnostics only.
    @GetMapping("/api/live")
    Map<String,Boolean> live() { return Map.of("ok",true); }
    @GetMapping("/api/health")
    Map<String,Object> health() { return Map.of("ok",db.sql("select 1").query(Integer.class).single()==1); }
}
