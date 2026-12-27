package hub;

import com.fasterxml.jackson.annotation.JsonUnwrapped;
import jakarta.servlet.http.HttpServletRequest;
import java.time.*;
import java.util.*;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.stereotype.Service;
import static hub.Schedule.*;
import static hub.Fault.*;
import static hub.Explore.*;

@RestController
@RequestMapping("/api/public/shops")
class Explore {
    private final Discovery discovery;
    Explore(Discovery discovery) { this.discovery=discovery; }

    record Summary(long id,String name,String brand,String city,String address,double lat,double lng,
                   List<String> facilities,double distanceKm,String status,String reason,
                   List<String> hours,Integer minPrice,List<WallView> walls) {}
    record Shop(@JsonUnwrapped Summary summary,String intro,String notice,List<Commerce.Item> products) {}
    record Page(List<Summary> items,boolean hasMore) {}
    record Filter(String city,LocalDateTime at,LocalDateTime until,Double lat,Double lng,Double km,
                  String facility,Integer maxPrice,Boolean open,String sport,Integer page,Integer size) {}
    record Visit(LocalDateTime at,LocalDateTime until,Double lat,Double lng) {
        Filter filter() { return new Filter(null,at,until,lat,lng,null,null,null,null,null,1,1); }
    }

    record Compact(long id,String name,String city,List<String> facilities,double distanceKm,
                   String status,List<String> hours,Integer minPrice,List<WallView> walls) {
        Compact(Summary s) {
            this(s.id(),s.name(),s.city(),s.facilities(),s.distanceKm(),s.status(),s.hours(),s.minPrice(),s.walls());
        }
    }
    record Projection(boolean summary,boolean compact) {
        Projection {
            check(!summary || !compact,"只能选择一种摘要");
        }
    }

    @GetMapping
    ResponseEntity<List<?>> list(@ModelAttribute Filter filters, HttpServletRequest request,
                                 @RequestParam(defaultValue="false") boolean summary,
                                 @RequestParam(defaultValue="false") boolean compact) {
        var projection=new Projection(summary,compact);
        var deadline=GuideReadDeadline.from(request);
        deadline.check();
        Page page=discovery.search(filters,deadline);
        List<?> items=projection.compact()?page.items().stream().map(Compact::new).toList():page.items();
        return ResponseEntity.ok().header("X-Has-More",Boolean.toString(page.hasMore())).body(items);
    }

    @GetMapping("/{id}")
    Object one(@PathVariable long id,@ModelAttribute Visit visit,HttpServletRequest request,
               @RequestParam(defaultValue="false") boolean summary,
               @RequestParam(defaultValue="false") boolean compact) {
        var projection=new Projection(summary,compact);
        if (!projection.summary() && !projection.compact()) return discovery.detail(id,visit);
        var deadline=GuideReadDeadline.from(request);
        deadline.check();
        var result=discovery.confirm(id,visit,deadline);
        return projection.compact()?new Compact(result):result;
    }
    @GetMapping("/{id}/calendar")
    List<Day> month(@PathVariable long id,@RequestParam String month) {
        return discovery.month(id,YearMonth.parse(month).atDay(1));
    }
}

@Service
@Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
class Discovery {
    private final Venues venues;
    private final Commerce commerce;
    private final VenueCache cache;
    private final Timebox clock;
    private final Auth auth;
    Discovery(Venues venues,Commerce commerce,VenueCache cache,Timebox clock,Auth auth) {
        this.venues=venues;this.commerce=commerce;this.cache=cache;this.clock=clock;this.auth=auth;
    }

    private record Match(Venues.Place place,Summary summary) {}
    Page search(Filter f,GuideReadDeadline deadline) {
        int size=f.size()==null?50:f.size();
        check(size>0 && size<=100,"每页 1–100 条");
        var matches=find(null,f,size,false,deadline);
        return new Page(matches.stream().limit(size).map(Match::summary).toList(),matches.size()>size);
    }
    Summary confirm(long id,Visit visit,GuideReadDeadline deadline) {
        return match(id,visit,false,deadline).summary();
    }
    Shop detail(long id,Visit visit) {
        var match=match(id,visit,true,GuideReadDeadline.NONE);
        var products=commerce.productsBatch(List.of(id)).getOrDefault(id,List.of());
        return new Shop(match.summary(),match.place().intro(),match.place().notice(),products);
    }
    private Match match(long id,Visit visit,boolean detail,GuideReadDeadline deadline) {
        return find(id,visit.filter(),1,detail,deadline).stream().findFirst().orElseThrow(()->new Fault(404,"未找到公开岩馆"));
    }

    private List<Match> find(Long id,Filter f,int size,boolean detail,GuideReadDeadline deadline) {
        var now=clock.now();
        var at=f.at()==null?now:f.at();
        var end=f.until()==null?at.plusNanos(1):f.until();
        check(end.isAfter(at) && !end.isAfter(at.plusDays(7)),"请提供 7 天内的有效时段");
        int page=f.page()==null?1:f.page();
        check(page>0,"页码从 1 开始");
        double lat=f.lat()==null?30.25:f.lat(), lng=f.lng()==null?120.16:f.lng();
        check(Math.abs(lat)<=90 && Math.abs(lng)<=180 && (f.km()==null || f.km()>=0 && Double.isFinite(f.km())),"坐标或距离不正确");
        String city=f.city()==null || f.city().isBlank()?null:City.canonical(f.city());
        List<String> tags=f.facility()==null || f.facility().isBlank()?List.of():List.of(f.facility().split(","));
        check(tags.size()<=20,"最多 20 种设施");
        boolean sport=f.sport()!=null && !f.sport().isBlank();
        boolean temporal=Boolean.TRUE.equals(f.open()) || sport;
        // Look ahead by one *match*, not one database row. The next page still advances by size.
        long skip=(long)(page-1)*size;
        long offset=temporal?0:skip;
        if (!temporal) skip=0;
        int target=id==null?size+1:1;
        int batch=temporal?100:target;
        List<Match> out=new ArrayList<>();
        while (out.size()<target) {
            // 等待数据库连接或上一批查询期间可能已超时。避免继续取下一批、读缓存和计算排班。
            deadline.check();
            var rows=venues.places(id,city,lat,lng,tags,f.maxPrice(),f.km(),batch,offset,detail);
            deadline.check();
            if(rows.isEmpty()) break;
            var inputs=cache.read(rows);
            for(var p:rows) {
                deadline.check();
                var snapshot=inputs.get(p.id());
                var schedule=snapshot.plan();
                var plan=schedule.plan(at,end);
                if (temporal && !"OPEN".equals(plan.status())) continue;
                var walls=schedule.views(snapshot.walls(),at,end,now,plan);
                if (sport && walls.stream().noneMatch(w->w.sport().equals(f.sport()) && w.status().equals("OPEN"))) continue;
                if (skip>0) {skip--;continue;}
                var facilities=p.facilities().isBlank()?List.<String>of():List.of(p.facilities().split(","));
                out.add(new Match(p,new Summary(p.id(),p.name(),p.brand(),p.city(),p.address(),p.lat(),p.lng(),facilities,
                    Math.round(p.km()*100)/100.0,plan.status(),plan.reason(),schedule.day(at.toLocalDate()).hours(),
                    p.minPrice(),walls)));
                if (out.size()==target) break;
            }
            if(rows.size()<batch) break;
            offset+=batch;
        }
        deadline.check();
        return out;
    }
    List<Day> month(long id,LocalDate start) {
        auth.publicShop(id);
        var schedule=venues.schedule(id);
        return start.datesUntil(start.plusMonths(1)).map(schedule::day).toList();
    }
}
