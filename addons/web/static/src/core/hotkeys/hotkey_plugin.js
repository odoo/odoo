import { registry } from "../registry";
import { browser } from "../browser/browser";
import { getVisibleElements } from "../utils/ui";
import { onWillDestroy, Plugin, usePlugin } from "@odoo/owl";
import { services } from "@web/core/services";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { AUTHORIZED_KEYS, getActiveHotkey, isEditableTarget, MODIFIERS } from "./hotkey_utils";

/**
 * @typedef {(context: { area: HTMLElement, target: EventTarget }) => void} HotkeyCallback
 *
 * @typedef {Object} HotkeyOptions
 * @property {boolean} [allowRepeat]
 *  allow registration to perform multiple times when hotkey is held down
 * @property {boolean} [bypassEditableProtection]
 *  if true the hotkey service will call this registration
 *  even if an editable element is focused
 * @property {boolean} [global]
 *  allow registration to perform no matter the UI active element
 * @property {() => HTMLElement} [area]
 *  adds a restricted operating area for this hotkey
 * @property {(target: HTMLElement) => boolean} [isAvailable]
 *  adds a validation before calling the hotkey registration's callback
 * @property {() => HTMLElement} [withOverlay]
 *  provides the element on which the overlay should be displayed
 *  Please note that if provided the hotkey will only work with
 *  the overlay access key, similarly to all [data-hotkey] DOM attributes.
 *
 * @typedef {HotkeyOptions & {
 *  hotkey: string,
 *  callback: HotkeyCallback,
 *  activeElement: HTMLElement,
 * }} HotkeyRegistration
 *
 * @typedef {{
 *  hotkey: string,
 *  activeElement: HTMLElement,
 *  isRepeated: boolean,
 *  target: EventTarget,
 *  shouldProtectEditable: boolean,
 * }} HotkeyDispatchInfo
 */

export class HotkeyPlugin extends Plugin {
    #ui = usePlugin(UIPlugin);
    /** @type {Map<number, HotkeyRegistration>} */
    #registrations = new Map();
    #nextToken = 0;
    #overlaysVisible = false;
    // Be aware that all odoo hotkeys are designed with this modifier in mind, so
    // changing the overlay modifier may conflict with some shortcuts.
    overlayModifier = "alt";
    /** @type {[EventTarget, string, Function][]} */
    #listeners = [];

    setup() {
        this.#addListeners(browser);
        onWillDestroy(() => this.#removeListeners());
    }

    #addListeners(target) {
        this.#addListener(target, "keydown", this.#onKeydown);
        this.#addListener(target, "keyup", this.#removeHotkeyOverlays);
        this.#addListener(target, "blur", this.#removeHotkeyOverlays);
        this.#addListener(target, "click", this.#removeHotkeyOverlays);
    }

    #addListener(target, type, listener) {
        target.addEventListener(type, listener);
        this.#listeners.push([target, type, listener]);
    }

    #removeListeners() {
        for (const [target, type, listener] of this.#listeners) {
            target.removeEventListener(type, listener);
        }
        this.#listeners = [];
    }

    /**
     * Handler for keydown events.
     * Verifies if the keyboard event can be dispatched or not.
     * Rules sequence to forbid dispatching :
     * - UI is blocked
     * - the pressed key is not whitelisted
     *
     * @param {KeyboardEvent} event
     */
    #onKeydown = (event) => {
        if (event.code && event.code.indexOf("Numpad") === 0 && /^\d$/.test(event.key)) {
            // Ignore all number keys from the Keypad because of a certain input method
            // of (advance-)ASCII characters on Windows OS: ALT+[numerical code from keypad]
            // See https://support.microsoft.com/en-us/office/insert-ascii-or-unicode-latin-based-symbols-and-characters-d13f58d3-7bcb-44a7-a4d5-972ee12e50e0#bm1
            return;
        }

        const hotkey = getActiveHotkey(event);
        if (!hotkey) {
            return;
        }
        const activeElement = this.#ui.activeElement();
        const isBlocked = this.#ui.isBlocked();

        // Do not dispatch if UI is blocked
        if (isBlocked) {
            return;
        }

        // Replace all [accesskey] attrs by [data-hotkey] on all elements.
        // This is needed to take over on the default accesskey behavior
        // and also to avoid any conflict with it.
        const elementsWithAccessKey = document.querySelectorAll("[accesskey]");
        for (const el of elementsWithAccessKey) {
            if (el instanceof HTMLElement) {
                el.dataset.hotkey = el.accessKey;
                el.removeAttribute("accesskey");
            }
        }

        // Special case: open hotkey overlays
<<<<<<< d41e215dbad9433b21bd8519347ee596ed17ee8f
        if (!this.#overlaysVisible && hotkey === this.overlayModifier) {
            if (this.#addHotkeyOverlays(activeElement)) {
||||||| 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
        if (!this.overlaysVisible && hotkey === this.overlayModifier) {
            if (this.addHotkeyOverlays(activeElement)) {
=======
        if (!this.overlaysVisible && hotkey === this.overlayModifier) {
            if (this.addHotkeyOverlays(activeElement, event.target)) {
>>>>>>> b959c8b2313f2d1427c626685ed3ed3666cd0e4a
                event.preventDefault();
            }
            return;
        }

        // Is the pressed key NOT whitelisted ?
        const singleKey = hotkey.split("+").pop();
        if (!AUTHORIZED_KEYS.includes(singleKey)) {
            return;
        }

<<<<<<< d41e215dbad9433b21bd8519347ee596ed17ee8f
        // Protect any editable target that does not explicitly accept hotkeys
        // NB: except for ESC, which is always allowed as hotkey in editables.
        const targetIsEditable = isEditableTarget(event.target);
        const shouldProtectEditable =
            targetIsEditable && !event.target.dataset.allowHotkeys && singleKey !== "escape";

||||||| 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
        // Protect any editable target that does not explicitly accept hotkeys
        // NB: except for ESC, which is always allowed as hotkey in editables.
        const targetIsEditable =
            event.target instanceof HTMLElement &&
            (/input|textarea/i.test(event.target.tagName) || event.target.isContentEditable) &&
            !event.target.matches("input[type=checkbox], input[type=radio]");
        const shouldProtectEditable =
            targetIsEditable && !event.target.dataset.allowHotkeys && singleKey !== "escape";

=======
>>>>>>> b959c8b2313f2d1427c626685ed3ed3666cd0e4a
        // Finally, prepare and dispatch.
        const infos = {
            activeElement,
            hotkey,
            isRepeated: event.repeat,
            target: event.target,
            // Protect any editable target that does not explicitly accept hotkeys
            // NB: except for ESC, which is always allowed as hotkey in editables.
            shouldProtectEditable: this.blocksHotkeys(event.target) && singleKey !== "escape",
        };
        const dispatched = this.#dispatch(infos);
        if (dispatched) {
            // Only if event has been handled.
            // Purpose: prevent browser defaults
            event.preventDefault();
            // Purpose: stop other window keydown listeners (e.g. home menu)
            event.stopImmediatePropagation();
        }

        // Finally, always remove overlays at that point
        if (this.#overlaysVisible) {
            this.#removeHotkeyOverlays();
            event.preventDefault();
        }
    };

    /**
     * Dispatches an hotkey to first matching registration.
     * Registrations are iterated in following order:
     * - priority to all registrations done through the hotkeyService.add()
     *   method (NB: in descending order of insertion = newer first)
     * - then all registrations done through the DOM [data-hotkey] attribute
     *
     * @param {HotkeyDispatchInfo} infos
     * @returns {boolean} true if has been dispatched
     */
<<<<<<< d41e215dbad9433b21bd8519347ee596ed17ee8f
    #dispatch(infos) {
        const { activeElement, hotkey, isRepeated, target, shouldProtectEditable } = infos;

||||||| 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
    dispatch(infos) {
        const { activeElement, hotkey, isRepeated, target, shouldProtectEditable } = infos;

=======
    dispatch(infos) {
>>>>>>> b959c8b2313f2d1427c626685ed3ed3666cd0e4a
        // Prepare registrations and the common filter
<<<<<<< d41e215dbad9433b21bd8519347ee596ed17ee8f
        const reversedRegistrations = Array.from(this.#registrations.values()).reverse();
        const domRegistrations = this.#getDomRegistrations(hotkey, activeElement);
||||||| 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
        const reversedRegistrations = Array.from(this.registrations.values()).reverse();
        const domRegistrations = this.getDomRegistrations(hotkey, activeElement);
=======
        const reversedRegistrations = Array.from(this.registrations.values()).reverse();
        const domRegistrations = this.getDomRegistrations(infos.hotkey, infos.activeElement);
>>>>>>> b959c8b2313f2d1427c626685ed3ed3666cd0e4a
        const allRegistrations = reversedRegistrations.concat(domRegistrations);

        // Find all candidates
        const candidates = allRegistrations.filter((reg) => this.canDispatch(reg, infos));

        // First candidate
        let winner = candidates.shift();
        if (winner && winner.area) {
            // If there is an area, find the closest one
            for (const candidate of candidates.filter((c) => Boolean(c.area))) {
                if (candidate.area() && winner.area().contains(candidate.area())) {
                    winner = candidate;
                }
            }
        }

        // Dispatch actual hotkey to the matching registration
        if (winner) {
            winner.callback({
                area: winner.area && winner.area(),
                target: infos.target,
            });
            return true;
        }
        return false;
    }

    /**
     * Whether the given registration would be triggered by the hotkey described
     * by `infos`.
     *
     * @param {HotkeyRegistration} registration
     * @param {HotkeyDispatchInfo} infos
     * @returns {boolean}
     * @private
     */
    canDispatch(registration, infos) {
        const { activeElement, hotkey, isRepeated, target, shouldProtectEditable } = infos;
        return (
            registration.hotkey === hotkey &&
            (registration.allowRepeat || !isRepeated) &&
            (registration.bypassEditableProtection || !shouldProtectEditable) &&
            (registration.global || registration.activeElement === activeElement) &&
            (!registration.isAvailable || registration.isAvailable(target)) &&
            (!registration.area ||
                (target && registration.area() && registration.area().contains(target)))
        );
    }

    /**
     * Whether the target is an editable element (input, textarea, contenteditable) that
     * hasn't opted in to hotkeys with data-allow-hotkeys.
     *
     * @param {EventTarget} target
     * @returns {boolean}
     * @private
     */
    blocksHotkeys(target) {
        return (
            target instanceof HTMLElement &&
            (/input|textarea/i.test(target.tagName) || target.isContentEditable) &&
            !target.matches("input[type=checkbox], input[type=radio]") &&
            !target.dataset.allowHotkeys
        );
    }

    /**
     * Get a list of registrations from the [data-hotkey] defined in the DOM
     *
     * @param {string} hotkey
     * @param {HTMLElement} activeElement
     * @returns {HotkeyRegistration[]}
     */
    #getDomRegistrations(hotkey, activeElement) {
        const overlayModParts = this.overlayModifier.split("+");
        if (!overlayModParts.every((el) => hotkey.includes(el))) {
            return [];
        }

        // Get all elements having a data-hotkey attribute  and matching
        // the actual hotkey without the overlayModifier.
        const cleanHotkey = hotkey
            .split("+")
            .filter((key) => !overlayModParts.includes(key))
            .join("+");
        const elems = getVisibleElements(activeElement, `[data-hotkey='${cleanHotkey}' i]`);
        return elems.map((el) => ({
            hotkey,
            activeElement,
            bypassEditableProtection: true,
            callback: () => {
                if (document.activeElement) {
                    document.activeElement.blur();
                }
                el.focus();
                setTimeout(() => el.click());
            },
        }));
    }

    /**
     * Add the hotkey overlays respecting the ui active element.
     * @param {HTMLElement} activeElement
     * @param {EventTarget} target
     * @returns {boolean} true if overlays were actually displayed
     */
<<<<<<< d41e215dbad9433b21bd8519347ee596ed17ee8f
    #addHotkeyOverlays(activeElement) {
        // Gather the hotkeys to overlay registered through the useHotkey hook.
        const hotkeysFromHookToHighlight = [];
        for (const [, registration] of this.#registrations) {
            const overlayElement = registration.withOverlay?.();
            if (overlayElement) {
                hotkeysFromHookToHighlight.push({
                    hotkey: registration.hotkey.replace(`${this.overlayModifier}+`, ""),
                    el: overlayElement,
                });
||||||| 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
    addHotkeyOverlays(activeElement) {
        // Gather the hotkeys to overlay registered through the useHotkey hook.
        const hotkeysFromHookToHighlight = [];
        for (const [, registration] of this.registrations) {
            const overlayElement = registration.withOverlay?.();
            if (overlayElement) {
                hotkeysFromHookToHighlight.push({
                    hotkey: registration.hotkey.replace(`${this.overlayModifier}+`, ""),
                    el: overlayElement,
                });
=======
    addHotkeyOverlays(activeElement, target) {
        const items = new Map();
        const infos = {
            activeElement,
            target,
            isRepeated: false,
            shouldProtectEditable: this.blocksHotkeys(target),
        };

        // Gather the hotkeys to overlay registered through the DOM datasets.
        for (const el of getVisibleElements(activeElement, "[data-hotkey]:not(:disabled)")) {
            const hotkey = `${this.overlayModifier}+${el.dataset.hotkey}`.toLowerCase();
            if (!items.has(hotkey)) {
                items.set(hotkey, { hotkey: el.dataset.hotkey, el });
>>>>>>> b959c8b2313f2d1427c626685ed3ed3666cd0e4a
            }
        }

        // Gather the hotkeys to overlay registered through the useHotkey hook.
        for (const [, reg] of this.registrations) {
            if (!this.canDispatch(reg, { ...infos, hotkey: reg.hotkey })) {
                continue;
            }

            const overlayElement = reg.withOverlay?.();
            if (overlayElement) {
                items.set(reg.hotkey, {
                    hotkey: reg.hotkey.replace(`${this.overlayModifier}+`, ""),
                    el: overlayElement,
                });
            } else if (items.has(reg.hotkey)) {
                console.debug(
                    `The hotkey "${
                        items.get(reg.hotkey).hotkey
                    }" is being shadowed by a hotkey, no overlay will be displayed.`
                );
                items.delete(reg.hotkey);
            }
        }

        if (!items.size) {
            return false;
        }
        for (const item of items.values()) {
            const hotkey = item.hotkey;
            const overlay = document.createElement("div");
            overlay.classList.add(
                "o_web_hotkey_overlay",
                "position-absolute",
                "top-0",
                "bottom-0",
                "start-0",
                "end-0",
                "d-flex",
                "justify-content-center",
                "align-items-center",
                "m-0",
                "bg-black-50",
                "h6"
            );
            // Bootstrap raises the z-index of focused/active buttons inside a
            // btn-group up to 2, which would hide the overlay behind them.
            overlay.style.zIndex = 3;
            const overlayKbd = document.createElement("kbd");
            overlayKbd.className = "small text-nowrap";
            const keys = hotkey.toLowerCase().split("+");
            if (keys.includes("shift")) {
                const shiftIcon = document.createElement("i");
                shiftIcon.className = "oi oi-filled";
                shiftIcon.dataset.icon = "shift";
                overlayKbd.appendChild(shiftIcon);
            }
            const otherKeys = keys.filter((key) => key !== "shift").join("+");
            overlayKbd.appendChild(document.createTextNode(otherKeys.toUpperCase()));
            overlay.appendChild(overlayKbd);

            let overlayParent;
            if (item.el.tagName.toUpperCase() === "INPUT") {
                // special case for the search input that has an access key
                // defined. We cannot set the overlay on the input itself,
                // only on its parent.
                overlayParent = item.el.parentElement;
            } else {
                overlayParent = item.el;
            }

            if (overlayParent.style.position !== "absolute") {
                overlayParent.style.position = "relative";
            }
            overlayParent.appendChild(overlay);
        }
        this.#overlaysVisible = true;
        return true;
    }

    /**
     * Remove all the hotkey overlays.
     */
    #removeHotkeyOverlays = () => {
        for (const overlay of document.querySelectorAll(".o_web_hotkey_overlay")) {
            overlay.remove();
        }
        this.#overlaysVisible = false;
    };

    /**
     * Registers a new hotkey.
     *
     * @param {string} hotkey
     * @param {HotkeyCallback} callback
     * @param {HotkeyOptions} [options]
     * @returns {number} registration token
     */
    #registerHotkey(hotkey, callback, options = {}) {
        // Validate some informations
        if (!hotkey || hotkey.length === 0) {
            throw new Error("You must specify an hotkey when registering a registration.");
        }

        if (!callback || typeof callback !== "function") {
            throw new Error(
                "You must specify a callback function when registering a registration."
            );
        }

        /**
         * An hotkey must comply to these rules:
         *  - all parts are whitelisted
         *  - single key part comes last
         *  - each part is separated by the dash character: "+"
         */
        const keys = hotkey
            .toLowerCase()
            .split("+")
            .filter((k) => !MODIFIERS.includes(k));
        if (keys.some((k) => !AUTHORIZED_KEYS.includes(k))) {
            throw new Error(
                `You are trying to subscribe for an hotkey ('${hotkey}')
            that contains parts not whitelisted: ${keys.join(", ")}`
            );
        } else if (keys.length > 1) {
            throw new Error(
                `You are trying to subscribe for an hotkey ('${hotkey}')
            that contains more than one single key part: ${keys.join("+")}`
            );
        }

        // Add registration
        const token = this.#nextToken++;
        /** @type {HotkeyRegistration} */
        const registration = {
            hotkey: hotkey.toLowerCase(),
            callback,
            activeElement: null,
            allowRepeat: options && options.allowRepeat,
            bypassEditableProtection: options && options.bypassEditableProtection,
            global: options && options.global,
            area: options && options.area,
            isAvailable: options && options.isAvailable,
            withOverlay: options && options.withOverlay,
        };

        // Due to the way elements are mounted in the DOM by Owl (bottom-to-top),
        // we need to wait the next micro task tick to set the context owner of the registration.
        Promise.resolve().then(() => {
            registration.activeElement = this.#ui.activeElement();
        });

        this.#registrations.set(token, registration);
        return token;
    }

    /**
     * Unsubscribes the token corresponding registration.
     *
     * @param {number} token
     */
    #unregisterHotkey(token) {
        this.#registrations.delete(token);
    }

    /**
     * @param {string} hotkey
     * @param {HotkeyCallback} callback
     * @param {HotkeyOptions} [options]
     * @returns {() => void}
     */
    add(hotkey, callback, options = {}) {
        const token = this.#registerHotkey(hotkey, callback, options);
        return () => {
            this.#unregisterHotkey(token);
        };
    }

    /**
     * @param {HTMLIFrameElement} iframe
     */
    registerIframe(iframe) {
        this.#addListeners(iframe.contentWindow);
    }

    /**
     * @param {Window} window
     */
    registerWindow(window) {
        this.#addListeners(window);
    }
}

services.add(HotkeyPlugin);

/**
 * -----------------------------------------------------------------------------
 * @todo owl3 migration
 * temporary - to remove when all use of the hotkey service are removed
 * -----------------------------------------------------------------------------
 */
export const hotkeyService = {
    dependencies: ["ui"],
    start() {
        return usePlugin(HotkeyPlugin);
    },
};

registry.category("services").add("hotkey", hotkeyService);
/** @typedef {ReturnType<hotkeyService["start"]>} HotkeyService */
