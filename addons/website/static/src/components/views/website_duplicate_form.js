import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { formView } from "@web/views/form/form_view";

export class WebsiteDuplicateFormController extends formView.Controller {
    getStaticActionMenuItems() {
        const menuItems = super.getStaticActionMenuItems();
        const isAvailable = menuItems.duplicate.isAvailable;
        menuItems.duplicate.isAvailable = () => isAvailable() && user.isSystem;
        return menuItems;
    }

    async duplicateRecord() {
        this.dialogService.add(ConfirmationDialog, {
            title: _t("Duplicate Website"),
            body: _t(
                "The domain, API keys, analytics settings, CDN and custom code are not copied. Please configure them separately on the new website."
            ),
            confirmLabel: _t("Duplicate"),
            confirm: () => super.duplicateRecord(),
            cancel: () => {},
        });
    }
}

export const WebsiteDuplicateFormView = {
    ...formView,
    Controller: WebsiteDuplicateFormController,
};

registry.category("views").add("website_duplicate_form", WebsiteDuplicateFormView);
