import { BaseOptionComponent } from "@html_builder/core/base_option_component";
import { registry } from "@web/core/registry";
import { useDynamicSnippetOption } from "./dynamic_snippet_hook";

export class InstagramCarouselOption extends BaseOptionComponent {
    static id = "instagram_carousel_option";
    static template = "website.InstagramCarouselOption";

    setup() {
        super.setup();
        // No snippet filter targets Instagram accounts: this hides the options
        // about filters, templates and records.
        this.modelNameFilter = "website.instagram.account";
        this.dynamicOptionParams = useDynamicSnippetOption(this.modelNameFilter);
    }
}

registry.category("website-options").add(InstagramCarouselOption.id, InstagramCarouselOption);
