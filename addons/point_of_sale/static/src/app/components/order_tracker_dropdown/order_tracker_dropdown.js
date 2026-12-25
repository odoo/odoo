import { Component } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";

const filterMapping = {
    NEW: "ACTIVE_ORDERS",
    ONGOING: "ACTIVE_ORDERS",
    DONE: "SYNCED",
};

export class OrderTrackerDropdown extends Component {
    static template = "point_of_sale.OrderTrackerDropdown";
    static components = { Dropdown, DropdownItem };

    setup() {
        this.pos = usePos();
    }
    get externalOrderSummary() {
        return [];
    }
    getClass(type) {
        return "";
    }
    getSearches(type, state, searchTerm) {
        return [{ fieldName: type, searchTerm }];
    }
    // Shared methods used by both Self Order and Urban Piper
    goToOrders(serviceName, state, searchTerm = "") {
        this.pos.navigate("TicketScreen", {
            stateOverride: {
                search: this.getSearches(serviceName, state, searchTerm),
                filter: filterMapping[state],
            },
        });
    }
}
