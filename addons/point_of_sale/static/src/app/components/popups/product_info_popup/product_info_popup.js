import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useService } from "@web/core/utils/hooks";
import { Component, useProps, t } from "@odoo/owl";
import { SnoozeDialog, stopSnooze } from "./snooze_dialog/snooze_dialog";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";

export class ProductInfoPopup extends Component {
    static template = "point_of_sale.ProductInfoPopup";
    static components = { Dialog };
    props = useProps({
        info: t.object(),
        productTemplate: t.instanceOf(ProductTemplate),
        close: t.function(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = useService("dialog");
        this.activeSnooze = this.pos.interval.watch(
            (now) => this.props.productTemplate.getActiveSnooze(now),
            1000
        );
        this.snoozeCountdown = this.pos.interval.watch((now) => {
            const snooze = this.activeSnooze();
            const countdown = snooze?.getCountdown(now) || "";
            return countdown && snooze.end_time && !this.ui.isSmall()
                ? _t("%s left", countdown)
                : countdown;
        }, 1000);
    }
    searchProduct(productName) {
        this.pos.setSelectedCategory(0);
        this.pos.searchProductWord = productName;
        this.props.close();
    }
    _hasMarginsCostsAccessRights() {
        if (!this.pos.config.is_margins_costs_accessible_to_every_user) {
            return false;
        }
        return ["manager", "cashier"].includes(this.pos.accessRight.loggedCashier._role);
    }
    editProduct() {
        this.pos.editProduct(this.props.productTemplate);
        this.props.close();
    }
    toggleFavorite() {
        this.pos.data.write("product.template", [this.props.productTemplate.id], {
            is_favorite: !this.props.productTemplate.is_favorite,
        });
    }
    get vatLabel() {
        return _t("Tax:");
    }
    get totalVatLabel() {
        return _t("Total Tax:");
    }
    openSnoozeDialog() {
        const snooze = this.activeSnooze();
        if (snooze) {
            stopSnooze(this.pos, snooze);
            return;
        }
        this.dialog.add(SnoozeDialog, {
            values: { type: "product", product_template_id: this.props.productTemplate.id },
        });
    }
    get taxDetails() {
        return this.props.info.productTaxDetails;
    }
}
