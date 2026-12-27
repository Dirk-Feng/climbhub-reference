package hub;

import java.util.*;
import org.springframework.web.bind.annotation.*;
import hub.Operations.*;
import hub.Schedule.*;

@RestController
@RequestMapping("/api/manage/shops/{id}")
class OperationsController {
    private final Operations service;
    OperationsController(Operations service) { this.service=service; }

    @GetMapping("/schedule")
    Map<String,Object> schedule(@PathVariable long id) {
        return service.schedule(id);
    }

    @PostMapping("/walls")
    Map<String,Long> wall(@PathVariable long id,@RequestBody WallEdit w) {
        return service.wall(id,w);
    }

    @PostMapping("/rules")
    Map<String,Boolean> set(@PathVariable long id,@RequestBody Rule r) {
        return service.set(id,r);
    }

    @PostMapping("/rules/remove")
    Map<String,Boolean> removeDate(@PathVariable long id,@RequestBody DateEdit d) {
        return service.removeDate(id,d);
    }

    @PostMapping("/events")
    Map<String,Long> event(@PathVariable long id,@RequestBody EventEdit e) {
        return service.event(id,e);
    }

    @PostMapping("/events/{event}/remove")
    Map<String,Boolean> remove(@PathVariable long id,@PathVariable long event) {
        return service.remove(id,event);
    }
}
