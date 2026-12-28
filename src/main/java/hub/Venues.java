package hub;

import java.time.*;
import java.util.*;
import org.apache.ibatis.annotations.*;
import static hub.Schedule.*;

@Mapper
interface Venues {
    record Place(long id,String name,String brand,String city,String address,double lat,double lng,
                 String facilities,String intro,String notice,long scheduleVersion,double km,Integer minPrice) {}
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
        SELECT s.id,s.name,s.brand,s.city,s.address,s.lat,s.lng,s.facilities,
            <choose>
                <when test="detail">s.intro,s.notice,</when>
                <otherwise>NULL AS intro,NULL AS notice,</otherwise>
            </choose>
            s.schedule_version,
            12742*ASIN(SQRT(LEAST(1,POW(SIN(RADIANS(s.lat-#{lat})/2),2)+
                COS(RADIANS(#{lat}))*COS(RADIANS(s.lat))*POW(SIN(RADIANS(s.lng-#{lng})/2),2)))) AS km,
            (SELECT MIN(p.price) FROM products p
             WHERE p.shop_id=s.id AND p.enabled AND NOT p.hidden AND p.type='SINGLE'
               AND (p.stock IS NULL OR p.stock>p.sold)) AS min_price
        FROM shops s JOIN orgs o ON s.org_id=o.id
        WHERE s.published AND o.active
        <if test="id!=null"> AND s.id=#{id}</if>
        <if test="city!=null"> AND s.city=#{city}</if>
        <foreach collection="tags" item="tag"> AND FIND_IN_SET(#{tag},s.facilities)>0</foreach>
        <trim prefix="HAVING" prefixOverrides="AND ">
          <if test="maxPrice!=null"> AND min_price &lt;= #{maxPrice}</if>
          <if test="km!=null"> AND km &lt;= #{km}</if>
        </trim>
        ORDER BY km,s.id LIMIT #{size} OFFSET #{offset}
        </script>
        """)
    List<Place> places(Long id,String city,double lat,double lng,List<String> tags,Integer maxPrice,Double km,int size,long offset,boolean detail);

    String BATCH="<foreach collection='ids' item='id' open='(' separator=',' close=')'>#{id}</foreach>";
    @Select("<script>SELECT shop_id,rule_key,hours FROM schedule_rules WHERE shop_id IN "+BATCH+" ORDER BY length(rule_key),rule_key</script>")
    List<Hours> rules(List<Long> ids);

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
