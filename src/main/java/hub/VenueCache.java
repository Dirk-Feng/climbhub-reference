package hub;

import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.stream.Collectors;
import io.micrometer.core.instrument.MeterRegistry;
import org.redisson.Redisson;
import org.redisson.api.*;
import org.redisson.config.Config;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import tools.jackson.databind.json.JsonMapper;
import static hub.Schedule.*;
import static hub.Venues.*;

@Configuration
class RedisCoordination {
    @Bean(destroyMethod="shutdown")
    RedissonClient locks(@Value("${spring.data.redis.host}") String host,@Value("${spring.data.redis.port}") int port) {
        var cfg=new Config();
        cfg.setLazyInitialization(true).setNettyThreads(2).setThreads(2);
        cfg.useSingleServer().setAddress("redis://"+host+":"+port).setRetryAttempts(0)
           .setConnectionMinimumIdleSize(1).setConnectionPoolSize(6).setConnectTimeout(400).setTimeout(500);
        return Redisson.create(cfg);
    }
}

/** Cache inputs, never an authorization decision or a time-dependent OPEN verdict. */
@Service
class VenueCache {
    record Snapshot(List<Rule> rules,List<Event> changes,List<Wall> walls) {
        Schedule plan() { return new Schedule(rules,changes); }
    }
    private final StringRedisTemplate redis;
    private final RedissonClient locks;
    private final JsonMapper json;
    private final Venues venues;
    private final MeterRegistry meters;
    private final String namespace;
    private final boolean enabled;
    private volatile long retryAt;

    VenueCache(StringRedisTemplate redis,RedissonClient locks,JsonMapper json,Venues venues,MeterRegistry meters,
               @Value("${climb.cache.enabled:true}") boolean enabled,
               @Value("${climb.namespace:demo}") String namespace) {
        this.redis=redis;this.locks=locks;this.json=json;this.venues=venues;this.meters=meters;
        this.namespace="chref:"+namespace+":plan:v1:";this.enabled=enabled;
    }
    private Snapshot decode(String payload) {
        var s=Objects.requireNonNull(json.readValue(payload,Snapshot.class));
        return new Snapshot(List.copyOf(s.rules()),List.copyOf(s.changes()),List.copyOf(s.walls()));
    }
    private String key(Place p){ return namespace+p.id()+":"+p.scheduleVersion(); }
    private void count(String label,int n){ meters.counter("climb.cache","outcome",label).increment(n); }
    private void outage(){ retryAt=System.nanoTime()+TimeUnit.SECONDS.toNanos(2); }

    // Invalid and private IDs never enter Redis, lock creation or the dependent schedule queries.
    Map<Long,Snapshot> read(List<Place> places) {
        if (places.isEmpty()) return Map.of();
        if (!enabled || System.nanoTime()<retryAt) return fallback(places);
        var result=new HashMap<Long,Snapshot>();
        List<Place> missing=new ArrayList<>();
        try {
            var values=redis.opsForValue().multiGet(places.stream().map(this::key).toList());
            for (int i=0;i<places.size();i++) {
                Place p=places.get(i);
                String value=values.get(i);
                if (value==null) missing.add(p);
                else result.put(p.id(),decode(value));
            }
        } catch (RuntimeException ex) {outage();return fallback(places);}
        count("hit",result.size());
        if (missing.isEmpty()) return result;
        count("miss",missing.size());
        RLock held=null;
        try {
            // Single hot detail rebuilds coalesce across JVMs. A list does one batch, never N locks.
            if (missing.size()==1) {
                String k=key(missing.getFirst());
                var lock=locks.getLock(k+":fill");
                if (!lock.tryLock(150,3000,TimeUnit.MILLISECONDS)) return fallback(places);
                held=lock;
                String value=redis.opsForValue().get(k);
                if (value!=null) {
                    try { result.put(missing.getFirst().id(),decode(value)); }
                    catch (RuntimeException bad) { outage();return fallback(places); }
                    count("coalesced",1);
                    return result;
                }
            }
            var loaded=load(missing);
            result.putAll(loaded);
            redis.executePipelined((org.springframework.data.redis.core.RedisCallback<Object>) connection->{
                for (var p:missing) connection.stringCommands().setEx(
                    key(p).getBytes(java.nio.charset.StandardCharsets.UTF_8),
                    ThreadLocalRandom.current().nextLong(150,241),json.writeValueAsBytes(loaded.get(p.id())));
                return null;
            });
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt(); throw new Fault(503,"查询已取消");
        } catch (org.springframework.dao.DataAccessException | org.redisson.client.RedisException ex) {
            outage();
            if (result.size()!=places.size()) return fallback(places);
        } finally {
            if (held!=null) try { held.unlock(); } catch (RuntimeException ex) {outage();}
        }
        return result;
    }
    private Map<Long,Snapshot> fallback(List<Place> rows) {count("bypass",rows.size());return load(rows);}
    private Map<Long,Snapshot> load(List<Place> rows) {
        var ids=rows.stream().map(Place::id).toList();
        var rules=venues.rules(ids).stream().collect(Collectors.groupingBy(Hours::shopId,Collectors.mapping(Hours::decode,Collectors.toList())));
        var events=venues.changes(ids).stream().collect(Collectors.groupingBy(Change::shopId,Collectors.mapping(Change::event,Collectors.toList())));
        var walls=venues.areas(ids).stream().collect(Collectors.groupingBy(Area::shopId,Collectors.mapping(Area::wall,Collectors.toList())));
        meters.counter("climb.venue.queries").increment(3);
        var result=new HashMap<Long,Snapshot>();
        for (long id:ids) result.put(id,new Snapshot(rules.getOrDefault(id,List.of()),events.getOrDefault(id,List.of()),walls.getOrDefault(id,List.of())));
        return result;
    }
}
