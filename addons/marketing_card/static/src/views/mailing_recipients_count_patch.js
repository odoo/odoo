import { patch } from "@web/core/utils/patch";
import { MailingRecipientsCount } from "@mass_mailing/views/widgets/mailing_recipients_count";

patch(MailingRecipientsCount.prototype, {
    getValues(record) {
        return {
            ...super.getValues(record),
            card_campaign_id: record.data.card_campaign_id?.id,
            card_lang: record.data.card_lang,
        };
    },
});
