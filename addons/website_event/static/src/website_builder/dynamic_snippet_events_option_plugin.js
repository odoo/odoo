import { isDarkColorPalette } from "@website/components/dialog/dark_palette_utils";
import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export class DynamicSnippetEventsOptionPlugin extends Plugin {
    static id = "dynamicSnippetEventsOption";
    static dependencies = ["dynamicSnippetCarouselOption", "dynamicSnippetOption"];
    static shared = shared(["getModelNameFilter"]);
    modelNameFilter = "event.event";
    resources = {
        builder_actions: {
            EventsSnippetWhenFinishedAction,
        },
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
        on_dynamic_snippet_template_updated_handlers: this.onTemplateUpdated.bind(this),
        clean_for_save_processors: this.removeEndMessagePreviews.bind(this),
        is_unremovable_selectors: ".s_events_end_message",
        is_movable_selectors: { exclude: ".s_events_end_message", direction: "vertical" },
    };
    getModelNameFilter() {
        return this.modelNameFilter;
    }
    async onSnippetDropped({ snippetEl }) {
        if (snippetEl.matches(".s_event_upcoming_snippet, .s_events_carousel")) {
            const optionKey = snippetEl.matches(".s_events_carousel")
                ? "dynamicSnippetCarouselOption"
                : "dynamicSnippetOption";
            await this.dependencies[optionKey].setOptionsDefaultValues(
                snippetEl,
                this.modelNameFilter
            );
        }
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
    removeEndMessagePreviews(rootEl) {
        for (const el of rootEl.querySelectorAll(".o_events_show_end_message")) {
            el.classList.remove("o_events_show_end_message");
        }
        return rootEl;
    }
}

export class EventsSnippetWhenFinishedAction extends BuilderAction {
    static id = "eventsSnippetWhenFinished";
    static dependencies = ["websiteBridge"];
    isApplied({ editingElement: el, value }) {
        return (el.dataset.whenFinished || "keep") === value;
    }
    apply({ editingElement: el, value }) {
        if (value === "keep") {
            delete el.dataset.whenFinished;
        } else {
            el.dataset.whenFinished = value;
        }
        let messageEl = el.querySelector(".s_events_end_message");
        if (value === "message") {
            if (!messageEl) {
                messageEl = this.dependencies.websiteBridge.renderToElement(
                    "website_event.s_events_end_message"
                );
                el.querySelector(".s_dynamic_snippet_content").after(messageEl);
            }
        } else {
            messageEl?.remove();
            el.classList.remove("o_events_show_end_message");
        }
    }
}

registry
    .category("website-plugins")
    .add(DynamicSnippetEventsOptionPlugin.id, DynamicSnippetEventsOptionPlugin);
