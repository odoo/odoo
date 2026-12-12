import { RecipientsInput } from "@mail/core/web/recipients_input";

import { patch } from "@web/core/utils/patch";

function formatSuggestionLabel({ email, name, parent_name }) {
    const label = parent_name ? `${parent_name} \t --${name || ""}--` : name || "";
    return email ? `${label} \t --${email}--` : label;
}

patch(RecipientsInput.prototype, {
    async fetchRecipientSuggestions(term, partnerIds, limit) {
        if (this.props.thread.model !== "project.task") {
            return super.fetchRecipientSuggestions(...arguments);
        }
        const data = await this.orm.call(
            "project.task",
            "get_recipient_suggestions",
            [[this.props.thread.id]],
            { search: term, limit, partner_ids: [...partnerIds] }
        );
        this.store.insert(data);
        return (data["res.partner"] || []).map((partner) => ({
            ...partner,
            display_name: partner.name,
            __formatted_display_name: formatSuggestionLabel(partner),
        }));
    },

    getAutoCompleteSources() {
        // portal users can neither create partners nor open the partner list view
        return super.getAutoCompleteSources({ allowCreate: false, allowSearchMore: false });
    },
});
