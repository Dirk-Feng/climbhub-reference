package hub;

import java.time.*;
import java.util.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import static hub.Schedule.*;
import static hub.Fault.*;

@RestController
@RequestMapping("/api/public/shops")
@Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
class Explore {
    private final Venues venues;
    private final Commerce commerce;
    private final Timebox clock;
    private final Auth auth;
    Explore(Venues venues,Commerce commerce,Timebox clock,Auth auth) {
        this.venues=venues;this.commerce=commerce;this.clock=clock;this.auth=auth;
    }
    record Shop(long id,String name,String brand,String city,String address,double lat,double lng,
                List<String> facilities,String intro,String notice,double distanceKm,String status,String reason,
                List<String> hours,Integer minPrice,List<Map<String,Object>> products,List<WallView> walls) {}

    record Filter(String city,LocalDateTime at,LocalDateTime until,Double lat,Double lng,Double km,
                  String facility,Integer maxPrice,Boolean open,String sport) {}
    private double distance(Venues.Place s,Filter f) {
        double lat=f.lat==null?30.25:f.lat, lng=f.lng==null?120.16:f.lng;
        check(Math.abs(lat)<=90 && Math.abs(lng)<=180,"坐标不正确");
        double a=Math.pow(Math.sin(Math.toRadians(lat-s.lat())/2),2)
            +Math.cos(Math.toRadians(lat))*Math.cos(Math.toRadians(s.lat()))*Math.pow(Math.sin(Math.toRadians(lng-s.lng())/2),2);
        return 12742*Math.asin(Math.sqrt(Math.min(1,a)));
    }
    private List<Shop> search(Long id, Filter f) {
        var now=clock.now();
        var at=f.at==null?now:f.at;
        var end=f.until==null?at.plusNanos(1):f.until;
        check(end.isAfter(at) && !end.isAfter(at.plusDays(7)),"请提供 7 天内的有效时段");
        List<Shop> results=new ArrayList<>();
        for(var p:venues.places(id, f.city==null || f.city.isBlank()?null:f.city.strip())) {
            var facilities=p.facilities().isBlank()?List.<String>of():List.of(p.facilities().split(","));
            if (f.facility!=null && !f.facility.isBlank() && !facilities.containsAll(List.of(f.facility.split(",")))) continue;
            double distance=distance(p,f);
            if (f.km!=null && distance>f.km) continue;
            var schedule=venues.schedule(p.id());
            var plan=schedule.plan(at,end);
            if (Boolean.TRUE.equals(f.open) && !"OPEN".equals(plan.status())) continue;
            var walls=schedule.views(venues.walls(p.id()),at,end,now,plan);
            if (f.sport!=null && !f.sport.isBlank() && walls.stream()
                .noneMatch(w->w.sport().equals(f.sport) && w.status().equals("OPEN"))) continue;
            var products=commerce.products(p.id());
            Integer price=products.stream().filter(o->"SINGLE".equals(o.get("type")))
                .map(o->(Integer)o.get("price")).min(Integer::compare).orElse(null);
            if (f.maxPrice!=null && (price==null || price>f.maxPrice)) continue;
            results.add(new Shop(p.id(),p.name(),p.brand(),p.city(),p.address(),p.lat(),p.lng(),facilities,
                p.intro(),p.notice(),Math.round(distance*100)/100.0,plan.status(),plan.reason(),
                schedule.day(at.toLocalDate()).hours(),price,products,walls));
        }
        return results.stream().sorted(Comparator.comparingDouble(Shop::distanceKm)).limit(50).toList();
    }
    @GetMapping
    List<Shop> list(@ModelAttribute Filter filters) { return search(null,filters); }

    @GetMapping("/{id}")
    Shop one(@PathVariable long id,@RequestParam(required=false) LocalDateTime at,
             @RequestParam(required=false) LocalDateTime until) {
        return search(id,new Filter(null,at,until,null,null,null,null,null,null,null))
            .stream().findFirst().orElseThrow(()->new Fault(404,"未找到公开岩馆"));
    }
    @GetMapping("/{id}/calendar")
    List<Day> month(@PathVariable long id,@RequestParam String month) {
        auth.publicShop(id);
        var start=YearMonth.parse(month).atDay(1);
        var schedule=venues.schedule(id);
        return start.datesUntil(start.plusMonths(1)).map(schedule::day).toList();
    }
}
