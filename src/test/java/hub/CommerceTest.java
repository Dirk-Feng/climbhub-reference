package hub;

import java.time.LocalDateTime;
import org.junit.jupiter.api.Test;
import hub.CommerceCatalog.Promotion;
import hub.CommerceStore.Balance;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

/** Deterministic domain edge cases. Transaction and concurrency checks are in tests/market.py. */
class CommerceTest {
    private final LocalDateTime now = LocalDateTime.of(2026, 6, 10, 10, 0);

    @Test
    void aSoldOutNormalPoolDoesNotConsumeThePromotionalPool() {
        var campaign = new Promotion(1, 2, "示例", 60, now, now.plusHours(2), 10, 9, 1, 1, true, false);
        assertEquals("UPCOMING", campaign.status(now.minusNanos(1), true));
        assertEquals("LIVE", campaign.status(now, true));
        assertEquals("LIVE", campaign.status(now.plusHours(2).minusNanos(1), true));
        assertEquals("ENDED", campaign.status(now.plusHours(2), true));
        assertEquals("DISABLED", campaign.status(now, false));
        var exhausted = new Promotion(1, 2, "示例", 60, now, now.plusHours(2), 10, 10, 1, 1, true, false);
        assertEquals("SOLD_OUT", exhausted.status(now, true));
    }

    @Test
    void activationReplacesFirstUseDeadlineAndRemainsExclusive() {
        var card = new Balance(1, 1, 1, 1, "甲", "月卡", "TIME", 199, null, null, 30,
                now.minusDays(29), now, now.plusDays(1));
        assertEquals(now.plusDays(30), card.expiresAt());
        assertEquals("ACTIVE", card.status(now.plusDays(1)));
        assertEquals("EXPIRED", card.status(now.plusDays(30)));
    }

    @Test
    void matchingReceiptSurvivesListingRemovalAndNeverCreatesAnotherEvent() {
        var auth = mock(Auth.class);
        var store = mock(CommerceStore.class);
        var catalog = mock(CommerceCatalog.class);
        var commerce = mock(Commerce.class);
        var events = mock(SaleEvents.class);
        var checkout = new CommerceCheckout(auth, mock(Timebox.class), store, catalog, commerce, events);
        when(auth.require("USER")).thenReturn(new Actor(101, "USER", null, null, "演示", false));
        when(store.lockBuyer(101)).thenReturn(101L);
        when(store.purchase(101, "attempt")).thenReturn(new CommerceStore.Purchase(10, 1, 59, 7L));
        var in = new CommerceCheckout.Claim(1, 59, "attempt", 1, 1);
        assertTrue(checkout.campaign(7, in, false, false).replay());
        assertEquals(409, assertThrows(Fault.class, () -> checkout.campaign(8, in, false, false)).status);
        assertEquals(409, assertThrows(Fault.class, () ->
                checkout.ordinary(new CommerceCheckout.Payment(1, 59, "attempt", 1L))).status);
        verify(commerce).issued(10);
        verifyNoInteractions(catalog, events);
    }
}
