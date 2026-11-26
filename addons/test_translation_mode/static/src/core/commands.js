import { router } from "@web/core/browser/router";
import { registry } from "@web/core/registry";
import { translateMode } from "./mode";

registry.category("command_provider").add("translate_mode", {
    provide: (env, options) => {
        // This is also true when only the session is in translate mode, not the URL.
        const active = translateMode.active;
        const search = options.searchValue.trim().toLowerCase();
        // Outside of debug mode, it is only offered when searched for (e.g. "trans").
        if (!active && !env.debug && !(search && "translate".startsWith(search))) {
            return [];
        }
        const modes = new Set((env.debug || "").split(",").filter(Boolean));
        if (active) {
            modes.delete("translate");
        } else {
            modes.add("translate");
        }
        return [
            {
                action() {
                    router.pushState({ debug: [...modes].join(",") || 0 }, { reload: true });
                },
                category: "debug",
                name: active ? "Deactivate translate mode" : "Activate translate mode",
            },
        ];
    },
});
