import { initScrollShadow } from "@pos_self_order/app/hooks/use_scroll_shadow";

export function useHorizontalScrollShadow(scrollContainerRef, classContainerRef, options = {}) {
    if (!scrollContainerRef || !classContainerRef) {
        return;
    }
    const { threshold = 5 } = options;

    const updateShadows = () => {
        try {
            const scrollEl = scrollContainerRef();
            const classEl = classContainerRef();

            if (!scrollEl || !classEl) {
                return;
            }
            const hasLeft = scrollEl.scrollLeft > 0;
            const hasRight =
                scrollEl.scrollLeft + scrollEl.clientWidth < scrollEl.scrollWidth - threshold;
            classEl.classList.toggle("left-shadow", hasLeft);
            classEl.classList.toggle("right-shadow", hasRight);
            classEl.classList.toggle("has-scroll", scrollEl.clientWidth < scrollEl.scrollWidth);
        } catch {
            // Ignore error
        }
    };

    initScrollShadow(scrollContainerRef, updateShadows, options);
}
