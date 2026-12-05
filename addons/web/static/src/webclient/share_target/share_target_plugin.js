import { Plugin, useListener, usePlugin, useScope } from "@odoo/owl";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { GlobalBusPlugin } from "@web/core/global_bus_plugin";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { ShareTargetDialog } from "@web/webclient/share_target/share_target_dialog";
import { ShareTargetHooksPlugin } from "@web/webclient/share_target/share_target_hooks_plugin";

export class ShareTargetPlugin extends Plugin {
    #hasShareTargetItems = registry.category("share_target_items").getAll().length > 0;

    #dialog = usePlugin(DialogPlugin);
    #globalBus = usePlugin(GlobalBusPlugin);
    #hooks = usePlugin(ShareTargetHooksPlugin);

    get hasShareTargetItems() {
        return this.#hasShareTargetItems;
    }

    setup() {
        if (this.#hasShareTargetItems) {
            const scope = useScope();
            useListener(
                this.#globalBus.bus,
                "WEB_CLIENT_READY",
                async () => {
                    const files = await this._getShareTargetFiles();
                    if (!scope.isDestroyed()) {
                        this._displayShareTarget(files);
                    }
                },
                { once: true }
            );
        }
    }

    display(files) {
        return this._displayShareTarget(files);
    }

    /**
     * Not `#` private: patched by web_mobile and tests.
     *
     * @private
     */
    _displayShareTarget(files) {
        if (files?.length) {
            this.#dialog.add(ShareTargetDialog, {
                files: Array.from(files),
                close: () => {},
            });
        }
    }

    /**
     * Not `#` private: patched by web_mobile and tests.
     *
     * @private
     * @return {Promise<File[]>}
     */
    async _getShareTargetFiles() {
        return new Promise((resolve) => {
            if (
                !(
                    window.navigator.serviceWorker?.controller &&
                    new URL(window.location).searchParams.get("share_target") === "trigger"
                )
            ) {
                return resolve([]);
            }
            const onmessage = (event) => {
                if (event.data.action === "odoo_share_target_ack") {
                    resolve(event.data.shared_files);
                    window.navigator.serviceWorker.removeEventListener("message", onmessage);
                }
            };
            window.navigator.serviceWorker.addEventListener("message", onmessage);
            window.navigator.serviceWorker.controller.postMessage("odoo_share_target");
        });
    }

    // Hooks now live in ShareTargetHooksPlugin. These pass-throughs keep the
    // former share_target service API, so code that called setHook/callHook on
    // it (including code rewritten by the owl3 upgrade script) keeps working.
    setHook(name, fn) {
        return this.#hooks.setHook(name, fn);
    }

    callHook(name) {
        return this.#hooks.callHook(name);
    }
}

services.add(ShareTargetPlugin);
