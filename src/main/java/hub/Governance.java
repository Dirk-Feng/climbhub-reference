package hub;

import java.time.LocalDateTime;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import static hub.Fault.*;

@RestController
@RequestMapping("/api")
@Transactional
class Governance {
    private final Auth auth;
    private final JdbcClient db;
    private final Identity identity;
    Governance(Auth auth,JdbcClient db,Identity identity) {
        this.auth=auth;this.db=db;this.identity=identity;
    }
    record Store(long id,long orgId,String name,String brand,String city,String address,double lat,double lng,
                 List<String> facilities,String intro,String notice,boolean published,long accountId,
                 String username,boolean enabled,Long managerId,String managerName) {}
    record Organization(long id,String name,boolean active,long ownerId,String username,boolean enabled,List<Store> shops) {}
    record NewOrg(String name,String ownerName,String username) {}
    record State(Boolean active) {}
    record NewShop(long orgId,String username,String name,String brand,String city,String address,Double lat,Double lng) {}
    record Profile(String name,String brand,String city,String address,Double lat,Double lng,
                   List<String> facilities,String intro,String notice) {}
    record Publish(Boolean published) {}
    record Info(List<String> facilities,String intro,String notice) {}
    record Entry(String name) {}
    record Appointment(long staffId) {}
    record Named(long id,String name) {}
    record AuditRow(long id,long actorId,String name,String action,String detail,LocalDateTime at) {}

    private static String username(String input) {
        check(input!=null && input.matches("[A-Za-z0-9_]{4,32}"),"登录名须为 4 至 32 位英文、数字或下划线");
        return input;
    }
    private static void coordinates(Double lat,Double lng) {
        check(lat!=null && lng!=null && Math.abs(lat)<=90 && Math.abs(lng)<=180,"请填写有效经纬度");
    }
    private static String optional(String value,int max) {
        if (value==null) return "";
        check(value.length()<=max,"内容超过 "+max+" 字");
        return value.strip();
    }
    private static String facilities(List<String> input) {
        if (input==null) return "";
        var result=new LinkedHashSet<String>();
        for (String i:input) {
            check(i!=null && !i.contains(","),"设施标签不能包含英文逗号");
            result.add(required(i,40));
        }
        return optional(String.join(",",result),500);
    }
    private long inserted() { return db.sql("SELECT LAST_INSERT_ID()").query(Long.class).single(); }
    private void requireActive(long orgId) {
        check(db.sql("SELECT active FROM orgs WHERE id=? FOR SHARE").param(orgId)
            .query(Boolean.class).optional().orElse(false),"经营主体不存在或已停用");
    }
    private List<Store> stores(long orgId,Long shopId) {
        return db.sql("""
            SELECT s.*,a.id account_id,a.username,a.enabled,p.name manager_name
            FROM shops s JOIN accounts a ON a.shop_id=s.id LEFT JOIN staff p ON s.manager_id=p.id
            WHERE s.org_id=? AND (? IS NULL OR s.id=?) ORDER BY s.id
            """).params(orgId,shopId,shopId).query((r,n)->new Store(
                r.getLong("id"),orgId,r.getString("name"),r.getString("brand"),r.getString("city"),r.getString("address"),
                r.getDouble("lat"),r.getDouble("lng"),r.getString("facilities").isBlank()?List.of():List.of(r.getString("facilities").split(",")),
                r.getString("intro"),r.getString("notice"),r.getBoolean("published"),r.getLong("account_id"),r.getString("username"),
                r.getBoolean("enabled"),r.getObject("manager_id",Long.class),r.getString("manager_name"))).list();
    }

    @GetMapping("/platform/orgs")
    List<Organization> organizations() {
        auth.require("PLATFORM");
        return db.sql("""
            SELECT o.*,a.id owner_id,a.username,a.enabled FROM orgs o JOIN accounts a ON a.owner_of=o.id ORDER BY o.id
            """).query((r,n)->new Organization(r.getLong("id"),r.getString("name"),r.getBoolean("active"),
            r.getLong("owner_id"),r.getString("username"),r.getBoolean("enabled"),stores(r.getLong("id"),null))).list();
    }
    @PostMapping("/platform/orgs")
    Map<String,Object> open(@RequestBody NewOrg in) {
        auth.require("PLATFORM");
        db.sql("INSERT INTO orgs(name) VALUES(?)").param(required(in.name,80)).update();
        long id=inserted();
        db.sql("INSERT INTO accounts(username,name,role,org_id) VALUES(?,?,'OWNER',?)")
            .params(username(in.username),required(in.ownerName,80),id).update();
        long owner=inserted();
        String temp=Auth.secret(12);
        identity.issue(owner,temp,true);
        auth.audit("主体开户","主体 #"+id+" 负责人 #"+owner);
        return Map.of("id",id,"username",in.username,"password",temp);
    }
    @PostMapping("/platform/orgs/{id}/state")
    Map<String,Boolean> state(@PathVariable long id,@RequestBody State in) {
        auth.require("PLATFORM");
        check(in.active!=null,"缺少主体状态");
        if (db.sql("UPDATE orgs SET active=? WHERE id=?").params(in.active,id).update()!=1)
            throw new Fault(404,"经营主体不存在");
        if (!in.active) {
            db.sql("UPDATE shops SET published=0 WHERE org_id=?").param(id).update();
            db.sql("UPDATE accounts SET enabled=0,password_hash=NULL,must_change=0 WHERE org_id=?").param(id).update();
            db.sql("DELETE t FROM sessions t JOIN accounts a ON t.account_id=a.id WHERE a.org_id=?").param(id).update();
        }
        auth.audit(in.active?"恢复主体":"停用主体","主体 #"+id);
        return Map.of("ok",true);
    }
    @PostMapping("/platform/shops")
    Map<String,Long> register(@RequestBody NewShop in) {
        auth.require("PLATFORM");
        requireActive(in.orgId);
        coordinates(in.lat,in.lng);
        db.sql("INSERT INTO shops(org_id,name,brand,city,address,lat,lng) VALUES(?,?,?,?,?,?,?)")
            .params(in.orgId,required(in.name,80),optional(in.brand,80),required(in.city,40),required(in.address,160),in.lat,in.lng).update();
        long id=inserted();
        db.sql("INSERT INTO accounts(username,name,role,org_id,shop_id,enabled) VALUES(?,?,'SHOP',?,?,0)")
            .params(username(in.username),in.name,in.orgId,id).update();
        auth.audit("建立门店","主体 #"+in.orgId+" 门店 #"+id);
        return Map.of("id",id);
    }
    @PostMapping("/platform/shops/{id}/profile")
    Map<String,Boolean> correct(@PathVariable long id,@RequestBody Profile in) {
        auth.require("PLATFORM");
        coordinates(in.lat,in.lng);
        if (db.sql("""
            UPDATE shops SET name=?,brand=?,city=?,address=?,lat=?,lng=?,facilities=?,intro=?,notice=? WHERE id=?
            """).params(required(in.name,80),optional(in.brand,80),required(in.city,40),required(in.address,160),in.lat,in.lng,
                facilities(in.facilities),optional(in.intro,500),optional(in.notice,500),id).update()!=1) throw new Fault(404,"门店不存在");
        auth.audit("更正门店公开资料","门店 #"+id);
        return Map.of("ok",true);
    }
    @PostMapping("/platform/shops/{id}/publish")
    Map<String,Boolean> publish(@PathVariable long id,@RequestBody Publish in) {
        auth.require("PLATFORM");
        check(in.published!=null,"缺少上架状态");
        Long org=db.sql("SELECT org_id FROM shops WHERE id=?").param(id).query(Long.class)
            .optional().orElseThrow(()->new Fault(404,"门店不存在"));
        if (in.published) requireActive(org);
        db.sql("UPDATE shops SET published=? WHERE id=?").params(in.published,id).update();
        auth.audit(in.published?"门店上架":"门店下架","门店 #"+id);
        return Map.of("ok",true);
    }
    @GetMapping("/platform/audit")
    List<AuditRow> audit() {
        auth.require("PLATFORM");
        return db.sql("""
            SELECT t.id,t.actor_id,t.actor_name AS name,t.action,t.detail,t.at_time AS `at` FROM audit t
            ORDER BY t.id DESC LIMIT 100
            """).query(AuditRow.class).list();
    }
    @GetMapping("/manage/shops")
    List<Store> managed() {
        var actor=auth.require("OWNER","SHOP");
        return stores(actor.orgId(),actor.shopId());
    }
    @GetMapping("/manage/scope")
    List<Named> scope() {
        var actor=auth.require("OWNER","SHOP");
        return db.sql("SELECT id,name FROM shops WHERE org_id=? ORDER BY id")
            .param(actor.orgId()).query(Named.class).list();
    }
    @PostMapping("/manage/shops/{id}/info")
    Map<String,Boolean> edit(@PathVariable long id,@RequestBody Info in) {
        auth.shop(id);
        db.sql("UPDATE shops SET facilities=?,intro=?,notice=? WHERE id=?")
            .params(facilities(in.facilities),optional(in.intro,500),optional(in.notice,500),id).update();
        auth.audit("维护设施和公告","门店 #"+id);
        return Map.of("ok",true);
    }
    @GetMapping("/manage/staff")
    List<Named> staff() {
        var actor=auth.require("OWNER");
        return db.sql("SELECT id,name FROM staff WHERE org_id=? ORDER BY id").param(actor.orgId()).query(Named.class).list();
    }
    @PostMapping("/manage/staff")
    Map<String,Long> hire(@RequestBody Entry entry) {
        var actor=auth.require("OWNER");
        db.sql("INSERT INTO staff(org_id,name) VALUES(?,?)").params(actor.orgId(),required(entry.name,80)).update();
        long id=inserted();
        auth.audit("员工建档","员工 #"+id);
        return Map.of("id",id);
    }
    @PostMapping("/manage/shops/{id}/appoint")
    Map<String,Boolean> appoint(@PathVariable long id,@RequestBody Appointment in) {
        Actor owner=auth.require("OWNER");
        auth.shop(id);
        String name=db.sql("SELECT name FROM staff WHERE org_id=? AND id=?").params(owner.orgId(),in.staffId)
            .query(String.class).optional().orElseThrow(Auth::denied);
        long account=db.sql("SELECT id FROM accounts WHERE shop_id=? FOR UPDATE").param(id).query(Long.class).single();
        db.sql("UPDATE shops SET manager_id=? WHERE id=?").params(in.staffId,id).update();
        db.sql("UPDATE accounts SET name=?,enabled=0,password_hash=NULL,must_change=0 WHERE id=?")
            .params(name,account).update();
        identity.revoke(account);
        auth.audit("店长任命并撤销旧授权","门店 #"+id+" 员工 #"+in.staffId+" 账号 #"+account);
        return Map.of("ok",true);
    }
}
