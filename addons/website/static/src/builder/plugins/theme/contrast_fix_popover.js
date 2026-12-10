import { Component, signal, t, useProps } from "@odoo/owl";

export class ContrastFixPopover extends Component {
    static template = "website.ContrastFixPopover";
    props = useProps({
        issues: t.array(t.string()),
        currentColor: t.string().optional(),
        suggestedColor: t.string().optional(),
        hints: t.array(t.string()).optional(() => []),
        onApply: t.function().optional(),
        // Popover service
        close: t.function(),
    });
    isApplying = signal(false);

    async apply() {
        this.isApplying.set(true);
        try {
            await this.props.onApply();
        } finally {
            this.isApplying.set(false);
        }
    }
}
