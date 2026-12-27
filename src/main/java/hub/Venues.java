package hub;

import java.time.*;
import java.util.*;
import org.apache.ibatis.annotations.*;
import static hub.Schedule.*;

@Mapper
interface Venues {
    record Place(long id,String name,String brand,String city,String address,double lat,double lng,
                 String facilities,String intro,String notice,long scheduleVersion,double km) {}
    record Hours(long shopId,String ruleKey,String hours) {
        Rule decode() {
            List<String> values=hours.isEmpty()?List.of():List.of(hours.split(","));
            return ruleKey.length()==1 ? new Rule(Integer.valueOf(ruleKey),null,values)
                :new Rule(null,LocalDate.parse(ruleKey),values);
        }
    }
    record Change(long shopId,long id,Long wallId,LocalDateTime start,LocalDateTime end,String reason) {
        Event event(){ return new Event(id,wallId,start,end,reason); }
    }
    record Area(long shopId,long id,String name,String sport,String style) {
        Wall wall(){ return new Wall(id,name,sport,style); }
    }

    // Raw distance is used for filtering, round only the displayed value.
    @Select("""
        <script>
        SELECT s.id,s.name,s.brand,s.city,s.address,s.lat,s.lng,s.facilities,s.intro,s.notice,s.schedule_version,
            12742*ASIN(SQRT(LEAST(1,POW(SIN(RADIANS(s.lat-#{lat})/2),2)+
                COS(RADIANS(#{lat}))*COS(RADIANS(s.lat))*POW(SIN(RADIANS(s.lng-#{lng})/2),2)))) AS km
        FROM shops s JOIN orgs o ON s.org_id=o.id
        WHERE s.published AND o.active
        <if test="id!=null"> AND s.id=#{id}</if>
        <if test="city!=null"> AND s.city=#{city}</if>
        <foreach collection="tags" item="tag"> AND FIND_IN_SET(#{tag},s.facilities)>0</foreach>
        <if test="maxPrice!=null">
        AND EXISTS(SELECT 1 FROM products p WHERE p.shop_id=s.id AND p.enabled AND NOT p.hidden
            AND p.type='SINGLE' AND p.price &lt;= #{maxPrice} AND (p.stock IS NULL OR p.stock>p.sold))
        </if>
        <if test="km!=null"> HAVING km &lt;= #{km}</if>
        ORDER BY km,s.id LIMIT #{size} OFFSET #{offset}
        </script>
        """)
    List<Place> places(Long id,String city,double lat,double lng,List<String> tags,Integer maxPrice,Double km,int size,long offset);

    String BATCH="<foreach collection='ids' item='id' open='(' separator=',' close=')'>#{id}</foreach>";
    @Select("<script>SELECT shop_id,rule_key,hours FROM schedule_rules WHERE shop_id IN "+BATCH+" ORDER BY length(rule_key),rule_key</script>")
    List<Hours> rules(List<Long> ids);

    record Price(long shopId,int price) {}
    @Select("<script>SELECT shop_id,MIN(price) price FROM products WHERE enabled AND NOT hidden "
          + "AND type='SINGLE' AND (stock IS NULL OR sold &lt; stock) AND shop_id IN "+BATCH+" GROUP BY shop_id</script>")
    List<Price> prices(List<Long> ids);

    @Select("<script>SELECT shop_id,id,wall_id,start_at,end_at,reason FROM events WHERE shop_id IN "+BATCH+" ORDER BY start_at DESC,id DESC</script>")
    List<Change> changes(List<Long> ids);
    @Select("<script>SELECT shop_id,id,name,sport,style FROM walls WHERE shop_id IN "+BATCH+" ORDER BY id</script>")
    List<Area> areas(List<Long> ids);
    default List<Wall> walls(long id) { return areas(List.of(id)).stream().map(Area::wall).toList(); }
    default Schedule schedule(long id) {
        return new Schedule(rules(List.of(id)).stream().map(Hours::decode).toList(),
            changes(List.of(id)).stream().map(Change::event).toList());
    }
}
