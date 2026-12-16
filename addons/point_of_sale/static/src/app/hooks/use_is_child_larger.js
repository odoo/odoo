import { signal, useListener } from "@odoo/owl";

export function useIsChildLarger(containerRef) {
    const isLarger = signal(false);
    const maxItems = signal(0);

    const computeSize = () => {
        const el = containerRef();
        if (!el || !el.children.length) {
            return;
        }

        let acc = 0;
        let nbrItems = 0;
        let anyChildLarger = false;
        const containerWidth = el.clientWidth - 10;

        for (const child of el.children) {
            acc += child.clientWidth;
            if (acc < containerWidth) {
                nbrItems++;
            } else {
                anyChildLarger = true;
                break;
            }
        }

        isLarger.set(anyChildLarger);
        maxItems.set(nbrItems);
        if (isLarger()) {
            maxItems.set(Math.max(0, maxItems() - 1));
        }
    };

    useListener(window, "resize", () => {
        computeSize();
    });

    return {
        get isLarger() {
            return isLarger();
        },
        get maxItems() {
            return maxItems();
        },
        reload: () => {
            computeSize();
        },
    };
}
