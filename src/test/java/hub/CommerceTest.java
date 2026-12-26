package hub;

import java.time.LocalDateTime;
import java.util.List;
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
    void omittedStockDoesNotSilentlyRemoveAPreviousLimit() {
        var json = tools.jackson.databind.json.JsonMapper.builder().build();
        assertThrows(tools.jackson.core.JacksonException.class, () ->
                json.readValue("{\"revision\":1}", CommerceManagement.Inventory.class));
        assertNull(json.readValue("{\"stock\":null,\"revision\":1}", CommerceManagement.Inventory.class).stock());
    }

    @Test
    void publicAndMerchantCatalogsKeepDifferentRevenueVisibility() {
        var json = tools.jackson.databind.json.JsonMapper.builder().build();
        var catalog = mock(CommerceCatalog.class);
        var clock = mock(Timebox.class);
        var commerce = new Commerce(null, catalog, null, null, clock);
        var campaign = new Promotion(1, 2, "活动", 60, now, now.plusHours(2), 10, 9, 1, 1, true, false);
        var product = new CommerceCatalog.Product(2, 1, "甲", "门票", "SINGLE", 70, 1, 1, true, 1, false, null, 80, true);
        when(catalog.promotion(eq(1L), anyBoolean())).thenReturn(campaign);
        when(catalog.forProducts(List.of(2L))).thenReturn(List.of(product));
        when(clock.now()).thenReturn(now);
        var open = json.valueToTree(commerce.campaign(1, true));
        assertEquals(1, open.get("remaining").asInt());
        assertFalse(open.has("sold") || open.has("revenue") || open.get("product").has("sold"));
        var staff = json.valueToTree(commerce.campaign(1, false));
        assertEquals(9, staff.get("sold").asInt());
        assertEquals(540, staff.get("revenue").asInt());
        assertEquals(80, staff.get("product").get("sold").asInt());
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
