import { Component, signal, t, useProps } from "@odoo/owl";

export class ContrastFixPopover extends Component {
    static template = "website.ContrastFixPopover";
    props = useProps({
        issues: t.array(t.object({ description: t.string(), value: t.string(), fix: t.string() })),
        fixes: t
            .array(
                t.object({
                    label: t.string(),
                    currentColor: t.string(),
                    suggestedColor: t.string(),
                    note: t.string().optional(),
                    onApply: t.function(),
                })
            )
            .optional(() => []),
        hints: t.array(t.string()).optional(() => []),
        // Popover service
        close: t.function(),
    });
    isApplying = signal(false);

    async apply(fix) {
        this.isApplying.set(true);
        try {
            await fix.onApply();
        } finally {
            this.isApplying.set(false);
        }
    }
}
