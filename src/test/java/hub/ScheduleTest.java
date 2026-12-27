package hub;

import java.time.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static hub.Schedule.*;

class ScheduleTest {
    private final LocalDate d=LocalDate.of(2026,6,10);
    private final Rule overnight=new Rule(3,null,List.of("10:00-12:00","11:00-16:00","16:00-03:00"));
    private final Rule rest=new Rule(4,null,List.of());
    @Test void mergeBeforeCheckingCoverageAcrossMidnight() {
        var s=new Schedule(List.of(overnight,rest), List.of());
        assertEquals(List.of("10:00–24:00"),s.day(d).hours());
        assertEquals("OPEN",s.plan(d.atTime(10,0),d.plusDays(1).atTime(3,0)).status());
        assertEquals("CLOSED",s.plan(d.atTime(10,0),d.plusDays(1).atTime(3,0).plusNanos(1)).status());
    }
    @Test void specialDateDeletesCarryAndRegularDay() {
        var s=new Schedule(List.of(overnight,new Rule(null,d.plusDays(1),List.of())),List.of());
        assertEquals("CLOSED",s.day(d.plusDays(1)).status());
        assertTrue(s.day(d.plusDays(1)).special());
        assertThrows(Fault.class,()->new Rule(null,d,List.of("20:00-01:00")).encode());
    }
    @Test void partialClosureOnUnknownDayDoesNotMeanClosedAllDay() {
        var first=new Event(1,null,d.atStartOfDay(),d.atTime(12,0),"上午检修");
        var second=new Event(2,null,d.atTime(12,0),d.plusDays(1).atStartOfDay(),"下午检修");
        assertEquals("UNKNOWN",new Schedule(List.of(),List.of(first)).day(d).status());
        assertEquals("CLOSED",new Schedule(List.of(),List.of(first,second)).day(d).status());
    }
    @Test void noFutureResetClaim() {
        var future=new Event(1,1L,d.atTime(11,0),d.atTime(14,0),"排期");
        var s=new Schedule(List.of(overnight),List.of(future));
        var a=d.atTime(15,0);
        var b=a.plusHours(1);
        var walls=List.of(new Wall(1,"东侧","抱石","平衡"));
        var view=s.views(walls,a,b,d.atTime(10,0),s.plan(a,b)).getFirst();
        assertEquals("OPEN",view.status());
        assertNull(view.lastReset());
        assertEquals(future.end(),s.views(walls,a,b,d.atTime(14,0),s.plan(a,b)).getFirst().lastReset());
    }
    @Test void sixteenRangesPlusCarryAndDateOverride() {
        var day=d.plusDays(1);
        var slots=java.util.stream.IntStream.rangeClosed(4,19)
                .mapToObj(n->"%02d:00-%02d:30".formatted(n,n)).toList();
        var thursday=new Rule(4,null,slots);
        assertDoesNotThrow(thursday::encode);
        var tooMany=new ArrayList<>(slots);
        tooMany.add("20:00-20:30");
        assertThrows(Fault.class,()->new Rule(4,null,tooMany).encode());
        var hours=new Schedule(List.of(overnight,thursday),List.of()).day(day).hours();
        assertEquals(17,hours.size());
        assertEquals("00:00–03:00",hours.getFirst());
        var special=new Rule(null,day,slots);
        assertEquals(hours.subList(1,17),new Schedule(List.of(overnight,thursday,special),List.of()).day(day).hours());
    }
}
