package hub;

import java.time.LocalDateTime;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.transaction.annotation.Transactional;
import static hub.Fault.*;

@org.springframework.stereotype.Service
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
    record AuditRow(long id,long actorId,String name,String action,String detail,LocalDateTime at,String traceId) {}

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
    private List<Store> stores(Long orgId,Long shopId) {
        return db.sql("""
            SELECT s.*,a.id account_id,a.username,a.enabled,p.name manager_name
            FROM shops s JOIN accounts a ON a.shop_id=s.id LEFT JOIN staff p ON s.manager_id=p.id
            WHERE (? IS NULL OR s.org_id=?) AND (? IS NULL OR s.id=?) ORDER BY s.id
            """).params(orgId,orgId,shopId,shopId).query((r,n)->new Store(
                r.getLong("id"),r.getLong("org_id"),r.getString("name"),r.getString("brand"),r.getString("city"),r.getString("address"),
                r.getDouble("lat"),r.getDouble("lng"),r.getString("facilities").isBlank()?List.of():List.of(r.getString("facilities").split(",")),
                r.getString("intro"),r.getString("notice"),r.getBoolean("published"),r.getLong("account_id"),r.getString("username"),
                r.getBoolean("enabled"),r.getObject("manager_id",Long.class),r.getString("manager_name"))).list();
    }

    record AccountView(long id,String name,String username,String role,Long orgId,Long shopId,
                       boolean enabled,boolean mustChange,long sessions) {}
    List<AccountView> accounts() {
        auth.require("PLATFORM");
        return db.sql("""
            SELECT a.id,a.name,a.username,a.role,a.org_id,a.shop_id,a.enabled,a.must_change,COUNT(s.digest) sessions
            FROM accounts a LEFT JOIN sessions s ON a.id=s.account_id AND s.expires_at>UTC_TIMESTAMP()
            WHERE a.role!='USER' GROUP BY a.id ORDER BY a.id
            """).query(AccountView.class).list();
    }
    List<Organization> organizations() {
        auth.require("PLATFORM");
        var shops=stores(null,null).stream().collect(java.util.stream.Collectors.groupingBy(Store::orgId));
        return db.sql("""
            SELECT o.*,a.id owner_id,a.username,a.enabled FROM orgs o JOIN accounts a ON a.owner_of=o.id ORDER BY o.id
            """).query((r,n)->new Organization(r.getLong("id"),r.getString("name"),r.getBoolean("active"),
            r.getLong("owner_id"),r.getString("username"),r.getBoolean("enabled"),shops.getOrDefault(r.getLong("id"),List.of()))).list();
    }
    Map<String,Object> open(NewOrg in) {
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
    Map<String,Boolean> state(long id,State in) {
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
    Map<String,Long> register(NewShop in) {
        auth.require("PLATFORM");
        requireActive(in.orgId);
        coordinates(in.lat,in.lng);
        db.sql("INSERT INTO shops(org_id,name,brand,city,address,lat,lng) VALUES(?,?,?,?,?,?,?)")
            .params(in.orgId,required(in.name,80),optional(in.brand,80),City.canonical(in.city),required(in.address,160),in.lat,in.lng).update();
        long id=inserted();
        db.sql("INSERT INTO accounts(username,name,role,org_id,shop_id,enabled) VALUES(?,?,'SHOP',?,?,0)")
            .params(username(in.username),in.name,in.orgId,id).update();
        auth.audit("建立门店","主体 #"+in.orgId+" 门店 #"+id);
        return Map.of("id",id);
    }
    Map<String,Boolean> correct(long id,Profile in) {
        auth.require("PLATFORM");
        coordinates(in.lat,in.lng);
        if (db.sql("""
            UPDATE shops SET name=?,brand=?,city=?,address=?,lat=?,lng=?,facilities=?,intro=?,notice=? WHERE id=?
            """).params(required(in.name,80),optional(in.brand,80),City.canonical(in.city),required(in.address,160),in.lat,in.lng,
                facilities(in.facilities),optional(in.intro,500),optional(in.notice,500),id).update()!=1) throw new Fault(404,"门店不存在");
        auth.audit("更正门店公开资料","门店 #"+id);
        return Map.of("ok",true);
    }
    Map<String,Boolean> publish(long id,Publish in) {
        auth.require("PLATFORM");
        check(in.published!=null,"缺少上架状态");
        Long org=db.sql("SELECT org_id FROM shops WHERE id=?").param(id).query(Long.class)
            .optional().orElseThrow(()->new Fault(404,"门店不存在"));
        if (in.published) requireActive(org);
        db.sql("UPDATE shops SET published=? WHERE id=?").params(in.published,id).update();
        auth.audit(in.published?"门店上架":"门店下架","门店 #"+id);
        return Map.of("ok",true);
    }
    List<AuditRow> audit() {
        auth.require("PLATFORM");
        return db.sql("""
            SELECT t.id,t.actor_id,t.actor_name AS name,t.action,t.detail,t.at_time AS `at`,t.trace_id FROM audit t
            ORDER BY t.id DESC LIMIT 100
            """).query(AuditRow.class).list();
    }
    List<Store> managed() {
        var actor=auth.require("OWNER","SHOP");
        return stores(actor.orgId(),actor.shopId());
    }
    List<Named> scope() {
        var actor=auth.require("OWNER","SHOP");
        return db.sql("SELECT id,name FROM shops WHERE org_id=? ORDER BY id")
            .param(actor.orgId()).query(Named.class).list();
    }
    Map<String,Boolean> edit(long id,Info in) {
        auth.shop(id);
        db.sql("UPDATE shops SET facilities=?,intro=?,notice=? WHERE id=?")
            .params(facilities(in.facilities),optional(in.intro,500),optional(in.notice,500),id).update();
        auth.audit("维护设施和公告","门店 #"+id);
        return Map.of("ok",true);
    }
    List<Named> staff() {
        var actor=auth.require("OWNER");
        return db.sql("SELECT id,name FROM staff WHERE org_id=? ORDER BY id").param(actor.orgId()).query(Named.class).list();
    }
    Map<String,Long> hire(Entry entry) {
        var actor=auth.require("OWNER");
        db.sql("INSERT INTO staff(org_id,name) VALUES(?,?)").params(actor.orgId(),required(entry.name,80)).update();
        long id=inserted();
        auth.audit("员工建档","员工 #"+id);
        return Map.of("id",id);
    }
    Map<String,Boolean> appoint(long id,Appointment in) {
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
