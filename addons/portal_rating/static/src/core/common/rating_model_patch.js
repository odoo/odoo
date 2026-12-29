import { fields } from "@mail/model/export";
import { formatDateSimpleWithDay, formatDatetimeMedium } from "@mail/utils/common/dates";
import { Rating } from "@rating/core/common/rating_model";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(Rating.prototype, {
    setup() {
        super.setup(...arguments);
        /** @type {string|undefined} */
        this.publisher_avatar = undefined;
        /** @type {string|undefined} */
        this.publisher_comment = undefined;
        this.publisher_datetime = fields.Datetime();
        /** @type {number|false|undefined} */
        this.publisher_id = undefined;
        /** @type {string|undefined} */
        this.publisher_name = undefined;
        this.publisherDateText = this.computed(
            () =>
                this.publisher_datetime &&
                formatDateSimpleWithDay(this.publisher_datetime, this.store.startOfToday, {
                    today: (time) => _t("Published today at %(time)s", { time }),
                    yesterday: (time) => _t("Published yesterday at %(time)s", { time }),
                    earlier: (date) => _t("Published on %(date)s", { date }),
                })
        );
        this.publisherDatetimeMedium = this.computed(
            () => this.publisher_datetime && formatDatetimeMedium(this.publisher_datetime)
        );
    },
});
