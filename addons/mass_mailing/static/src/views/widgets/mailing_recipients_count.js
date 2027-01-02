import { Component, props, proxy, t, useEffect } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { KeepLast } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { useRecordObserver } from "@web/model/relational_model/utils";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

export class MailingRecipientsCount extends Component {
    static template = "mass_mailing.MailingRecipientsCount";
    props = props({
        ...standardWidgetProps,
        countLimit: t.number().optional(10000),
    });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ count: null, hasLimitedCount: false, showSpinner: false });
        this.keepLast = new KeepLast();
        useRecordObserver((record) => this.fetchCount(record));
        useEffect(() => {
            if (this.state.count === null) {
                const timeout = setTimeout(() => (this.state.showSpinner = true), 500);
                return () => clearTimeout(timeout);
            }
            this.state.showSpinner = false;
        });
    }

    getValues(record) {
        return {
            mailing_model_id: record.data.mailing_model_id?.id,
            mailing_domain: record.data.mailing_domain,
            contact_list_ids: [[6, 0, record.data.contact_list_ids.currentIds]],
        };
    }

    fetchCount(record) {
        const limit = this.props.countLimit;
        this.state.count = null;
        this.keepLast
            .add(
                this.orm.silent.call(
                    "mailing.mailing",
                    "get_recipients_count",
                    [record.resId ? [record.resId] : [], this.getValues(record)],
                    { limit: limit + 1 }
                )
            )
            .then((count) => {
                this.state.hasLimitedCount = count > limit;
                this.state.count = Math.min(count, limit);
            })
            .catch(() => {
                this.state.hasLimitedCount = false;
                this.state.count = 0;
            });
    }
}

registry.category("view_widgets").add("mailing_recipients_count", {
    component: MailingRecipientsCount,
    extractProps: ({ options }) => ({ countLimit: options.count_limit }),
});
