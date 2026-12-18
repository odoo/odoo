import { registry } from "@web/core/registry";
import { BlockHover } from "./block_hover";

const BlockHoverEdit = (I) =>
    class extends I {
        dynamicContent = {
            ...this.dynamicContent,
            _root: {
                ...this.dynamicContent._root,
                "t-on-transitionrun.noUpdate": this.onTransformTransition,
                "t-on-transitionend.noUpdate": this.onTransformTransition,
                "t-on-transitioncancel.noUpdate": this.onTransformTransition,
            },
        };

        setup() {
            super.setup();
            this.isTransitioning = false;
            this.isRefreshingOverlays = false;
        }

        getConfigurationSnapshot() {
            // The effect is configured in CSS only, and a change of effect is
            // handled by the selector check of shouldStop: a restart, e.g. on
            // each content edit, would only drop the hover under the pointer.
            return "";
        }

        /**
         * The builder overlays follow the block while its hover effect moves
         * it: they are refreshed at each frame of the transition, as a
         * transform does not resize the block.
         *
         * @param {TransitionEvent} ev
         */
        onTransformTransition(ev) {
            if (ev.target !== this.el || ev.propertyName !== "transform") {
                return;
            }

            this.isTransitioning = ev.type === "transitionrun";
            if (!this.isRefreshingOverlays) {
                this.refreshOverlays();
            }
        }

        refreshOverlays() {
            this.services.website_edit.callShared("builderOverlay", "refreshOverlays");
            this.isRefreshingOverlays = this.isTransitioning;
            if (this.isRefreshingOverlays) {
                this.waitForAnimationFrame(this.refreshOverlays);
            }
        }
    };

registry.category("public.interactions.edit").add("website.block_hover", {
    Interaction: BlockHover,
    mixin: BlockHoverEdit,
});
