import * as PosLoyalty from "@pos_loyalty/../tests/tours/utils/pos_loyalty_util";
import * as ProductScreen from "@point_of_sale/../tests/pos/tours/utils/product_screen_util";
import * as Chrome from "@point_of_sale/../tests/pos/tours/utils/chrome_util";
import * as Dialog from "@point_of_sale/../tests/generic_helpers/dialog_util";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_max_usage_partner_with_point", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            ProductScreen.addOrderline("Desk Organizer", "3"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("AAA Partner 2"),
            PosLoyalty.isRewardButtonHighlighted(true),
            PosLoyalty.claimReward("100% on your order"),
            PosLoyalty.finalizeOrder("Cash", "0"),
            ProductScreen.clickPartnerButton(),
            ProductScreen.clickCustomer("AAA Partner"),
            ProductScreen.addOrderline("Desk Organizer", "3"),
            PosLoyalty.isRewardButtonHighlighted(false),
        ].flat(),
});
