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
    ScheduleView schedule(@PathVariable long id) {
        return service.schedule(id);
    }

    @PostMapping("/walls")
    Map<String,Long> wall(@PathVariable long id,@RequestBody WallEdit w,@RequestParam long expectedVersion) {
        return service.wall(id,w,expectedVersion);
    }

    @PostMapping("/rules")
    Map<String,Boolean> set(@PathVariable long id,@RequestBody Rule r,@RequestParam long expectedVersion) {
        return service.set(id,r,expectedVersion);
    }

    @PostMapping("/rules/remove")
    Map<String,Boolean> removeDate(@PathVariable long id,@RequestBody DateEdit d,@RequestParam long expectedVersion) {
        return service.removeDate(id,d,expectedVersion);
    }

    @PostMapping("/events")
    Map<String,Long> event(@PathVariable long id,@RequestBody EventEdit e,@RequestParam long expectedVersion) {
        return service.event(id,e,expectedVersion);
    }

    @PostMapping("/events/{event}/remove")
    Map<String,Boolean> remove(@PathVariable long id,@PathVariable long event,@RequestParam long expectedVersion) {
        return service.remove(id,event,expectedVersion);
    }
}
