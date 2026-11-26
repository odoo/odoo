/**
 * The room made for the panel. The page is narrowed to its left (see the scss),
 * and the web client is told the width left, so that it lays its views out for that width.
 */
import { MEDIAS_BREAKPOINTS, SIZES, utils as uiUtils } from "@web/core/ui/ui_service";

/** The width of the panel, in px. Kept in sync with $o-translate-mode-panel-width. */
const PANEL_WIDTH = 352;

/**
 * Make room for the panel, and tell the web client the width left for the page.
 * It lays its views out according to the size of the screen (e.g. the chatter beside forms on extra
 * large screens only), not to the width they actually get.
 *
 * @param {object} ui the ui service
 * @param {boolean} open whether the panel is open
 */
export function applyLayout(ui, open) {
    document.documentElement.classList.toggle("o_test_translation_mode_panel_open", open);
    document.body.classList.toggle("o_test_translation_mode_panel_open", open);
    const screenSize = uiUtils.getSize();
    let size = screenSize;
    if (open) {
        const pageWidth = window.innerWidth - PANEL_WIDTH;
        const pageSize = MEDIAS_BREAKPOINTS.findIndex(
            ({ minWidth = 0, maxWidth = Infinity }) =>
                pageWidth >= minWidth && pageWidth <= maxWidth
        );
        // Never smaller than medium. That would switch to the mobile layout.
        size = Math.min(screenSize, Math.max(pageSize, SIZES.MD));
    }
    if (ui.size !== size) {
        ui.size = size;
        ui.isSmall = uiUtils.isSmall(ui);
        ui.bus.trigger("resize");
        // Some views (e.g. the chatter of forms) follow the resize events of the window.
        // The next one finds the size unchanged, so there is no loop.
        window.dispatchEvent(new Event("resize"));
    }
}
