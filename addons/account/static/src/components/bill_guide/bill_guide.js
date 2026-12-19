import { AccountFileUploader } from "@account/components/account_file_uploader/account_file_uploader";
import { Component, proxy, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { DocumentFileUploader } from "../document_file_uploader/document_file_uploader";

export class BillGuide extends Component {
    static template = "account.BillGuide";
    static components = {
        DocumentFileUploader,
        AccountFileUploader,
    };

    props = useProps({
        ...standardWidgetProps,
        record: t.object().optional(),
    });

    setup() {
        this.lazySession = useService("lazy_session");
        this.action = useService("action");
        this.ui = useService("ui");

        const rec = this.props.record;
        const ctx = this.env.searchModel.context;
        if (rec) {
            // prepare context from journal record
            this.context = {
                default_journal_id: rec.resId,
                default_move_type: (rec.data.type === 'sale' && 'out_invoice') || (rec.data.type === 'purchase' && 'in_invoice') || 'entry',
                active_model: rec.resModel,
                active_ids: [rec.resId],
<<<<<<< 85ef34548491aa3537d529d808a52ed63b281f0f
            };
            this.alias = rec.data.alias_domain_id && rec.data.alias_id?.display_name || false;
||||||| 5246d0ebbd7095dc8f8023352ce7e7c070bd3192
            }
            this.alias = rec.data.alias_domain_id && rec.data.alias_id?.display_name || false;
=======
            }
            this.alias = rec.data.alias_email || false;
>>>>>>> 810b7c73b905ac2ca60ab494338c59175b892a2b
        } else if (!ctx?.default_journal_id && ctx?.active_id) {
            this.context = {
                default_journal_id: ctx.active_id,
            };
        }

        this.showSampleAction = proxy({ value: false });
        this.lazySession.getValue("is_demo", v => (this.showSampleAction.value = !!v));
    }

    handleButtonClick(action, model="account.journal") {
        this.action.doActionButton({
            resModel: model,
            name: action,
            context: this.context || this.env.searchModel.context,
            type: 'object',
        });
    }

    openVendorBill() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "account.move",
            views: [[false, "form"]],
            context: this.context || this.env.searchModel.context,
        });
    }

    get isMobileDevice() {
        return this.ui.isSmall;
    }
}


export const billGuide = {
    component: BillGuide,
    fieldDependencies: [
        { name: "alias_email", type: "char" },
    ],
};

registry.category("view_widgets").add("bill_upload_guide", billGuide);
