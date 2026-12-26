package hub;

import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import static hub.Schedule.*;
import static hub.Fault.*;

@RestController
@Transactional
@RequestMapping("/api/manage/shops/{id}")
class Operations {
    private final Auth auth;
    private final JdbcClient db;
    private final Venues venues;
    private final Timebox clock;

    Operations(Auth auth,JdbcClient db,Venues venues,Timebox clock) {
        this.auth=auth; this.db=db; this.venues=venues; this.clock=clock;
    }
    @GetMapping("/schedule")
    Map<String,Object> schedule(@PathVariable long id) {
        auth.shop(id);
        var s=venues.schedule(id);
        var at=clock.now();
        var until=at.plusNanos(1);
        return Map.of("rules",s.rules(),"events",s.events,
            "walls",s.views(venues.walls(id),at,until,at,s.plan(at,until)));
    }
    record WallEdit(Long id,String name,String sport,String style) {}
    record EventEdit(Long wallId,LocalDateTime start,LocalDateTime end,String reason) {}
    record DateEdit(LocalDate date) {}

    private long inserted() { return db.sql("SELECT LAST_INSERT_ID()").query(Long.class).single(); }

    @PostMapping("/walls")
    Map<String,Long> wall(@PathVariable long id,@RequestBody WallEdit w) {
        auth.shop(id);
        check("抱石".equals(w.sport) || "难度".equals(w.sport),"请选择抱石或难度");
        String name=required(w.name,80),style=required(w.style,160);
        long wallId;
        if (w.id==null) {
            db.sql("INSERT INTO walls(shop_id,name,sport,style) VALUES(?,?,?,?)")
                .params(id,name,w.sport,style).update();
            wallId=inserted();
        } else {
            wallId=w.id;
            if (db.sql("UPDATE walls SET name=?,sport=?,style=? WHERE id=? AND shop_id=?")
                .params(name,w.sport,style,wallId,id).update()!=1) throw Auth.denied();
        }
        auth.audit("维护墙区","门店 #"+id+" 墙区 #"+wallId);
        return Map.of("id",wallId);
    }
    @PostMapping("/rules")
    Map<String,Boolean> set(@PathVariable long id,@RequestBody Rule r) {
        auth.shop(id);
        String key=r.key(),value=r.encode();
        db.sql("INSERT INTO schedule_rules VALUES(?,?,?) ON DUPLICATE KEY UPDATE hours=?")
            .params(id,key,value,value).update();
        auth.audit("营业安排","门店 #"+id+" "+key+" "+value);
        return Map.of("ok",true);
    }
    @PostMapping("/rules/remove")
    Map<String,Boolean> removeDate(@PathVariable long id,@RequestBody DateEdit d) {
        auth.shop(id);
        check(d.date!=null,"请选择日期");
        db.sql("DELETE FROM schedule_rules WHERE shop_id=? AND rule_key=?").params(id,d.date.toString()).update();
        auth.audit("撤销特殊日期","门店 #"+id+" "+d.date);
        return Map.of("ok",true);
    }
    @PostMapping("/events")
    Map<String,Long> event(@PathVariable long id,@RequestBody EventEdit e) {
        auth.shop(id);
        check(e.start!=null && e.end!=null && e.start.isBefore(e.end) && e.start.getNano()==0 && e.end.getNano()==0,
            "请填写有效起止时间，精确到秒");
        if (e.wallId!=null && venues.walls(id).stream().noneMatch(w->e.wallId==w.id())) throw Auth.denied();
        db.sql("INSERT INTO events(shop_id,wall_id,start_at,end_at,reason) VALUES(?,?,?,?,?)")
            .params(id,e.wallId,e.start,e.end,required(e.reason,160)).update();
        long eventId=inserted();
        auth.audit(e.wallId==null?"临时闭馆":"安排换线","门店 #"+id+" 排期 #"+eventId);
        return Map.of("id",eventId);
    }
    @PostMapping("/events/{event}/remove")
    Map<String,Boolean> remove(@PathVariable long id,@PathVariable long event) {
        auth.shop(id);
        if (db.sql("DELETE FROM events WHERE id=? AND shop_id=?").params(event,id).update()!=1)
            throw new Fault(404,"排期不存在");
        auth.audit("取消排期","门店 #"+id+" 排期 #"+event);
        return Map.of("ok",true);
    }
}
