import { isDarkColorPalette } from "@website/components/dialog/dark_palette_utils";
import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { serializeDateTime } from "@web/core/l10n/dates";
const { DateTime } = luxon;

export class DynamicSnippetEventsOptionPlugin extends Plugin {
    static id = "dynamicSnippetEventsOption";
    static dependencies = ["dynamicSnippetCarouselOption", "dynamicSnippetOption"];
    static shared = shared(["getModelNameFilter"]);
    modelNameFilter = "event.event";
    resources = {
        so_content_addition_selectors: [".s_event_badge_dynamic"],
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
        on_dynamic_snippet_template_updated_handlers: this.onTemplateUpdated.bind(this),
    };
    getModelNameFilter() {
        return this.modelNameFilter;
    }
    async onSnippetDropped({ snippetEl }) {
        if (snippetEl.matches(".s_event_upcoming_snippet.s_event_event_single_badge")) {
            await this.setEventBadgeDefaultValues(snippetEl);
            return;
        }
        if (snippetEl.matches(".s_event_upcoming_snippet, .s_events_carousel")) {
            const optionKey = snippetEl.matches(".s_events_carousel")
                ? "dynamicSnippetCarouselOption"
                : "dynamicSnippetOption";
            if (
                snippetEl.dataset.numberOfRecords === "1" &&
                !snippetEl.dataset.filterId &&
                !snippetEl.dataset.snippetResId
            ) {
                const [nextEvent] = await this.services.orm.searchRead(
                    this.modelNameFilter,
                    [
                        ["is_published", "=", true],
                        ["is_visible_on_website", "=", true],
                        ["date_begin", ">=", serializeDateTime(DateTime.now())],
                    ],
                    ["id"],
                    { order: "date_begin asc, id asc", limit: 1 }
                );
                if (nextEvent) {
                    snippetEl.dataset.snippetResId = nextEvent.id;
                }
            }
            await this.dependencies[optionKey].setOptionsDefaultValues(
                snippetEl,
                this.modelNameFilter
            );
        }
    }
    async setEventBadgeDefaultValues(snippetEl) {
        const dynamicSnippetOption = this.dependencies.dynamicSnippetOption;
        await dynamicSnippetOption.fetchDynamicFilters({
            model_name: this.modelNameFilter,
            search_domain: [],
        });
        await dynamicSnippetOption.fetchDynamicSnippetTemplates(this.modelNameFilter);
        const template = dynamicSnippetOption.getTemplateByKey(
            "website_event.dynamic_filter_template_event_event_single_badge"
        );
        snippetEl.dataset.filterId = dynamicSnippetOption.getDefaultSnippetFilterId(
            this.modelNameFilter
        );
        snippetEl.dataset.numberOfRecords = "1";
        snippetEl.dataset.templateKey = template.key;
        dynamicSnippetOption.updateTemplate(snippetEl, template);
    }
    // Some single-event templates use `o_cc5` for their content background.
    // The snippet dialog replaces it with `o_cc1` for dark palettes. Since the
    // generic template update still relies on the original `o_cc5` metadata,
    // normalize the actual preset after each template change.
    onTemplateUpdated({ el: snippetEl, template }) {
        if (!snippetEl.matches(".s_event_upcoming_snippet")) {
            return;
        }
        const contentEl = snippetEl.querySelector(".s_dynamic_snippet_content");
        const hasColorPreset = template.contentClasses?.split(" ").includes("o_cc5");
        if (!hasColorPreset) {
            // Avoid carrying a preset from a previously selected single layout.
            contentEl.classList.remove("o_cc1", "o_cc5");
        } else if (isDarkColorPalette(snippetEl.ownerDocument)) {
            contentEl.classList.replace("o_cc5", "o_cc1");
        } else {
            contentEl.classList.replace("o_cc1", "o_cc5");
        }
    }
}

registry
    .category("website-plugins")
    .add(DynamicSnippetEventsOptionPlugin.id, DynamicSnippetEventsOptionPlugin);
