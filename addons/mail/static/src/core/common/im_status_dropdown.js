import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, usePlugin } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { ImStatus } from "./im_status";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { rpc } from "@web/core/network/rpc";

export class ImStatusDropdown extends Component {
    static components = { Dropdown, DropdownItem, ImStatus };
    static template = "mail.ImStatusDropdown";

    setup() {
        this.store = usePlugin(StorePlugin);
        this.ui = usePlugin(UIPlugin);
        this.readableImStatusByCode = {
            online: _t("Online"),
            away: _t("Away"),
            busy: _t("Do Not Disturb"),
            offline: _t("Offline"),
        };
    }

    setManualImStatus(status) {
        this.store.self_user.forceImStatus(status);
        rpc("/mail/set_manual_im_status", { status });
    }

    /** @param {string} text new status message, empty to clear it */
    setStatusMessage(text) {
        text = text.trim();
        this.store.self_user.status_message = text;
        rpc("/mail/set_status_message", { text });
    }

    get readableImStatus() {
        const imStatus = this.store.self_user.imStatusUI || "offline";
        return this.readableImStatusByCode[imStatus];
    }
}

export function imStatusItem() {
    return {
        type: "component",
        contentComponent: ImStatusDropdown,
        sequence: 45,
    };
}

registry.category("user_menuitems").add("im_status", imStatusItem);
