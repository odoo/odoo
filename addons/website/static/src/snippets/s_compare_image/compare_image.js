import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { clamp } from "@web/core/utils/numbers";
import { Interaction } from "@web/public/interaction";

const KEYBOARD_STEP = 1;

export class CompareImage extends Interaction {
    static selector = ".s_compare_image";

    dynamicContent = {
        _root: {
            "t-att-style": () => ({ "--s_compare_image-position": `${this.position}%` }),
        },
        ".s_compare_image_divider": {
            "t-att-aria-valuenow": () => Math.round(this.position),
            "t-att-aria-valuetext": () => {
                const position = Math.round(this.position);
                return _t("%(before)s% before, %(after)s% after", {
                    before: position,
                    after: 100 - position,
                });
            },
            "t-att-aria-orientation": () => (this.isVertical ? "vertical" : "horizontal"),
            "t-on-keydown": this.onKeyDown,
            "t-on-pointerdown": this.onPointerDown,
            "t-on-pointermove": this.onPointerMove,
            "t-on-pointerup.stop": () => (this.dragStart = null),
            "t-on-pointercancel": () => (this.dragStart = null),
        },
    };

    setup() {
        this.position = parseFloat(
            getComputedStyle(this.el).getPropertyValue("--s_compare_image-position")
        );
        this.frameEl = this.el.querySelector(".s_compare_image_frame");
        this.isVertical = this.el.classList.contains("s_compare_image_vertical");
        // The axis along which the divider moves.
        this.axis = this.isVertical
            ? {
                  backKey: "arrowup",
                  forwardKey: "arrowdown",
                  coordinate: "clientY",
                  size: "height",
              }
            : {
                  backKey: "arrowleft",
                  forwardKey: "arrowright",
                  coordinate: "clientX",
                  size: "width",
              };
        // In RTL a horizontal divider is placed from the right edge, so moving
        // it to the right lowers its position.
        this.direction = !this.isVertical && this.el.closest(".o_rtl, [dir='rtl']") ? -1 : 1;
        /** @type {{ position: number, pointer: number, frameSize: number } | null} */
        this.dragStart = null;
    }

    /**
     * @param {number} position in percent
     * @param {number} distance in percent of the frame
     */
    move(position, distance) {
        this.position = clamp(position + this.direction * distance, 0, 100);
    }

    /**
     * @param {KeyboardEvent} ev
     */
    onKeyDown(ev) {
        switch (getActiveHotkey(ev)) {
            case this.axis.backKey:
                this.move(this.position, -KEYBOARD_STEP);
                break;
            case this.axis.forwardKey:
                this.move(this.position, KEYBOARD_STEP);
                break;
            case "home":
                this.position = 0;
                break;
            case "end":
                this.position = 100;
                break;
            default:
                return;
        }
        ev.stopPropagation();
        ev.preventDefault();
    }

    /**
     * @param {PointerEvent} ev
     */
    onPointerDown(ev) {
        if (ev.button !== 0) {
            return;
        }
        ev.currentTarget.setPointerCapture(ev.pointerId);
        this.dragStart = {
            position: this.position,
            pointer: ev[this.axis.coordinate],
            frameSize: this.frameEl.getBoundingClientRect()[this.axis.size],
        };
    }

    /**
     * @param {PointerEvent} ev
     */
    onPointerMove(ev) {
        if (!this.dragStart) {
            return;
        }
        const { position, pointer, frameSize } = this.dragStart;
        this.move(position, ((ev[this.axis.coordinate] - pointer) / frameSize) * 100);
    }
}

registry.category("public.interactions").add("website.compare_image", CompareImage);
