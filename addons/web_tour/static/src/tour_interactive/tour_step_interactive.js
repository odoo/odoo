import * as hoot from "@odoo/hoot-dom";
import { TourStep } from "@web_tour/tour_step";
import { TourAction } from "@web_tour/tour_interactive/tour_action";
import { pointerState } from "@web_tour/tour_pointer/tour_pointer";

export class TourStepInteractive extends TourStep {
    /**
     * Splits this step's `run` into the individual sub-actions (e.g. `drag_and_drop`
     * → "drag" then "drop") that {@link TourInteractive} plays one real DOM event at
     * a time.
     * @returns {TourAction[]}
     */
    get actions() {
        const actions = [];
        const addAction = (event, anchor) => {
            actions.push(new TourAction({ step: this, event, anchor }));
        };

        if (!this.run || typeof this.run === "function") {
            addAction("warn", this.trigger);
            return actions;
        }

        for (const todo of this.run.split("&&")) {
            const m = String(todo)
                .trim()
                .match(/^(?<action>\w*) *\(? *(?<arguments>.*?)\)?$/);

            let action = m.groups?.action;
            const anchor = m.groups?.arguments || this.trigger;

            if (action === "drag_and_drop") {
                addAction("drag", this.trigger);
                action = "drop";
            }

            addAction(action, ["edit", "editor"].includes(action) ? this.trigger : anchor);
        }

        return actions;
    }

<<<<<<< 5edfcde6225b26bdd330a15b7d01d9fa84307085
||||||| 36ade4b2b4e7af8d47f3a285f39943404b6a339f
    getStepContent(action, anchor) {
        if (action === "click") {
            return _t("Click on element");
        } else if (action === "edit") {
            return _t("Edit element");
        } else if (action === "drag_and_drop") {
            return _t("Drag element");
        } else if (action === "press") {
            return _t("Press %s", anchor);
        } else if (action === "hover") {
            return _t("Hover element");
        }
        return ``;
    }

    /**
     * Resolves the trigger element for one of this step's actions: applies the
     * same rules as {@link TourStep.findTrigger} (modal/overlay stacking,
     * UI-blocked, enabled, parent frame readiness, ...), then maps it to the
     * actual element to listen on for that action's event.
     * @param {string} trigger
     * @param {string} event
     * @returns {HTMLElement}
     */
    findTrigger(trigger, event) {
        const el = super.findTrigger(trigger);
        if (!el || el === true) {
            return undefined;
        }

        if (event === "drag") {
            // jQuery-ui draggable triggers 'drag' events on the .ui-draggable element,
            // but the tip is attached to the .ui-draggable-handle element which may
            // be one of its children (or the element itself
            return (
                el.closest(
                    ".ui-draggable, .o_draggable, .o_we_draggable, .o-draggable, [draggable='true']"
                ) || el
            );
        }
        if (event === "input" && !["textarea", "input"].includes(el.tagName.toLowerCase())) {
            return el.closest("[contenteditable='true']");
        }
        if (event === "sort") {
            // when an element is dragged inside a sortable container (with classname
            // 'ui-sortable'), jQuery triggers the 'sort' event on the container
            return el.closest(".ui-sortable, .o_sortable");
        }
        return el;
    }

=======
    getStepContent(action, anchor) {
        if (action === "click") {
            return `Click on element`;
        } else if (action === "edit") {
            return `Edit element`;
        } else if (action === "drag_and_drop") {
            return `Drag element`;
        } else if (action === "press") {
            return `Press ${anchor}`;
        } else if (action === "hover") {
            return `Hover element`;
        }
        return ``;
    }

    /**
     * Resolves the trigger element for one of this step's actions: applies the
     * same rules as {@link TourStep.findTrigger} (modal/overlay stacking,
     * UI-blocked, enabled, parent frame readiness, ...), then maps it to the
     * actual element to listen on for that action's event.
     * @param {string} trigger
     * @param {string} event
     * @returns {HTMLElement}
     */
    findTrigger(trigger, event) {
        const el = super.findTrigger(trigger);
        if (!el || el === true) {
            return undefined;
        }

        if (event === "drag") {
            // jQuery-ui draggable triggers 'drag' events on the .ui-draggable element,
            // but the tip is attached to the .ui-draggable-handle element which may
            // be one of its children (or the element itself
            return (
                el.closest(
                    ".ui-draggable, .o_draggable, .o_we_draggable, .o-draggable, [draggable='true']"
                ) || el
            );
        }
        if (event === "input" && !["textarea", "input"].includes(el.tagName.toLowerCase())) {
            return el.closest("[contenteditable='true']");
        }
        if (event === "sort") {
            // when an element is dragged inside a sortable container (with classname
            // 'ui-sortable'), jQuery triggers the 'sort' event on the container
            return el.closest(".ui-sortable, .o_sortable");
        }
        return el;
    }

>>>>>>> 582a6438f4c323b9e2f1539b1084db11dd56ebbb
    /**
     * Performs this step's action automatically, the same way an automatic
     * tour would (through {@link TourHelpers}), instead of waiting for a real user
     * interaction. The tour pointer is still resolved and displayed exactly as it
     * would be for a human, so this exercises the actual anchor-finding logic used
     * by onboarding tours. Called once per step by {@link TourInteractive.playRobot}.
     */
    async doAction() {
        try {
            await hoot.waitFor(".o_tour_pointer", { timeout: this.timeout || 10000 });
        } catch {
            console.error(this.error.join("\n"));
            this.tour.robotStep = null;
            return;
        }
        if (this.tour.config.stepDelay > 0) {
            await hoot.delay(this.tour.config.stepDelay);
        }
        if (!pointerState.trigger?.isConnected) {
            this.tour.robotStep = null;
            this.tour.anchorEl = undefined;
            this.tour.updatePointer();
            return;
        }
        if (pointerState.trigger.disabled) {
            try {
                await hoot.waitUntil(() => !pointerState.trigger?.disabled, { timeout: 10000 });
            } catch {
                this.tour.robotStep = null;
                return;
            }
            if (this.tour.currentAction.step !== this || !pointerState.trigger?.isConnected) {
                return;
            }
        }
        await super.doAction(pointerState.trigger);
    }
}
