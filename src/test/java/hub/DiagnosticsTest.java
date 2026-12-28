package hub;

import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.http.server.ServletServerHttpResponse;
import static org.junit.jupiter.api.Assertions.*;

class DiagnosticsTest {
    @Test void onlyLabSamplesEmitMeasuredStagesAndNoStateLeaksToNextRequest() {
        var bean = new Diagnostics();
        var res = new ServletServerHttpResponse(new MockHttpServletResponse());
        try (var ignored=Diagnostics.open("untrusted","node")) {
            assertFalse(bean.supports(null,null));
        }
        try (var ignored=Diagnostics.open("00000000-0000-0000-0000-000000000001","node")) {
            bean.beforeBegin(null);
            bean.afterBegin(null,null);
            try (var timing=Diagnostics.stage("sql")) {
                Diagnostics.mark("locked");
            }
            bean.beforeCommit(null);
            bean.afterCommit(null,null);
            bean.beforeBodyWrite("x",null,null,null,null,res);
            String header=res.getHeaders().getFirst("Server-Timing");
            assertNotNull(header);
            for (var name:new String[]{"begin","sql","locked","commit","tx","txend","prepared"})
                assertTrue(header.contains(name+";dur="));
        }
        assertFalse(bean.supports(null,null));
    }
}
