package hub;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.Set;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.web.bind.annotation.*;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;
import static hub.Fault.check;

/** Only the authenticated UI can persist an approved preference draft. */
@RestController
@RequestMapping("/api/guide/preferences")
class GuidePreferences {
    record Profile(boolean enabled, String grade, String sport, String goal, String wall,
                   boolean avoidOverhang, String availability, boolean parking, Integer budget,
                   @JsonInclude(JsonInclude.Include.NON_NULL) String city) {
        static Profile empty() {
            return new Profile(false,null,null,null,null,false,null,false,null,null);
        }
        void validate() {
            check(city == null || city.matches("[一-鿿]{2,12}"), "城市名应为 2 至 12 个汉字");
            check(grade == null || grade.matches("V[0-9]{1,2}|5[.][0-9]{1,2}[A-D]?"), "请检查等级");
            check(sport == null || Set.of("抱石","难度").contains(sport), "请检查攀岩类型");
            check(budget == null || budget >= 0 && budget <= 1000000, "请检查单次预算");
            for (String field : new String[]{goal, wall, availability})
                check(field == null || field.length() <= 60 && !field.isBlank() &&
                      field.chars().noneMatch(Character::isISOControl), "偏好字段最多 60 字");
        }
    }
    private final Auth auth;
    private final JdbcClient db;
    private final JsonMapper json;

    GuidePreferences(Auth auth, JdbcClient db, JsonMapper json) {
        this.auth=auth;
        this.db=db;
        this.json=json;
    }

    @GetMapping
    Profile read() {
        return db.sql("SELECT profile FROM guide_preferences WHERE account_id=?")
                .param(auth.require("USER").id()).query(String.class).optional()
                .map(value -> json.readValue(value, Profile.class)).orElseGet(Profile::empty);
    }

    @PutMapping
    @Transactional
    public Profile save(@RequestBody Profile profile) {
        var account = auth.require("USER").id();
        profile.validate();
        db.sql("""
             INSERT INTO guide_preferences(account_id,profile,updated_at)
             VALUES (?,?,UTC_TIMESTAMP(6)) AS draft
             ON DUPLICATE KEY UPDATE profile=draft.profile,updated_at=draft.updated_at
             """).params(account,json.writeValueAsString(profile)).update();
        return profile;
    }

    @DeleteMapping
    @Transactional
    public Profile remove() {
        db.sql("DELETE FROM guide_preferences WHERE account_id=?").param(auth.require("USER").id()).update();
        return Profile.empty();
    }
}
