package hub;

import java.util.*;
import org.springframework.web.bind.annotation.*;
import hub.Identity.*;

@RestController
@RequestMapping("/api")
class IdentityController {
    private final Identity service;
    private final hub.security.LoginBudget budget;
    IdentityController(Identity service,hub.security.LoginBudget budget) {
        this.service=service; this.budget=budget;
    }

    @PostMapping("/login")
    SignedIn login(@RequestBody Login body) {
        return service.login(body,budget.take(body.username()));
    }

    @GetMapping("/me")
    Actor me() {
        return service.me();
    }

    @PostMapping("/logout")
    Map<String,Boolean> logout() {
        return service.logout();
    }

    @PostMapping("/password")
    Map<String,Boolean> change(@RequestBody Password p) {
        return service.change(p);
    }

    @PostMapping("/accounts/{id}/reset")
    Map<String,String> reset(@PathVariable long id,@RequestBody Confirm body) {
        return service.reset(id,body);
    }
}
