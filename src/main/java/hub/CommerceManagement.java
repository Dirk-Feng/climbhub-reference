package hub;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.LocalDateTime;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import hub.Commerce.*;
import hub.CommerceStore.Offer;
import hub.CommerceCatalog.Promotion;
import static hub.Fault.*;

@Service
@Transactional
class CommerceManagement {
    private final Auth auth;
    private final CommerceStore store;
    private final CommerceCatalog catalog;
    private final Commerce commerce;

    CommerceManagement(Auth auth, CommerceStore store, CommerceCatalog catalog, Commerce commerce) {
        this.auth = auth;
        this.store = store;
        this.catalog = catalog;
        this.commerce = commerce;
    }

    // Older clients echo product responses. Ignore read-only totals and governance fields.
    record ProductInput(Long id, Long shopId, String name, String type, int price, Integer uses,
                        int days, Boolean enabled, List<Long> shopIds, List<String> shopNames, Long revision,
                        String shopName, Boolean hidden, Integer stock, Integer sold, Integer remaining) {}

    private static void validateOffer(long shop, ProductInput in) {
        if (in.shopId() != null && in.shopId() != shop) throw new Fault(400, "销售门店不一致");
        if (in.name() == null || in.name().isBlank() || in.name().length() > 64)
            throw new Fault(400, "票卡名称需为 1~64 字");
        if (in.price() < 1 || in.price() > 999999 || in.days() < 1 || in.days() > 3650 || in.enabled() == null)
            throw new Fault(400, "请检查售价（1~999999 元）、有效期（1~3650 天）和在售状态");
        boolean valid = switch (in.type()) {
            case "SINGLE" -> Objects.equals(in.uses(), 1);
            case "COUNT" -> in.uses() != null && in.uses() >= 1 && in.uses() <= 1000;
            case "TIME" -> in.uses() == null;
            case null, default -> false;
        };
        if (!valid) throw new Fault(400, "单次票限 1 次，次卡 1~1000 次，时间卡无需次数");
        if (in.shopIds() == null || !in.shopIds().contains(shop) || in.shopIds().size() > 100
                || in.shopIds().size() != new HashSet<>(in.shopIds()).size())
            throw new Fault(400, "请包含销售店，适用店最多 100 家且不可重复");
        if (in.shopIds().stream().anyMatch(Objects::isNull))
            throw new Fault(403, "仅限本经营主体门店");
    }

    public Item edit(long shop, ProductInput in) {
        var actor = auth.shop(shop);
        validateOffer(shop,in);

        long revision=1;
        if (in.id()!=null) {
            Long previous=store.lockOfferForEdit(in.id(),shop);
            if (previous==null) throw new Fault(404,"本店无此票卡");
            check(in.revision()!=null, "缺少票卡版本，请刷新后编辑");
            if (!previous.equals(in.revision())) throw new Fault(409,"票卡已更新，请刷新后编辑");
            revision=previous+1;
        }
        var p = new Offer(in.id()==null ? 0L : in.id(),shop,in.name().strip(),in.type(),in.price(),
                          in.uses(),in.days(),in.enabled(),revision);
        if (in.id()==null) {
            store.insertOffer(p);
            p = new Offer(store.insertedId(),shop,p.name(),p.type(),p.price(),p.uses(),p.days(),p.enabled(),revision);
        } else {
            store.updateOffer(p);
            store.clearScope(p.id());
        }
        // 缺店或跨主体导致插入行数不足，连同商品、版本和旧范围删除一起回滚。
        if (store.assignScope(p.id(),actor.orgId(),in.shopIds()) != in.shopIds().size())
            throw new Fault(403, "仅限本经营主体门店");
        auth.audit("PRODUCT", "shop=" + shop + " product=" + p.id() + " price=" + p.price() + " enabled=" + p.enabled());
        return commerce.item(p.id(), false);
    }

    record Inventory(@JsonProperty(required=true) Integer stock, long revision) {}

    public Item stock(long shop, long id, Inventory change) {
        auth.shop(shop);
        var p = catalog.lockProduct(id, shop);
        if (p == null) throw new Fault(404, "本店无此商品");
        if (p.revision() != change.revision()) throw new Fault(409, "商品已更新，请刷新");
        check(change.stock() == null || (change.stock() >= p.sold() && change.stock() <= 1_000_000),
              "普通总配额不能低于已售张数，上限 100 万张");
        catalog.inventory(id, change.stock());
        auth.audit("调整库存", "shop=" + shop + " product=" + id + " stock=" + change.stock());
        return commerce.item(id, false);
    }

    record CampaignInput(Long id, Long revision, long productId, String title, int price, LocalDateTime start,
                         LocalDateTime end, int stock, int limitPerUser, Boolean enabled) {}

    public Campaign campaign(long shop, CampaignInput in) {
        auth.shop(shop);
        check(in.enabled() != null && in.start() != null && in.end() != null && in.start().isBefore(in.end())
                && in.start().getNano() == 0 && in.end().getNano() == 0, "活动需有效起止时间和上架状态");
        check(in.stock() > 0 && in.stock() <= 1_000_000, "活动总配额需为 1~100 万张");
        check(in.limitPerUser() >= 1 && in.limitPerUser() <= 20, "限购需为 1 至 20 张");
        var p = catalog.lockProduct(in.productId(), shop);
        if (p == null) throw new Fault(404, "本店无此商品");
        check(in.price() > 0 && in.price() <= 999999 && (!in.enabled() || in.price() <= p.price()), "在售活动价不能超过商品原价");
        var offer = new Promotion(in.id() == null ? 0 : in.id(), p.id(), required(in.title(), 64), in.price(),
                in.start(), in.end(), in.stock(), 0, in.limitPerUser(), 0, in.enabled(), false);
        long id;
        if (in.id() == null) {
            catalog.create(offer);
            id = store.insertedId();
        } else {
            id = in.id();
            var old = catalog.lockPromotion(id, p.id());
            if (old == null) throw new Fault(404, "本店商品无此活动，已建活动不能更换商品");
            if (!Objects.equals(old.revision(), in.revision())) throw new Fault(409, "活动已更新，请刷新");
            check(offer.stock() >= old.sold(), "总配额不能小于已售数量");
            check(old.sold() == 0 || (old.price() == offer.price() && old.start().equals(offer.start())
                    && old.limitPerUser() == offer.limitPerUser()), "已有订单，不能更改价格、开售时间或限购");
            catalog.edit(offer);
        }
        auth.audit("管理活动", "shop=" + shop + " campaign=" + id + " enabled=" + in.enabled()
                + " stock=" + in.stock() + " price=" + in.price());
        return commerce.campaign(id, false);
    }

    record Moderation(Boolean hidden, String reason) {}
    record Result(boolean ok) {}

    public Result moderate(long id, boolean campaign, Moderation change) {
        auth.require("PLATFORM");
        check(change.hidden() != null, "请指定隐藏或恢复");
        String reason = required(change.reason(), 160);
        int count = campaign ? catalog.moderateCampaign(id, change.hidden()) : catalog.moderateProduct(id, change.hidden());
        if (count != 1) throw new Fault(404, "记录不存在");
        auth.audit(campaign ? "活动治理" : "商品治理", "id=" + id + " hidden=" + change.hidden() + " " + reason);
        return new Result(true);
    }
}
