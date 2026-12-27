package hub;

import java.util.List;
import org.springframework.web.bind.annotation.*;
import hub.CommerceMembers.*;
import hub.CommerceStore.Visit;

@RestController
@RequestMapping("/api/merchant/{shop}/members")
class CommerceMembersApi {
    private final CommerceMembers members;

    CommerceMembersApi(CommerceMembers members) {
        this.members = members;
    }

    @GetMapping
    List<Customer> search(@PathVariable long shop, @RequestParam(defaultValue="") String q,
                          @RequestParam(defaultValue="ANY") SearchBy by,
                          @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="50") int size) {
        return members.search(shop, q, by, new Commerce.Window(page, size));
    }

    @GetMapping("/{id}")
    CommerceStore.Member detail(@PathVariable long shop, @PathVariable long id) {
        return members.detail(shop, id);
    }

    @GetMapping("/{id}/cards")
    Slice<Commerce.Card> cards(@PathVariable long shop, @PathVariable long id,
                               @RequestParam(required=false) Long cardId,
                               @RequestParam(required=false) Long before, @RequestParam(defaultValue="20") int size) {
        return members.cards(shop, id, cardId, new Cursor(before, size));
    }

    @GetMapping("/{id}/visits")
    Slice<Visit> visits(@PathVariable long shop, @PathVariable long id,
                        @RequestParam(required=false) Long before, @RequestParam(defaultValue="20") int size) {
        return members.visits(shop, id, false, new Cursor(before, size));
    }

    @GetMapping("/{id}/reversals")
    Slice<Visit> reversals(@PathVariable long shop, @PathVariable long id,
                           @RequestParam(required=false) Long before, @RequestParam(defaultValue="20") int size) {
        return members.visits(shop, id, true, new Cursor(before, size));
    }
}
