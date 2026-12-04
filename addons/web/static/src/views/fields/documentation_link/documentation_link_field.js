import { Component, computed, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

class DocumentationLinkField extends Component {
    static template = "web.DocumentationLinkField";

    props = useProps({
        name: t.string(),
        record: t.object(),
    });

    value = computed(() => this.props.record.data[this.props.name]);

    formattedHref = computed(() => {
        const matches = this.value().match(/www\.odoo\.com\/documentation\/latest(.*)$/);
        return matches ? "/web/documentation" + matches[1] : this.value();
    });
}

export const documentationLinkField = {
    component: DocumentationLinkField,
    displayName: _t("Documentation Link"),
    supportedTypes: ["char"],
};

registry.category("fields").add("documentation_link", documentationLinkField);
