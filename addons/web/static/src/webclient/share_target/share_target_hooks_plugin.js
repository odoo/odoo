import { Plugin } from "@odoo/owl";
import { services } from "@web/core/services";

/**
 * Lets the share target dialog call hooks set by the selected share target
 * item. Kept apart from ShareTargetPlugin so that the dialog and items can use
 * it without importing ShareTargetPlugin (which imports the dialog).
 */
export class ShareTargetHooksPlugin extends Plugin {
    /** @type {Record<string, () => void>} */
    #hooks = {};

    setHook(name, fn) {
        this.#hooks[name] = fn;
        return () => {
            if (this.#hooks[name] !== fn) {
                return;
            }
            delete this.#hooks[name];
        };
    }

    callHook(name) {
        return this.#hooks[name]?.();
    }
}

services.add(ShareTargetHooksPlugin);
