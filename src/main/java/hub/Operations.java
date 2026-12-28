package hub;

import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import static hub.Schedule.*;
import static hub.Fault.*;

@org.springframework.stereotype.Service
@Transactional
class Operations {
    private final Auth auth;
    private final JdbcClient db;
    private final Venues venues;
    private final Timebox clock;

    Operations(Auth auth,JdbcClient db,Venues venues,Timebox clock) {
        this.auth=auth; this.db=db; this.venues=venues; this.clock=clock;
    }
    record ScheduleView(long version,Collection<Rule> rules,List<Event> events,List<WallView> walls) {}

    // Version, hours, changes and walls must describe a single committed snapshot.
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    ScheduleView schedule(long id) {
        auth.shop(id);
        long version=db.sql("SELECT schedule_version FROM shops WHERE id=?").param(id).query(Long.class).single();
        var s=venues.schedule(id);
        var at=clock.now();
        var until=at.plusNanos(1);
        return new ScheduleView(version,s.rules(),s.events,
            s.views(venues.walls(id),at,until,at,s.plan(at,until)));
    }
    record WallEdit(Long id,String name,String sport,String style) {}
    record EventEdit(Long wallId,LocalDateTime start,LocalDateTime end,String reason) {}
    record DateEdit(LocalDate date) {}

    // Lock the parent before touching child rows. Validation or audit failure rolls back the increment.
    private void beginEdit(long shop,long expectedVersion) {
        auth.shop(shop);
        check(expectedVersion>0,"缺少有效的排班版本");
        if (db.sql("UPDATE shops SET schedule_version=schedule_version+1 WHERE id=? AND schedule_version=?")
                .params(shop,expectedVersion).update()!=1)
            throw new Fault(409,"排班已由其他人更新，请重新加载并核对后再提交");
    }
    private long inserted() { return db.sql("SELECT LAST_INSERT_ID()").query(Long.class).single(); }

    Map<String,Long> wall(long id,WallEdit w,long expectedVersion) {
        beginEdit(id,expectedVersion);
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
        auth.audit("维护墙区","门店 #"+id+" 版本 "+(expectedVersion+1)+" 墙区 #"+wallId);
        return Map.of("id",wallId);
    }
    Map<String,Boolean> set(long id,Rule r,long expectedVersion) {
        beginEdit(id,expectedVersion);
        String key=r.key(),value=r.encode();
        db.sql("INSERT INTO schedule_rules VALUES(?,?,?) ON DUPLICATE KEY UPDATE hours=?")
            .params(id,key,value,value).update();
        auth.audit("营业安排","门店 #"+id+" 版本 "+(expectedVersion+1)+" "+key+" "+value);
        return Map.of("ok",true);
    }
    Map<String,Boolean> removeDate(long id,DateEdit d,long expectedVersion) {
        beginEdit(id,expectedVersion);
        check(d.date!=null,"请选择日期");
        if (db.sql("DELETE FROM schedule_rules WHERE shop_id=? AND rule_key=?").params(id,d.date.toString()).update()!=1)
            throw new Fault(404,"特殊日期安排不存在");
        auth.audit("撤销特殊日期","门店 #"+id+" 版本 "+(expectedVersion+1)+" "+d.date);
        return Map.of("ok",true);
    }
    Map<String,Long> event(long id,EventEdit e,long expectedVersion) {
        beginEdit(id,expectedVersion);
        check(e.start!=null && e.end!=null && e.start.isBefore(e.end) && e.start.getNano()==0 && e.end.getNano()==0,
            "请填写有效起止时间，精确到秒");
        if (e.wallId!=null && venues.walls(id).stream().noneMatch(w->e.wallId==w.id())) throw Auth.denied();
        db.sql("INSERT INTO events(shop_id,wall_id,start_at,end_at,reason) VALUES(?,?,?,?,?)")
            .params(id,e.wallId,e.start,e.end,required(e.reason,160)).update();
        long eventId=inserted();
        auth.audit(e.wallId==null?"临时闭馆":"安排换线","门店 #"+id+" 版本 "+(expectedVersion+1)+" 排期 #"+eventId);
        return Map.of("id",eventId);
    }
    Map<String,Boolean> remove(long id,long event,long expectedVersion) {
        beginEdit(id,expectedVersion);
        if (db.sql("DELETE FROM events WHERE id=? AND shop_id=?").params(event,id).update()!=1)
            throw new Fault(404,"排期不存在");
        auth.audit("取消排期","门店 #"+id+" 版本 "+(expectedVersion+1)+" 排期 #"+event);
        return Map.of("ok",true);
    }
}
