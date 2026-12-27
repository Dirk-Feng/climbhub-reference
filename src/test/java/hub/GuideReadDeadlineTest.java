package hub;

import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class GuideReadDeadlineTest {
    private MockHttpServletRequest incoming(String until) {
        var request = new MockHttpServletRequest("GET", "/api/public/shops");
        request.addHeader("X-Guide-Read-Until-Ms", until);
        request.addHeader("X-Request-Id", UUID.randomUUID().toString());
        request.addHeader("X-Guide-Read-Id", UUID.randomUUID().toString().replace("-", ""));
        return request;
    }

    @Test void expiredReadsStopBeforeOpeningTheDiscoveryTransaction() {
        var discovery = mock(Discovery.class);
        var controller = new Explore(discovery);
        var request = incoming("1700000000000");
        assertEquals(408, assertThrows(Fault.class, () -> controller.list(null, request,false,false)).status);
        assertEquals(408, assertThrows(Fault.class, () -> controller.one(1, null, request,true,false)).status);
        verifyNoInteractions(discovery);

        // A new request on the same thread is unaffected.
        var ordinary = new MockHttpServletRequest("GET", "/api/public/shops");
        var page = new Explore.Page(java.util.List.of(), false);
        when(discovery.search(null, GuideReadDeadline.NONE)).thenReturn(page);
        assertEquals(page.items(), controller.list(null, ordinary,false,false).getBody());
    }

    @Test void malformedAndUnrelatedHintsAreIgnored() {
        for (String invalid : new String[]{"bad", "-100", "9".repeat(30), "9999999999999"}) {
            assertSame(GuideReadDeadline.NONE, GuideReadDeadline.from(incoming(invalid)));
        }
        var hinted = incoming("1700000000000");
        hinted.setMethod("POST");
        assertSame(GuideReadDeadline.NONE, GuideReadDeadline.from(hinted));
        for (String field : new String[]{"X-Request-Id", "X-Guide-Read-Id"}) {
            var request = incoming("1700000000000");
            request.removeHeader(field);
            assertSame(GuideReadDeadline.NONE, GuideReadDeadline.from(request));
            request.addHeader(field, "caller");
            assertSame(GuideReadDeadline.NONE, GuideReadDeadline.from(request));
        }
    }

    @Test void expiredAfterAdmissionSkipsTheNextBatch() {
        var venues = mock(Venues.class);
        var cache = mock(VenueCache.class);
        var discovery = new Discovery(venues, mock(Commerce.class), cache, new Timebox("2026-06-10T10:00"), mock(Auth.class));
        var deadline = GuideReadDeadline.from(incoming("1700000000000"));
        var filter = new Explore.Visit(null,null,null,null).filter();
        assertEquals(408, assertThrows(Fault.class, () -> discovery.search(filter, deadline)).status);
        verifyNoInteractions(venues, cache);
    }
}
