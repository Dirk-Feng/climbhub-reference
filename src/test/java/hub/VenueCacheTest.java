package hub;

import java.util.Collections;
import java.util.List;
import java.util.concurrent.TimeUnit;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import org.redisson.api.*;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import tools.jackson.databind.json.JsonMapper;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class VenueCacheTest {
    private final Venues venues = mock(Venues.class);
    private final RLock lock = mock(RLock.class);
    private final StringRedisTemplate redis = mock(StringRedisTemplate.class);
    @SuppressWarnings("unchecked")
    private final ValueOperations<String,String> values = mock(ValueOperations.class);
    private final Venues.Place place = new Venues.Place(1,"甲","A","杭州","街",0,0,"","","",3,0,null);
    private final String key = "chref:test:plan:v1:1:3";
    private final VenueCache cache;

    VenueCacheTest() {
        var locks = mock(RedissonClient.class);
        when(locks.getLock(key+":fill")).thenReturn(lock);
        when(redis.opsForValue()).thenReturn(values);
        when(values.multiGet(List.of(key))).thenReturn(Collections.singletonList(null));
        cache = new VenueCache(redis,locks,JsonMapper.builder().build(),venues,new SimpleMeterRegistry(),true,"test");
    }

    @Test void anotherNodeFilledTheKeyAsTheLockTimedOut() throws Exception {
        when(lock.tryLock(150,3000,TimeUnit.MILLISECONDS)).thenReturn(false);
        when(values.get(key)).thenReturn("""
            {"rules":[],"changes":[],"walls":[{"id":7,"name":"阳面","sport":"抱石","style":"平衡"}]}
            """);
        var snapshot = cache.read(List.of(place)).get(1L);
        assertEquals("阳面",snapshot.walls().getFirst().name());
        assertThrows(UnsupportedOperationException.class, () -> snapshot.walls().clear());
        verifyNoInteractions(venues);
        verify(lock,never()).unlock();
    }

    @Test void failedLeaderReleasesTheSlotForAnIndependentRetry() throws Exception {
        when(lock.tryLock(150,3000,TimeUnit.MILLISECONDS)).thenReturn(true);
        when(venues.rules(List.of(1L))).thenThrow(new IllegalStateException("read failed")).thenReturn(List.of());
        assertThrows(IllegalStateException.class, () -> cache.read(List.of(place)));
        assertTrue(cache.read(List.of(place)).get(1L).walls().isEmpty());
        verify(lock,times(2)).unlock();
        verify(venues,times(2)).rules(List.of(1L));
    }
}
