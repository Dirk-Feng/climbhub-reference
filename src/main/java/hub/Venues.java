package hub;

import java.time.*;
import java.util.*;
import org.apache.ibatis.annotations.*;
import static hub.Schedule.*;

@Mapper
interface Venues {
    record Place(long id,String name,String brand,String city,String address,double lat,double lng,
                 String facilities,String intro,String notice) {}
    record Hours(String ruleKey,String hours) {
        Rule decode() {
            List<String> values=hours.isEmpty()?List.of():List.of(hours.split(","));
            return ruleKey.length()==1 ? new Rule(Integer.valueOf(ruleKey),null,values)
                :new Rule(null,LocalDate.parse(ruleKey),values);
        }
    }
    @Select("""
        SELECT s.id,s.name,s.brand,s.city,s.address,s.lat,s.lng,s.facilities,s.intro,s.notice
        FROM shops s JOIN orgs o ON s.org_id=o.id
        WHERE s.published AND o.active AND (#{id} IS NULL OR s.id=#{id}) AND (#{city} IS NULL OR s.city=#{city})
        ORDER BY s.id
        """)
    List<Place> places(Long id,String city);
    @Select("SELECT rule_key,hours FROM schedule_rules WHERE shop_id=#{id} ORDER BY length(rule_key),rule_key")
    List<Hours> rules(long id);
    @Select("SELECT id,wall_id,start_at,end_at,reason FROM events WHERE shop_id=#{id} ORDER BY start_at DESC,id DESC")
    List<Event> events(long id);
    @Select("SELECT id,name,sport,style FROM walls WHERE shop_id=#{id} ORDER BY id")
    List<Wall> walls(long id);
    default Schedule schedule(long id) {
        return new Schedule(rules(id).stream().map(Hours::decode).toList(),events(id));
    }
}
