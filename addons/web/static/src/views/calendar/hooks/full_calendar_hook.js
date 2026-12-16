import { useComponent, useRef } from "@web/owl2/utils";
import { loadBundle } from "@web/core/assets";

import { onMounted, onPatched, onWillStart, onWillUnmount } from "@odoo/owl";

// FullCalendar caches these options beyond the component's life
const UNBOUND_PARAMS = new Set(["weekNumberCalculation"]);

export function useFullCalendar(refName, params) {
    const component = useComponent();
    const ref = useRef(refName);
    let instance = null;

    function boundParams() {
        const newParams = {};
        for (const key in params) {
            const value = params[key];
            newParams[key] =
                typeof value === "function" && !UNBOUND_PARAMS.has(key)
                    ? value.bind(component)
                    : value;
        }
        return newParams;
    }

    onWillStart(async () => await loadBundle("web.fullcalendar_lib"));

    onMounted(() => {
        try {
            instance = new FullCalendar.Calendar(ref.el, boundParams());
            instance.render();
        } catch (e) {
            throw new Error(`Cannot instantiate FullCalendar\n${e.message}`);
        }
    });

    onPatched(() => {
        instance.refetchEvents();
        instance.setOption("weekends", component.props.isWeekendVisible);
        if (params.weekNumbers && component.props.model.scale === "year") {
            instance.destroy();
            instance.render();
        }
    });
    onWillUnmount(() => {
        instance.destroy();
    });

    return {
        get api() {
            return instance;
        },
        get el() {
            return ref.el;
        },
    };
}
