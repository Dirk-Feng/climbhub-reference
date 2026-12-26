package hub;

import java.util.*;
import org.springframework.web.bind.annotation.*;
import hub.Governance.*;

@RestController
@RequestMapping("/api")
class GovernanceController {
    private final Governance service;
    GovernanceController(Governance service) { this.service=service; }

    @GetMapping("/platform/accounts")
    List<AccountView> accounts() { return service.accounts(); }

    @GetMapping("/platform/orgs")
    List<Organization> organizations() {
        return service.organizations();
    }

    @PostMapping("/platform/orgs")
    Map<String,Object> open(@RequestBody NewOrg in) {
        return service.open(in);
    }

    @PostMapping("/platform/orgs/{id}/state")
    Map<String,Boolean> state(@PathVariable long id,@RequestBody State in) {
        return service.state(id,in);
    }

    @PostMapping("/platform/shops")
    Map<String,Long> register(@RequestBody NewShop in) {
        return service.register(in);
    }

    @PostMapping("/platform/shops/{id}/profile")
    Map<String,Boolean> correct(@PathVariable long id,@RequestBody Profile in) {
        return service.correct(id,in);
    }

    @PostMapping("/platform/shops/{id}/publish")
    Map<String,Boolean> publish(@PathVariable long id,@RequestBody Publish in) {
        return service.publish(id,in);
    }

    @GetMapping("/platform/audit")
    List<AuditRow> audit() {
        return service.audit();
    }

    @GetMapping("/manage/shops")
    List<Store> managed() {
        return service.managed();
    }

    @GetMapping("/manage/scope")
    List<Named> scope() {
        return service.scope();
    }

    @PostMapping("/manage/shops/{id}/info")
    Map<String,Boolean> edit(@PathVariable long id,@RequestBody Info in) {
        return service.edit(id,in);
    }

    @GetMapping("/manage/staff")
    List<Named> staff() {
        return service.staff();
    }

    @PostMapping("/manage/staff")
    Map<String,Long> hire(@RequestBody Entry entry) {
        return service.hire(entry);
    }

    @PostMapping("/manage/shops/{id}/appoint")
    Map<String,Boolean> appoint(@PathVariable long id,@RequestBody Appointment in) {
        return service.appoint(id,in);
    }
}
