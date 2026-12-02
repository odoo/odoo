import { registry } from "@web/core/registry";

/**
 * Settings: ticking "Fattura Elettronica" on a company without Fiscal Code
 * shows a dialog whose "Update company" button opens the company form,
 * once the unsaved tick is discarded.
 */
registry.category("web_tour.tours").add("l10n_it_edi_settings_update_company", {
    steps: () => [
        {
            content: "Tick Fattura Elettronica, in the left pane of its setting",
            trigger: "#l10n_it_edi_setting .o_setting_left_pane input[type='checkbox']",
            run: "click",
        },
        {
            content: "Save the settings",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "The dialog asks for the Fiscal Code and offers to update the company",
            trigger: ".modal:contains(Please fill your codice fiscale) .modal-footer button:contains(Update company)",
            run: "click",
        },
        {
            // The tick couldn't be saved, so Settings still has unsaved changes
            content: "Discard the unsaved tick to leave Settings",
            trigger: ".modal:contains(Unsaved changes) .modal-footer button:contains(Discard)",
            run: "click",
        },
        {
            content: "The company form opens, with its Fiscal Code field",
            trigger: ".o_form_view .o_field_widget[name='l10n_it_codice_fiscale'] input",
        },
    ],
});
