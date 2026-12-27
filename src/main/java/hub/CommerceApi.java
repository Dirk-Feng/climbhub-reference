package hub;

import io.micrometer.core.instrument.MeterRegistry;
import java.util.List;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import hub.Commerce.*;
import hub.CommerceReports.TicketOrder;
import hub.CommerceManagement.*;

@RestController
@RequestMapping("/api")
class CommerceApi {
    private final Commerce catalog;
    private final CommerceManagement management;
    private final CommerceCheckout checkout;
    private final CommerceAdmission admission;
    private final CommerceAnalytics analytics;
    private final CommerceRedeem redeem;
    private final MeterRegistry metrics;

    CommerceApi(Commerce catalog, CommerceManagement management, CommerceCheckout checkout,
                CommerceAdmission admission, CommerceAnalytics analytics, CommerceRedeem redeem, MeterRegistry metrics) {
        this.catalog = catalog;
        this.management = management;
        this.checkout = checkout;
        this.admission = admission;
        this.analytics = analytics;
        this.redeem = redeem;
        this.metrics = metrics;
    }

    @GetMapping("/shops/{shop}/products")
    List<Item> products(@PathVariable long shop) { return catalog.products(shop); }

    @GetMapping("/public/products")
    Page<Item> market(@RequestParam(required=false) Long shopId, @RequestParam(required=false) String type,
                      @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="20") int size) {
        return catalog.products(shopId, type, true, new Window(page, size));
    }

    @GetMapping("/public/products/{id}")
    Item product(@PathVariable long id) { return catalog.item(id, true); }

    @GetMapping("/public/campaigns")
    Page<Campaign> offers(@RequestParam(required=false) Long shopId,
                          @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="20") int size) {
        return catalog.promotions(shopId, true, new Window(page, size));
    }

    @GetMapping("/public/campaigns/{id}")
    Campaign campaign(@PathVariable long id) { return catalog.campaign(id, true); }

    @GetMapping("/campaigns/{id}/eligibility")
    Eligibility eligibility(@PathVariable long id) { return catalog.eligibility(id); }

    @PostMapping("/pay")
    CommerceCheckout.Result pay(@RequestBody CommerceCheckout.Payment in) { return checkout.ordinary(in); }

    @PostMapping("/campaigns/{id}/buy")
    CommerceCheckout.Result buy(@PathVariable long id, @RequestBody CommerceCheckout.Claim in) {
        return admission.buy(id, in);
    }

    @GetMapping("/orders")
    Page<TicketOrder> mine(@RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="20") int size) {
        return analytics.orders(false, null, null, new Window(page, size));
    }

    @GetMapping("/orders/{id}")
    CommerceAnalytics.Detail own(@PathVariable long id) { return analytics.own(id, null); }

    @GetMapping("/orders/request/{request}")
    CommerceAnalytics.Detail result(@PathVariable String request) {
        CommerceCheckout.checkRequest(request);
        return analytics.own(null, request);
    }

    @GetMapping("/wallet")
    Wallet wallet(@RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="50") int size) {
        return catalog.wallet(new Window(page, size));
    }

    @GetMapping("/merchant/{shop}/members")
    List<Customer> members(@PathVariable long shop, @RequestParam(defaultValue="") String q,
                           @RequestParam(defaultValue="ANY") SearchBy by,
                           @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="50") int size) {
        return catalog.members(shop, q, by, new Window(page, size));
    }

    @GetMapping("/merchant/{shop}/verify/{request}")
    CommerceRedeem.ReceiptView receipt(@PathVariable long shop, @PathVariable String request) {
        return redeem.result(shop, request);
    }

    @PostMapping("/merchant/{shop}/verify")
    ResponseEntity<CommerceRedeem.ReceiptView> verify(@PathVariable long shop, @RequestBody CommerceRedeem.Redemption in) {
        var receipt = redeem.verify(shop, in);
        count(receipt.replay() ? "replay" : receipt.retry() ? "retry" : "verify", receipt);
        return ResponseEntity.status(receipt.visit() == null ? 409 : 200).body(receipt);
    }

    @PostMapping("/merchant/{shop}/verify/cancel")
    CommerceRedeem.ReceiptView cancel(@PathVariable long shop, @RequestBody CommerceRedeem.Redemption in) {
        var receipt = redeem.cancel(shop, in);
        count("cancel", receipt);
        return receipt;
    }

    private void count(String operation, CommerceRedeem.ReceiptView receipt) {
        metrics.counter("climbhub.redemption.requests", "operation", operation,
                        "result", receipt.status().name()).increment();
    }

    @PostMapping("/merchant/{shop}/reverse")
    CommerceStore.Visit reverse(@PathVariable long shop, @RequestBody CommerceRedeem.Reversal in) {
        return redeem.reverse(shop, in);
    }

    @GetMapping("/merchant/{shop}/ledger")
    CommerceAnalytics.Ledger ledger(@PathVariable long shop, @RequestParam(defaultValue="1") int orderPage,
                                    @RequestParam(defaultValue="1") int visitPage, @RequestParam(defaultValue="20") int size) {
        return analytics.ledger(shop, new Window(orderPage, size), new Window(visitPage, size));
    }

    @GetMapping("/merchant/{shop}/analytics")
    CommerceAnalytics.Report insights(@PathVariable long shop) { return analytics.report(shop); }

    @GetMapping("/merchant/{shop}/products")
    List<Item> staffProducts(@PathVariable long shop) { return catalog.staffProducts(shop); }

    @PostMapping("/merchant/{shop}/products")
    Item edit(@PathVariable long shop, @RequestBody ProductInput in) { return management.edit(shop, in); }

    @PostMapping("/merchant/{shop}/products/{id}/stock")
    Item inventory(@PathVariable long shop, @PathVariable long id, @RequestBody Inventory in) {
        return management.stock(shop, id, in);
    }

    @GetMapping("/merchant/{shop}/campaigns")
    List<Campaign> staffOffers(@PathVariable long shop) { return catalog.staffCampaigns(shop); }

    @PostMapping("/merchant/{shop}/campaigns")
    Campaign configure(@PathVariable long shop, @RequestBody CampaignInput in) {
        return management.campaign(shop, in);
    }

    @GetMapping("/platform/analytics")
    CommerceAnalytics.Report overview() { return analytics.report(null); }

    @GetMapping("/platform/orders")
    Page<TicketOrder> orders(@RequestParam(required=false) Long shopId, @RequestParam(required=false) Long orderId,
                             @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="20") int size) {
        return analytics.orders(true, shopId, orderId, new Window(page, size));
    }

    @GetMapping("/platform/products")
    Page<Item> platformProducts(@RequestParam(required=false) Long shopId,
                                @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="20") int size) {
        return catalog.products(shopId, null, false, new Window(page, size));
    }

    @GetMapping("/platform/campaigns")
    Page<Campaign> platformOffers(@RequestParam(required=false) Long shopId,
                                  @RequestParam(defaultValue="1") int page, @RequestParam(defaultValue="20") int size) {
        return catalog.promotions(shopId, false, new Window(page, size));
    }

    @PostMapping("/platform/products/{id}")
    Result moderateProduct(@PathVariable long id, @RequestBody Moderation body) {
        return management.moderate(id, false, body);
    }

    @PostMapping("/platform/campaigns/{id}")
    Result moderateCampaign(@PathVariable long id, @RequestBody Moderation body) {
        return management.moderate(id, true, body);
    }
}
