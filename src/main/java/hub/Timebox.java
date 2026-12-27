package hub;

import java.time.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class Timebox {
    private final LocalDateTime fixed;
    Timebox(@Value("${demo.time}") String value) {
        fixed = "live".equals(value) ? null : LocalDateTime.parse(value);
    }
    public LocalDateTime now() { return fixed == null ? LocalDateTime.now(ZoneId.of("Asia/Shanghai")) : fixed; }
    public boolean fixed() { return fixed != null; }
}
