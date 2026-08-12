import { BuilderUrlPicker } from "@html_builder/core/building_blocks/builder_urlpicker";
import { useActionInfo } from "@html_builder/core/utils";
import { useProps, signal, t } from "@odoo/owl";
import { AutoComplete } from "@web/core/autocomplete/autocomplete";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import wUtils from "@website/js/utils";

export class AutoCompleteBuilderUrlPicker extends AutoComplete {
    builderProps = useProps({
        inputClass: t.string().optional(),
    });
    static template = "website.AutoCompleteBuilderUrlPicker";

    setup() {
        super.setup();
        this.info = useActionInfo(this.props);
    }

    get ulDropdownClass() {
        return `${super.ulDropdownClass} dropdown-menu ui-autocomplete o_website_ui_autocomplete`;
    }
}

patch(BuilderUrlPicker, {
    components: { ...BuilderUrlPicker.components, AutoCompleteBuilderUrlPicker },
});

patch(BuilderUrlPicker.prototype, {
    setup() {
        super.setup();
        this.urlRef = signal.ref();
    },

    get sources() {
        const body = this.env.getEditingElement().ownerDocument.body;
        return [
            {
                placeholder: _t("Loading..."),
                options: (term) => wUtils.loadOptionsSource(term, body, this.onSelect.bind(this)),
                optionSlot: "urlOption",
            },
        ];
    },

    onSelect(value) {
        this.commit(value);
        const body = this.env.getEditingElement().ownerDocument.body;
        wUtils.setRecentlyUsedUrl(value, body);
        // Forces the input to update its value even if the value of the
        // element in the DOM has not changed.
        this.state.value = null;
        this.state.value = value;
    },

    onChange({ inputValue, isOptionSelected }) {
        if (isOptionSelected) {
            return;
        }
        const normalizedDisplayValue = this.commit(inputValue);
        const body = this.env.getEditingElement().ownerDocument.body;
        wUtils.setRecentlyUsedUrl(normalizedDisplayValue, body);
        this.urlRef().value = normalizedDisplayValue;
    },

    openPreviewUrl() {
        if (this.urlRef().value) {
            window.open(this.urlRef().value, "_blank");
        }
    },
});
