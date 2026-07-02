import { onPatched, useListener } from "@odoo/owl";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { localization } from "@web/core/l10n/localization";

/**
 * Reorders a list with the arrow keys, from its drag handles: the elements
 * with a `data-reorder-id` attribute. Up and down move the item among its
 * siblings, left and right (mirrored in RTL) un-nest and nest it. The handle is
 * focused back once the move is rendered, so the list must be rendered by the
 * component using this hook.
 *
 * @param {Object} params
 * @param {import("@odoo/owl").Signal<HTMLElement | null>} params.ref root
 *      element of the list
 * @param {(id: string) => any[]} params.getItemsInList ids of the item and of
 *      its siblings, in order
 * @param {(id: any, previousId: any) => void} params.moveItemAfter moves the
 *      item after `previousId` (null = first position)
 * @param {(id: string, direction: -1|1) => boolean} [params.changeNesting]
 *      nests (1) or un-nests (-1) the item, and returns whether it moved
 */
export function useKeyboardReorder({ ref, getItemsInList, moveItemAfter, changeNesting }) {
    let getIdToFocus = null;

    onPatched(() => {
        if (getIdToFocus) {
            const handleSelector = `[data-reorder-id="${CSS.escape(String(getIdToFocus()))}"]`;
            getIdToFocus = null;
            ref().querySelector(handleSelector)?.focus();
        }
    });

    function move(id, direction) {
        const items = getItemsInList(id);
        const index = items.findIndex((itemId) => String(itemId) === id);
        const newIndex = index + direction;
        if (newIndex < 0 || newIndex >= items.length) {
            return null;
        }
        const previousId = direction < 0 ? items[newIndex - 1] : items[newIndex];
        moveItemAfter(items[index], previousId ?? null);
        // The item may get a new id (e.g. a `BuilderList` whose value does not
        // keep the `_id`s), so focus whatever is at its new position.
        return () => getItemsInList(id)[newIndex];
    }

    function nest(id, direction) {
        return changeNesting(id, direction) ? () => id : null;
    }

    useListener(ref, "keydown", (ev) => {
        const id = ev.target.dataset.reorderId;
        if (id === undefined) {
            return;
        }
        const isRTL = localization.direction === "rtl";
        const handler = {
            arrowup: () => move(id, -1),
            arrowdown: () => move(id, 1),
            ...(changeNesting && {
                arrowleft: () => nest(id, isRTL ? 1 : -1),
                arrowright: () => nest(id, isRTL ? -1 : 1),
            }),
        }[getActiveHotkey(ev)];
        if (handler) {
            ev.preventDefault(); // Prevent the browser from scrolling on arrow keys.
            getIdToFocus = handler();
        }
    });
}
