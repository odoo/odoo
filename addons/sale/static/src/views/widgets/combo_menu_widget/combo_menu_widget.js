import { Component, onWillStart, useProps } from "@odoo/owl";
import { openComboConfigurator } from "@sale/components/combo_configurator/combo_configurator_utils";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

export class ComboMenuWidget extends Component {
    static template = "sale.ComboMenuWidget";
    static components = { Dropdown, DropdownItem };
    props = useProps(standardWidgetProps);

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");

        onWillStart(async () => {
            this.comboProducts = await this.orm
                .searchRead("product.product", [["type", "=", "combo"]], ["id", "display_name"])
                .catch((error) => {
                    if (error instanceof ConnectionLostError) {
                        return [];
                    }
                    throw error;
                });
        });
    }

    get orderLineList() {
        return this.props.record.data.order_line;
    }

    async onComboProductSelected(product) {
        const comboLineRecord = await this.orderLineList.addNewRecord({
            mode: "readonly",
            context: { default_product_id: product.id },
        });

        await openComboConfigurator({ dialog: this.dialog, comboLineRecord, edit: false });
    }
}

export const comboMenuWidget = {
    component: ComboMenuWidget,
};

registry.category("view_widgets").add("combo_menu", comboMenuWidget);
