package hub.security;

import hub.Actor;
import hub.Diagnostics;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import java.io.IOException;
import java.util.*;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import org.springframework.jdbc.CannotGetJdbcConnectionException;
import org.slf4j.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.*;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.AnonymousAuthenticationFilter;
import org.springframework.web.filter.OncePerRequestFilter;
import org.springframework.web.servlet.HandlerMapping;

@Configuration
class AccessPolicy {
    private static final Logger LOG=LoggerFactory.getLogger(AccessPolicy.class);
    @Bean
    SecurityFilterChain policy(HttpSecurity http,SessionDirectory sessions,MeterRegistry meters,@Value("${server.port}") String instance,
                               @Value("${climb.lab:false}") boolean lab) {
        // Bearer only. No browser credential cookies, form login, saved requests or generated user.
        return http.csrf(c->c.disable()).requestCache(c->c.disable()).logout(c->c.disable())
            .sessionManagement(s->s.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
            .addFilterBefore(new BearerFilter(sessions,instance,meters,10,8000,lab),AnonymousAuthenticationFilter.class)
            .authorizeHttpRequests(a->a
                .dispatcherTypeMatchers(DispatcherType.ERROR).permitAll()
                .requestMatchers("/api/public/**","/api/health","/api/live","/api/login","/api/chat","/api/chat/**",
                    "/api/guide/cards","/api/guide/benefits","/api/shops/*/products","/api/shops/*/reviews","/actuator/health").permitAll()
                .requestMatchers("/api/me","/api/logout","/api/password").authenticated()
                .requestMatchers("/api/accounts/*/reset").hasAnyRole("PLATFORM","OWNER")
                .requestMatchers("/api/platform/**","/actuator/prometheus").hasRole("PLATFORM")
                .requestMatchers("/api/manage/**","/api/merchant/**").hasAnyRole("SHOP","OWNER")
                .requestMatchers("/api/wallet","/api/pay","/api/reviews","/api/orders/**","/api/campaigns/**",
                    "/api/guide/preferences","/api/notifications/**").hasRole("USER")
                .anyRequest().denyAll())
            .exceptionHandling(e->e.authenticationEntryPoint((req,res,x)->reject(res,401,"登录已失效，请重新登录"))
                .accessDeniedHandler((req,res,x)->reject(res,403,"权限不足或需要先更换临时密码")))
            .build();
    }

    static void reject(HttpServletResponse response,int status,String reason) throws IOException {
        response.setStatus(status);
        response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write("{\"message\":\""+reason+"\",\"traceId\":\""+MDC.get("traceId")+"\"}");
    }

    static final class BearerFilter extends OncePerRequestFilter {
        private final SessionDirectory sessions;
        private final String instance;
        private final MeterRegistry meters;
        private final Semaphore purchases;
        private final long waitMillis;
        private final boolean lab;

        BearerFilter(SessionDirectory sessions,String instance,MeterRegistry meters) {
            // Leave headroom in the 16-connection pool for other endpoints, replay and relay.
            this(sessions,instance,meters,10,8000);
        }

        BearerFilter(SessionDirectory sessions,String instance,MeterRegistry meters,int capacity,long waitMillis) {
            this(sessions,instance,meters,capacity,waitMillis,false);
        }

        BearerFilter(SessionDirectory sessions,String instance,MeterRegistry meters,int capacity,long waitMillis,boolean lab) {
            this.lab=lab;
            this.sessions=sessions;
            this.instance=instance;
            this.meters=meters;
            this.purchases=new Semaphore(capacity,true);
            this.waitMillis=waitMillis;
        }

        private void route(HttpServletRequest req,HttpServletResponse res,FilterChain chain)
                throws IOException,ServletException {
            boolean purchase="POST".equals(req.getMethod()) && req.getRequestURI().matches("/api/campaigns/[0-9]+/buy");
            if (purchase) {
                long start=System.nanoTime();
                try (var timing=Diagnostics.stage("entry")) {
                    if (!purchases.tryAcquire(waitMillis,TimeUnit.MILLISECONDS)) {
                        meters.counter("climb.purchase.busy","stage","entry").increment();
                        reject(res,429,"抢购繁忙，请保留编号稍后重试");
                        return;
                    }
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    reject(res,503,"请求被中断，请用原编号核对订单");
                    return;
                } finally {
                    meters.timer("climb.purchase.entry.wait").record(System.nanoTime()-start,TimeUnit.NANOSECONDS);
                }
            }
            try {
                String header=req.getHeader("Authorization");
                if (header!=null && header.startsWith("Bearer ")
                        && !Set.of("/api/guide/cards","/api/guide/benefits","/api/live").contains(req.getRequestURI())) {
                    try (var timing=Diagnostics.stage("auth")) {
                        sessions.find(header.substring(7),null).ifPresent(this::authenticate);
                    } catch (CannotGetJdbcConnectionException busy) {
                        meters.counter("climb.http.auth.busy").increment();
                        reject(res,503,"身份核对暂不可用，请保留原编号稍后重试");
                        return;
                    }
                }
                chain.doFilter(req,res);
            } finally {
                if (purchase) purchases.release();
            }
        }

        @Override protected void doFilterInternal(HttpServletRequest req,HttpServletResponse res,FilterChain chain)
                throws IOException,ServletException {
            String trace=UUID.randomUUID().toString();
            res.setHeader("X-Request-Id",trace);
            res.setHeader("X-Instance",instance);
            long start=System.nanoTime();
            try (var ignored=MDC.putCloseable("traceId",trace);
                 var sample=lab ? Diagnostics.open(req.getHeader("X-Lab-Id"),instance) : Diagnostics.Scope.NONE) {
                try {
                    route(req,res,chain);
                } catch (ServletException | RuntimeException | IOException e) {
                    meters.counter("climb.http","outcome","error").increment();
                    throw e;
                }
                int status = res.getStatus();
                meters.counter("climb.http","outcome",status>=500 ? "error" : status>=400 ? "rejected" : "ok").increment();
                boolean write = req.getMethod().equals("POST");
                if (write && req.getRequestURI().matches("/api/(pay|campaigns/[0-9]+/buy|merchant/[0-9]+/(verify|verify/cancel|reverse))")) {
                    String action = req.getRequestURI().substring(req.getRequestURI().lastIndexOf('/')+1);
                    meters.counter("climb.actions","action",action,"outcome",status>=500 ? "error" : status>=400 ? "rejected" : "ok").increment();
                }
                // Keep an independent request id, accepting only a bounded correlation hint for read-only calls.
                String parent = req.getHeader("X-Request-Id");
                Object pattern=req.getAttribute(HandlerMapping.BEST_MATCHING_PATTERN_ATTRIBUTE);
                String route=pattern==null ? "denied" : pattern.toString();
                double elapsed=(System.nanoTime()-start)/1e6;
                if (!write && parent!=null && parent.matches("[a-fA-F0-9-]{36}")) {
                    // 子请求未读到首部时无法知道服务端 traceId。仅用受限的关联号匹配这一次读取。
                    String readId=req.getHeader("X-Guide-Read-Id");
                    LOG.atInfo().addKeyValue("parentTrace",parent).addKeyValue("instance",instance)
                        .addKeyValue("readId",readId!=null && readId.matches("[a-f0-9]{32}") ? readId : "")
                        .addKeyValue("route",route).addKeyValue("ms",elapsed)
                        .addKeyValue("status",status).log("linked-read");
                }
                if (write || status>=400) {
                    LOG.atInfo().addKeyValue("instance",instance).addKeyValue("status",res.getStatus())
                       .addKeyValue("route",route)
                       .addKeyValue("ms",elapsed).log("http");
                }
            }
        }
        private void authenticate(Actor a) {
            var roles=List.of(new SimpleGrantedAuthority(a.mustChange()?"ROLE_TEMP":"ROLE_"+a.role()));
            var context=SecurityContextHolder.createEmptyContext();
            context.setAuthentication(UsernamePasswordAuthenticationToken.authenticated(a,null,roles));
            SecurityContextHolder.setContext(context);
        }
    }
}
