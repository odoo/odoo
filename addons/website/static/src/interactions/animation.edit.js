import { Animation } from "./animation";
import { registry } from "@web/core/registry";

/**
 * Elements whose animation changed: their restarted interaction previews it.
 */
const changedEls = new WeakSet();

const AnimationEdit = (I) =>
    class extends I {
        setup() {
            super.setup();
            // Only adding or changing an animation plays it, to preview it.
            // Entering edit mode or restarting the interactions (e.g. after a
            // theme change) shows the others at rest, as after their animation,
            // so that they are not hidden during their "Start After" delay.
            const isAdded = this.services.website_edit.callShared(
                "animateOption",
                "consumeAddedAnimation",
                this.el
            );
            const isChanged = changedEls.delete(this.el);
            this.isAtRest = !isAdded && !isChanged && !this.isAnimateOnScroll;
            this.isAnimated = this.isAtRest;
        }

        start() {
            if (this.isAtRest) {
                return;
            }
            if (!this.el.closest(".dropdown")) {
                return super.start();
            }
            // Outside edit mode, animations inside dropdowns are not played by
            // this interaction. In edit mode, play the animation when the
            // dropdown is open so that changing an animation option previews
            // it (e.g. inside a mega menu).
            if (this.el.closest(".dropdown-menu.show")) {
                this.resetAnimation();
                this.updateContent();
                this.startAnimation();
            }
        }

        shouldStop() {
            const shouldStop = super.shouldStop();
            if (!shouldStop && !this.el.closest(".dropdown")) {
                // The configuration did not change, but the edit may have
                // moved the element (e.g. a padding change) or changed the
                // scroll zone of an "On Scroll" animation: update it, as on
                // scroll. This is called while the interactions are being
                // refreshed, so wait for the refresh to end.
                this.waitForTimeout(this.scrollWebsiteAnimate, 0);
            }
            if (shouldStop) {
                changedEls.add(this.el);
            }
            return shouldStop;
        }

        scrollWebsiteAnimate() {
            // An animation shown at rest is not played on scroll either.
            if (!this.isAtRest) {
                return super.scrollWebsiteAnimate();
            }
        }

        destroy() {
            // We remove the "o_animate_preview" class here because it is added
            // when an animation is selected in the options, and the "Animation"
            // interaction considers it as part of the initial state. We remove
            // it here because otherwise it is added back when exiting edit
            // mode.
            this.el.classList.remove("o_animate_preview");
        }

        getConfigurationSnapshot() {
            // Restart only when changes affect animation behavior. Content
            // edits and unrelated parent option previews must not replay the
            // animation. The position, scroll zone and "In"/"Out" setting of an
            // "On Scroll" animation are read on each update (see shouldStop),
            // so they do not require a restart.
            const { classList, style } = this.el;
            const isAnimateOnScroll = classList.contains("o_animate_on_scroll");
            return JSON.stringify({
                animationClasses: [...classList]
                    .filter((className) => className.startsWith("o_anim_"))
                    .sort(),
                intensity: style.getPropertyValue("--wanim-intensity"),
                // The "On Scroll" animation delay is set by the interaction.
                animationDelay: isAnimateOnScroll ? undefined : style.animationDelay,
                animationDuration: style.animationDuration,
                isAnimateOnScroll,
            });
        }
    };

registry.category("public.interactions.edit").add("website.animation", {
    Interaction: Animation,
    mixin: AnimationEdit,
});
