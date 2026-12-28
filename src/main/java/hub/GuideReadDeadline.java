package hub;

import jakarta.servlet.http.HttpServletRequest;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

/**
 * 只读调用方可主动缩短本次工作。请求头不代表身份，不能提供授权、延长时限、
 * 改变数据可见性或取消其他请求。仅在显式接入的 GET 上启用，不设置线程状态。
 */
final class GuideReadDeadline {
    static final GuideReadDeadline NONE = new GuideReadDeadline(0);
    private static final Pattern TRACE = Pattern.compile("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}");
    private static final Pattern READ = Pattern.compile("[0-9a-f]{32}");
    private static final Pattern MILLIS = Pattern.compile("[0-9]{13}");

    private final long untilNanos;

    private GuideReadDeadline(long untilNanos) {
        this.untilNanos = untilNanos;
    }

    static GuideReadDeadline from(HttpServletRequest request) {
        String until = request.getHeader("X-Guide-Read-Until-Ms");
        if (until == null || !"GET".equals(request.getMethod()) || !MILLIS.matcher(until).matches()) return NONE;
        String parent = request.getHeader("X-Request-Id");
        String read = request.getHeader("X-Guide-Read-Id");
        if (parent == null || !TRACE.matcher(parent).matches() || read == null || !READ.matcher(read).matches())
            return NONE;

        // 三个进程同机，入站后只看单调时钟。忽略超出单次读取上限的提示。
        long now = System.nanoTime();
        long remaining = Long.parseLong(until) - System.currentTimeMillis();
        if (remaining > 2000) return NONE;
        return new GuideReadDeadline(now + TimeUnit.MILLISECONDS.toNanos(Math.max(0, remaining)));
    }

    void check() {
        if (this != NONE && untilNanos - System.nanoTime() <= 0)
            throw new Fault(408, "本次读取已超时，请重新查询");
    }
}
