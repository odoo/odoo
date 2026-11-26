/**
 * Translate mode in the web client, end to end (the details are checked by the hoot tests).
 * The server marks its texts, and the browser resolves them, lists them and shows their hover card.
 *
 * The tours run in French (see test_ui.py), so they check French texts.
 */
import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { makeMarker } from "@test_translation_mode/core/markers";
import { check, hoverCard, MARKER_RE, panelRow } from "./tour_utils";

const tours = registry.category("web_tour.tours");

tours.add("test_translation_mode_web_client", {
    steps: () => [
        {
            content: "The terms of the page are resolved",
            trigger: panelRow("base"),
            timeout: 30000,
        },
        {
            content: "Markers stay in the page, but not in the texts drawn by the browser",
            trigger: ".o_action_manager .o_content",
            run() {
                check(
                    MARKER_RE.test(document.querySelector(".o_action_manager").innerText),
                    "markers were removed from the page instead of being left in place"
                );
                const titles = [...document.querySelectorAll("[title]")].map((el) => el.title);
                check(
                    ![document.title, ...titles].some((text) => MARKER_RE.test(text)),
                    "markers left in texts drawn by the browser (tooltips, tab title)"
                );
            },
        },
        {
            content: "The terms of title attributes are listed",
            trigger:
                ".o_test_translation_mode_panel .o_test_translation_mode_place:contains(/^title$/)",
        },
        {
            content: "Hover a menu",
            trigger: ".o_menu_sections [data-menu-xmlid='base.menu_users']",
            run: "hover",
        },
        {
            content: "Its card links to Weblate",
            trigger: `${hoverCard(
                "base"
            )}:contains(Users & Companies) a[href*='/base/fr/?checksum=']`,
        },
    ],
});

tours.add("test_translation_mode_spreadsheet_export", {
    steps: () => [
        {
            content: "Exported spreadsheets hold no marker",
            trigger: ".o_action_manager",
            async run() {
                await loadBundle("spreadsheet.o_spreadsheet");
                const { Model } = odoo.loader.modules.get("@odoo/o-spreadsheet");
                // A sheet name and a cell holding marked terms, as the "Active Filters" sheet added
                // when sharing a dashboard.
                const model = new Model({
                    sheets: [
                        {
                            id: "s1",
                            name: makeMarker("spreadsheet", "Active Filters") + "Filtres actifs",
                            cells: { A1: makeMarker("web", "Discard") + "Annuler" },
                        },
                    ],
                });
                const { files } = await model.exportXLSX();
                const content = files.map((file) => file.content || "").join("\n");
                // Check for markers, or halves of them cut by Excel's limit on sheet names.
                check(
                    !MARKER_RE.test(content) && !/[\uD800-\uDFFF]/.test(content),
                    "markers left in the exported files"
                );
                check(
                    content.includes("Filtres actifs") && content.includes("Annuler"),
                    "exported texts missing"
                );
            },
        },
    ],
});
