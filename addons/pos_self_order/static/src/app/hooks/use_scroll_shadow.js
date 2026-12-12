import { onMounted, onPatched, onWillUnmount, proxy } from "@odoo/owl";
import { debounce } from "@web/core/utils/timing";

export function useScrollShadow(scrollContainerRef, options = {}) {
    if (!scrollContainerRef) {
        return;
    }

    const { threshold = 5 } = options;
    const shadows = proxy({ top: 0, bottom: 0 });

    const updateShadows = () => {
        try {
            const el = scrollContainerRef();
            if (!el) {
                return;
            }
            const { scrollTop, scrollHeight, clientHeight } = el;
            shadows.top = scrollTop > 0;
            shadows.bottom = scrollTop + clientHeight < scrollHeight - threshold;
        } catch {
            // Ignore error
        }
    };

    initScrollShadow(scrollContainerRef, updateShadows, options);
    return shadows;
}

export function initScrollShadow(scrollContainerRef, updateFn, options = {}) {
    if (!scrollContainerRef) {
        return;
    }
    const { resizeDebounce = 100 } = options;
    let scheduled = false;

    const handleScroll = () => {
        if (!scheduled) {
            scheduled = true;
            requestAnimationFrame(() => {
                scheduled = false;
                updateFn();
            });
        }
    };

    const debouncedResize = debounce(handleScroll, resizeDebounce);

    onMounted(() => {
        try {
            const el = scrollContainerRef();
            if (!el) {
                return;
            }
            el.addEventListener("scroll", handleScroll);
            window.addEventListener("resize", debouncedResize);
            updateFn();
        } catch {
            // Ignore error
        }
    });

    onPatched(updateFn);

    onWillUnmount(() => {
        try {
            scrollContainerRef()?.removeEventListener("scroll", handleScroll);
            window.removeEventListener("resize", debouncedResize);
        } catch {
            // Ignore error
        }
    });
}
