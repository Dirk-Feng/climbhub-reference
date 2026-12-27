package hub;

import java.time.*;
import java.util.*;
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

    record Shop(long id,String name,String brand,String city,String address,double lat,double lng,
                List<String> facilities,String intro,String notice,double distanceKm,String status,String reason,
                List<String> hours,Integer minPrice,List<Commerce.Item> products,List<WallView> walls) {}
    record Filter(String city,LocalDateTime at,LocalDateTime until,Double lat,Double lng,Double km,
                  String facility,Integer maxPrice,Boolean open,String sport,Integer page,Integer size) {}
    record Summary(long id,String name,String city,List<String> facilities,double distanceKm,
                   String status,List<String> hours,Integer minPrice,List<WallView> walls) {
        Summary(Shop s) {
            this(s.id(),s.name(),s.city(),s.facilities(),s.distanceKm(),s.status(),s.hours(),s.minPrice(),s.walls());
        }
    }

    @GetMapping
    List<?> list(@ModelAttribute Filter filters,@RequestParam(defaultValue="false") boolean compact) {
        var shops=discovery.search(null,filters,compact);
        return compact ? shops.stream().map(Summary::new).toList() : shops;
    }

    @GetMapping("/{id}")
    Object one(@PathVariable long id,@RequestParam(defaultValue="false") boolean compact,@RequestParam(required=false) LocalDateTime at,
             @RequestParam(required=false) LocalDateTime until,@RequestParam(required=false) Double lat,
             @RequestParam(required=false) Double lng) {
        var shop=discovery.search(id,new Filter(null,at,until,lat,lng,null,null,null,null,null,1,1),compact)
            .stream().findFirst().orElseThrow(()->new Fault(404,"未找到公开岩馆"));
        return compact ? new Summary(shop) : shop;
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
    List<Shop> search(Long id,Filter f,boolean compact) {
        var now=clock.now();
        var at=f.at()==null?now:f.at();
        var end=f.until()==null?at.plusNanos(1):f.until();
        check(end.isAfter(at) && !end.isAfter(at.plusDays(7)),"请提供 7 天内的有效时段");
        int size=f.size()==null?50:f.size(), page=f.page()==null?1:f.page();
        check(size>0 && size<=100 && page>0,"每页 1–100 条，页码从 1 开始");
        double lat=f.lat()==null?30.25:f.lat(), lng=f.lng()==null?120.16:f.lng();
        check(Math.abs(lat)<=90 && Math.abs(lng)<=180 && (f.km()==null || f.km()>=0 && Double.isFinite(f.km())),"坐标或距离不正确");
        String city=f.city()==null || f.city().isBlank()?null:f.city().strip();
        List<String> tags=f.facility()==null || f.facility().isBlank()?List.of():List.of(f.facility().split(","));
        check(tags.size()<=20,"最多 20 种设施");
        boolean sport=f.sport()!=null && !f.sport().isBlank();
        boolean temporal=Boolean.TRUE.equals(f.open()) || sport;
        // Apply LIMIT/OFFSET directly for SQL-only filters. For dynamic time windows scan ordered
        // batches and count only matches, so rejecting shops cannot leave a hole in the next page.
        long skip=(long)(page-1)*size;
        long offset=temporal?0:skip;
        if (!temporal) skip=0;
        int batch=temporal?100:size;
        List<Shop> out=new ArrayList<>();
        while (out.size()<size) {
            var rows=venues.places(id,city,lat,lng,tags,f.maxPrice(),f.km(),batch,offset);
            if(rows.isEmpty()) break;
            var inputs=cache.read(rows);
            var ids=rows.stream().map(Venues.Place::id).toList();
            // Both paths share one published-shop snapshot. Do not even load the scopes on a quote.
            Map<Long,List<Commerce.Item>> items=compact?Map.of():commerce.productsBatch(ids);
            Map<Long,Integer> prices=new HashMap<>();
            if(compact) for(var price:venues.prices(ids)) prices.put(price.shopId(),price.price());
            for(var p:rows) {
                var snapshot=inputs.get(p.id());
                var schedule=snapshot.plan();
                var plan=schedule.plan(at,end);
                if (temporal && !"OPEN".equals(plan.status())) continue;
                var walls=schedule.views(snapshot.walls(),at,end,now,plan);
                if (sport && walls.stream().noneMatch(w->w.sport().equals(f.sport()) && w.status().equals("OPEN"))) continue;
                if (skip>0) {skip--;continue;}
                var products=items.getOrDefault(p.id(),List.of());
                var facilities=p.facilities().isBlank()?List.<String>of():List.of(p.facilities().split(","));
                out.add(new Shop(p.id(),p.name(),p.brand(),p.city(),p.address(),p.lat(),p.lng(),facilities,p.intro(),p.notice(),
                    Math.round(p.km()*100)/100.0,plan.status(),plan.reason(),schedule.day(at.toLocalDate()).hours(),
                    compact?prices.get(p.id()):Commerce.minPrice(products),products,walls));
                if (out.size()==size) break;
            }
            if(rows.size()<batch) break;
            offset+=batch;
        }
        return out;
    }
    List<Day> month(long id,LocalDate start) {
        auth.publicShop(id);
        var schedule=venues.schedule(id);
        return start.datesUntil(start.plusMonths(1)).map(schedule::day).toList();
    }
}
