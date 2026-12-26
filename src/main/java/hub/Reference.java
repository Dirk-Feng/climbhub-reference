package hub;

import java.time.*;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.dao.*;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

@SpringBootApplication
public class Reference {
    public static void main(String[] args) {
        SpringApplication.run(Reference.class, args);
    }
}

@Component
class Timebox {
    private final LocalDateTime fixed;
    Timebox(@Value("${demo.time}") String value) {
        fixed = "live".equals(value) ? null : LocalDateTime.parse(value);
    }
    LocalDateTime now() { return fixed == null ? LocalDateTime.now(ZoneId.of("Asia/Shanghai")) : fixed; }
    boolean fixed() { return fixed != null; }
}

class Fault extends RuntimeException {
    final int status;
    Fault(int status, String message) { super(message); this.status = status; }
    static void check(boolean ok, String message) { if (!ok) throw new Fault(400, message); }
    static String required(String value, int max) {
        check(value != null && !value.isBlank() && value.length() <= max, "请填写必填内容，最多 " + max + " 字");
        return value.strip();
    }
}

@RestControllerAdvice
class Errors {
    @ExceptionHandler(Fault.class)
    ResponseEntity<?> error(Fault e) { return ResponseEntity.status(e.status).body(Map.of("message",e.getMessage())); }
    @ExceptionHandler({HttpMessageNotReadableException.class,MethodArgumentTypeMismatchException.class,
        org.springframework.web.bind.MissingServletRequestParameterException.class,DateTimeException.class})
    ResponseEntity<?> bad() { return error(new Fault(400,"请检查请求字段与日期时间格式")); }
    @ExceptionHandler({DataIntegrityViolationException.class,ConcurrencyFailureException.class})
    ResponseEntity<?> conflict() { return error(new Fault(409,"记录重复或状态冲突，请刷新后重试")); }
}

@RestController
class Health {
    private final Timebox clock;
    private final JdbcClient db;
    Health(Timebox clock, JdbcClient db) { this.clock=clock; this.db=db; }
    @GetMapping("/api/public/clock")
    Map<String,Object> time() { return Map.of("now",clock.now(),"fixed",clock.fixed()); }
    @GetMapping("/api/health")
    Map<String,Object> health() { return Map.of("ok",db.sql("select 1").query(Integer.class).single()==1); }
}
