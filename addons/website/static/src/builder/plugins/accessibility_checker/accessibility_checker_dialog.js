import { Component, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class AccessibilityCheckerDialog extends Component {
    static template = "website.AccessibilityCheckerDialog";
    static components = { Dialog };
    props = useProps({
        // A signal, as the page is checked again after each change.
        issueCount: t.function(),
        close: t.function(),
    });
}
