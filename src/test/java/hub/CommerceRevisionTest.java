package hub;

import java.util.List;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

/** Missing revisions must never silently approve changed terms, even at the same price. */
class CommerceRevisionTest {
    private final Auth auth = mock(Auth.class);
    private final CommerceStore store = mock(CommerceStore.class);
    private final CommerceCatalog catalog = mock(CommerceCatalog.class);
    private final Commerce commerce = mock(Commerce.class);

    @Test void staleClientCannotAuthorizeANewPurchase() {
        var checkout = new CommerceCheckout(auth, mock(Timebox.class), store, catalog, commerce, mock(SaleEvents.class));
        when(auth.require("USER")).thenReturn(new Actor(101, "USER", null, null, "演示", false));
        when(store.lockBuyer(101)).thenReturn(101L);
        when(catalog.ordinary(1)).thenReturn(new CommerceCatalog.Product(
                1, 1, "甲", "五次卡", "COUNT", 59, 5, 30, true, 2, false, null, 0, true));
        var in = new CommerceCheckout.Payment(1, 59, "attempt", null);
        assertEquals(400, assertThrows(Fault.class, () -> checkout.ordinary(in)).status);
        verify(catalog, never()).sell(anyLong());

        // A V1 client that lost a response must still be able to recover its successful order.
        when(store.purchase(101, "attempt")).thenReturn(new CommerceStore.Purchase(10, 1, 59, null));
        assertTrue(checkout.ordinary(in).replay());
        verify(commerce).issued(10);
    }

    @Test void omittedVersionCannotOverwriteAnExistingProduct() {
        var management = new CommerceManagement(auth, store, catalog, commerce);
        when(auth.shop(1)).thenReturn(new Actor(1, "OWNER", 1L, null, "演示", false));
        when(store.lockOfferForEdit(1, 1)).thenReturn(2L);
        var in = new CommerceManagement.ProductInput(1L,1L,"五次卡","COUNT",59,5,30,true,
                List.of(1L),null,null,null,null,null,null,null);
        assertEquals(400, assertThrows(Fault.class, () -> management.edit(1, in)).status);
        verify(store, never()).updateOffer(any());
    }
}
