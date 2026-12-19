import { Component } from "@odoo/owl";
import { OptionsContainer } from "@html_builder/sidebar/option_container";

export class CustomizeTranslationTab extends Component {
    static template = "website.CustomizeTranslationTab";
    static components = { OptionsContainer };
    static props = {};
    setup() {
        // Filled by other modules (e.g. ai_website), possibly none.
        this.optionsContainers = this.env.editor.resources["translate_options"] || [];
    }
}
