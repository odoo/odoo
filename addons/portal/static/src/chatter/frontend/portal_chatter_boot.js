import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { loadBundle } from "@web/core/assets";
import { router } from "@web/core/browser/router";
import { memoize } from "@web/core/utils/functions";

odoo.portalChatterReady = Promise.withResolvers();

const loadChatter = memoize(() => loadBundle("portal.assets_chatter"));

export class PortalChatterBoot extends Interaction {
    static selector = ".o_portal_chatter";

    start() {
        let observer;
        // The chatter itself scrolls to the message to highlight, once loaded.
        if (this.el.dataset.load_when_visible && !router.current.highlight_message_id) {
            // Defer the boot until the container is close to the viewport.
            observer = new IntersectionObserver(
                ([entry]) => {
                    if (entry.isIntersecting) {
                        observer.disconnect();
                        this.boot();
                    }
                },
                { rootMargin: "200px 0px" }
            );
        } else {
            // Defer the boot until the container is laid out.
            observer = new ResizeObserver(() => {
                if (this.el.getClientRects().length) {
                    observer.disconnect();
                    this.boot();
                }
            });
        }
        observer.observe(this.el);
        this.registerCleanup(() => observer.disconnect());
    }

    boot() {
        const root = document.createElement("div");
        root.setAttribute("id", "chatterRoot");
        this.el.appendChild(root);
        loadChatter();
    }
}

registry.category("public.interactions").add("portal.chatter.boot", PortalChatterBoot);
