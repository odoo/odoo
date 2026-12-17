import { Component, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";

export class AccessibilityCheckerDialog extends Component {
    static template = "website.AccessibilityCheckerDialog";
    static components = { Dialog };
    props = useProps({
        // A signal, as the page is checked again after each change.
        issueCount: t.function(),
        close: t.function(),
    });

    getSummary() {
        return _t("Issues found: %(count)s. Hover a flag in the page to see each one.", {
            count: this.props.issueCount(),
        });
    }
}
