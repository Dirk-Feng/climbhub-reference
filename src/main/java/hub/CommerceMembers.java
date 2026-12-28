package hub;

import java.util.List;
import java.util.function.ToLongFunction;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import hub.Commerce.Card;
import hub.Commerce.Window;
import hub.CommerceStore.Member;
import hub.CommerceStore.Visit;

/** Tenant-scoped desk reads. Visibility is independent of card_scope redemption rights. */
@Service
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
class CommerceMembers {
    private final Auth auth;
    private final CommerceStore store;
    private final Commerce catalog;

    CommerceMembers(Auth auth, CommerceStore store, Commerce catalog) {
        this.auth = auth;
        this.store = store;
        this.catalog = catalog;
    }

    enum SearchBy { ANY, MEMBER, CARD, NAME }
    enum Match { ALL, MEMBER, CARD, BOTH, NAME }
    record Customer(long id, String name, Match match, Long matchedCardId) {}

    public List<Customer> search(long shop, String q, SearchBy by, Window w) {
        long org = auth.shop(shop).orgId();
        String text = q.strip();
        Fault.check(text.length() <= 64, "查找内容最多 64 字");
        Long number = by != SearchBy.NAME && text.matches("[0-9]{1,18}") ? Long.valueOf(text) : null;
        if (by == SearchBy.CARD || by == SearchBy.MEMBER)
            Fault.check(number != null && number > 0, "请输入 1 至 18 位正整数编号");

        // Resolve the card once. An overlapping membership number can belong to someone else.
        Long member = by == SearchBy.CARD ? null : number;
        Long owner = by == SearchBy.MEMBER || number == null ? null : store.cardOwner(org, number);
        if (by == SearchBy.CARD && owner == null) return List.of();
        return store.members(org, text, member, owner, w.size(), w.offset()).stream().map(row -> {
            boolean cardHit = owner != null && owner == row.id();
            boolean memberHit = member != null && member == row.id();
            Match match = cardHit ? (memberHit ? Match.BOTH : Match.CARD)
                    : memberHit ? Match.MEMBER : text.isEmpty() ? Match.ALL : Match.NAME;
            return new Customer(row.id(), row.name(), match, cardHit ? number : null);
        }).toList();
    }

    public Member detail(long shop, long id) {
        Member member = store.member(auth.shop(shop).orgId(), id);
        if (member == null) throw new Fault(404, "未找到本主体会员");
        return member;
    }

    record Slice<T>(List<T> items, Long next) {}
    record Cursor(Long before, int size) {
        Cursor {
            Fault.check(before == null || before > 0, "游标应为正整数");
            Fault.check(size > 0 && size <= 100, "每页 1 至 100 条");
        }
        <T> Slice<T> page(List<T> rows, ToLongFunction<T> key) {
            if (rows.size() <= size) return new Slice<>(rows, null);
            return new Slice<>(rows.subList(0, size), key.applyAsLong(rows.get(size - 1)));
        }
    }

    public Slice<Card> cards(long shop, long member, Long cardId, Cursor cursor) {
        detail(shop, member);
        Fault.check(cardId == null || cardId > 0, "卡号应为正整数");
        var rows = store.memberCards(member, cardId, cursor.before(), cursor.size() + 1);
        var page = cursor.page(rows, CommerceStore.Balance::orderId);
        return new Slice<>(catalog.cards(page.items()), page.next());
    }

    public Slice<Visit> visits(long shop, long member, boolean reversedOnly, Cursor cursor) {
        detail(shop, member);
        var rows = store.memberVisits(member, reversedOnly, cursor.before(), cursor.size() + 1);
        return cursor.page(rows, Visit::id);
    }
}
