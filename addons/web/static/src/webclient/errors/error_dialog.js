import { markup } from "@odoo/owl";
import { RedirectWarningDialog } from "@web/core/errors/error_dialogs";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class RedirectWarningDialogWebClient extends RedirectWarningDialog {
    static template = "web.RedirectWarningDialogWebClient";

    setup() {
        super.setup();
        this.actionService = useService("action");
    }

    async onClick() {
        const options = {};
        if (this.additionalContext) {
            options.additionalContext = this.additionalContext;
        }
        if (this.actionId.help) {
            this.actionId.help = markup(this.actionId.help);
        }
        await this.actionService.doAction(this.actionId, options);
        this.props.close();
    }
}

registry
    .category("error_dialogs")
    .add("odoo.exceptions.RedirectWarning", RedirectWarningDialogWebClient, { force: true });
