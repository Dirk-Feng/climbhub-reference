package hub;

import java.time.*;
import java.util.*;
import static hub.Fault.*;

/** Natural days are evaluated independently, so a date override also erases incoming spill. */
class Schedule {
    record Rule(Integer day,LocalDate date,List<String> hours) {
        String key() {
            check((day==null)!=(date==null) && (day==null || (day>=1 && day<=7)),"请选择星期或特殊日期");
            return day!=null ? day.toString() : date.toString();
        }
        String encode() {
            check(hours!=null && hours.size()<=16,"每天最多 16 段");
            for(String h : hours) {
                check(h!=null && h.matches("(?:[01]\\d|2[0-3]):[0-5]\\d-(?:(?:[01]\\d|2[0-3]):[0-5]\\d|24:00)"),"时段需为 HH:mm-HH:mm");
                int a=minute(h.substring(0,5)), b=minute(h.substring(6));
                check(a!=b && (date==null || a<b),"起止时间不可相等，特殊日期只限当天");
            }
            return String.join(",",hours);
        }
    }
    record Event(long id,Long wallId,LocalDateTime start,LocalDateTime end,String reason) {
        boolean affects(LocalDateTime a,LocalDateTime b) { return start.isBefore(b) && end.isAfter(a); }
    }
    record Wall(long id,String name,String sport,String style) {}
    record WallView(long id,String name,String sport,String style,String status,String reason,LocalDateTime lastReset) {}
    record Day(LocalDate date,List<String> hours,String status,boolean special,List<Event> events) {}
    record Span(int lo,int hi) {
        String display() { return hhmm(lo)+"–"+hhmm(hi); }
        private static String hhmm(int n) { return "%02d:%02d".formatted(n/60,n%60); }
    }
    record Plan(String status,String reason) {}
    private final Map<String,Rule> rules=new LinkedHashMap<>();
    final List<Event> events;

    Schedule(List<Rule> loaded,List<Event> events) {
        loaded.forEach(r->rules.put(r.key(),r));
        this.events=events;
    }
    Collection<Rule> rules() { return rules.values(); }
    private static int minute(String time) {
        return Integer.parseInt(time.substring(0,2))*60+Integer.parseInt(time.substring(3));
    }
    private Rule rule(LocalDate d) {
        return rules.getOrDefault(d.toString(),rules.get(""+d.getDayOfWeek().getValue()));
    }
    private void append(List<Span> spans,Rule r,boolean carry) {
        if (r==null) return;
        for (String h:r.hours) {
            int a=minute(h.substring(0,5)), b=minute(h.substring(6));
            if (!carry) spans.add(new Span(a,b<a ? 1440:b));
            else if (b<a && b>0) spans.add(new Span(0,b));
        }
    }
    List<Span> spans(LocalDate date) {
        Rule today=rule(date);
        var spans=new ArrayList<Span>();
        append(spans,today,false);
        if (today==null || today.date==null) append(spans,rule(date.minusDays(1)),true);
        spans.sort(Comparator.comparingInt(Span::lo));
        var merged=new ArrayList<Span>();
        for (var s:spans) {
            if (merged.isEmpty() || s.lo>merged.getLast().hi) merged.add(s);
            else {
                var prev=merged.removeLast();
                merged.add(new Span(prev.lo,Math.max(prev.hi,s.hi)));
            }
        }
        return merged;
    }
    Plan plan(LocalDateTime at,LocalDateTime until) {
        for (var e:events)
            if (e.wallId==null && e.affects(at,until)) return new Plan("CLOSED","临时闭馆 · "+e.reason);
        boolean unknown=false;
        for (var t=at.toLocalDate().atStartOfDay(); t.isBefore(until); t=t.plusDays(1)) {
            LocalDateTime a=t.isBefore(at)?at:t;
            LocalDateTime b=t.plusDays(1).isAfter(until)?until:t.plusDays(1);
            boolean covered=false;
            for (Span s:spans(t.toLocalDate()))
                if (!t.plusMinutes(s.lo).isAfter(a) && !t.plusMinutes(s.hi).isBefore(b)) covered=true;
            if (!covered) {
                if (rule(t.toLocalDate())==null) unknown=true;
                else return new Plan("CLOSED","不在计划营业时段内");
            }
        }
        return unknown ? new Plan("UNKNOWN","营业资料不足") : new Plan("OPEN","计划开放，未现场确认");
    }
    List<WallView> views(List<Wall> walls,LocalDateTime at,LocalDateTime until,LocalDateTime now,Plan plan) {
        return walls.stream().map(w->{
            LocalDateTime last=null;
            Plan wall=plan;
            for (var e:events) {
                if (e.wallId==null || e.wallId!=w.id) continue;
                if (e.affects(at,until) && !plan.status.equals("CLOSED")) wall=new Plan("RESET","换线 · "+e.reason);
                if (!e.end.isAfter(now) && !e.end.isAfter(at) && (last==null || e.end.isAfter(last))) last=e.end;
            }
            return new WallView(w.id,w.name,w.sport,w.style,wall.status,wall.reason,last);
        }).toList();
    }
    Day day(LocalDate d) {
        var start=d.atStartOfDay();
        var eventsToday=events.stream().filter(e->e.affects(start,start.plusDays(1))).toList();
        var ranges=spans(d);
        var closures=eventsToday.stream().filter(e->e.wallId==null)
            .sorted(Comparator.comparing(Event::start)).toList();
        boolean known=rule(d)!=null;
        boolean available=ranges.stream().anyMatch(s->hasGap(start.plusMinutes(s.lo),start.plusMinutes(s.hi),closures));
        String state=available ? "OPEN" : !known && hasGap(start,start.plusDays(1),closures) ? "UNKNOWN" : "CLOSED";
        return new Day(d,ranges.stream().map(Span::display).toList(),state,special(d),eventsToday);
    }
    private boolean special(LocalDate d) { return rules.containsKey(d.toString()); }
    private boolean hasGap(LocalDateTime cursor,LocalDateTime end,List<Event> closures) {
        for (var e:closures) {
            if (cursor.isBefore(e.start)) break;
            if (e.end.isAfter(cursor)) cursor=e.end;
        }
        return cursor.isBefore(end);
    }
}
