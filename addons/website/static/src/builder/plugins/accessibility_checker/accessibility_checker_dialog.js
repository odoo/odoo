import { Component, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class AccessibilityCheckerDialog extends Component {
    static template = "website.AccessibilityCheckerDialog";
    static components = { Dialog };
    props = useProps({
        issueCount: t.number(),
        showFixes: t.boolean(),
        onShowFixesChange: t.function(),
        close: t.function(),
    });

    setup() {
        this.showFixes = signal(this.props.showFixes);
    }

    onShowFixesChange(ev) {
        this.showFixes.set(ev.target.checked);
        this.props.onShowFixesChange(ev.target.checked);
    }
}
