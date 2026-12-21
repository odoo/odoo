import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, t, usePlugin } from "@odoo/owl";

import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { _t } from "@web/core/l10n/translation";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class ActivityMailTemplate extends Component {
    static template = "mail.ActivityMailTemplate";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.action = usePlugin(ActionPlugin);
        this.props = usePropsPlus({
            activity: propStatic(t.signal(t.instanceOf(this.store["mail.activity"]))),
            onActivityChanged: propStatic(
                t.function([t.instanceOf(this.store["mail.thread"])]).optional()
            ),
            onClickButtons: propStatic(t.function([]).optional(() => () => {})),
        });
    }

    /**
     * @param {MouseEvent} ev
     * @param {Object} mailTemplate
     */
    onClickPreview(ev, mailTemplate) {
        ev.stopPropagation();
        ev.preventDefault();
        this.props.onClickButtons();
        const action = {
            name: _t("Compose Email"),
            type: "ir.actions.act_window",
            res_model: "mail.compose.message",
            views: [[false, "form"]],
            target: "new",
            context: {
                default_res_ids: [this.props.activity().res_id],
                default_model: this.props.activity().res_model,
                default_subtype_xmlid: "mail.mt_comment",
                default_template_id: mailTemplate.id,
                force_email: true,
            },
        };
        const thread = this.store["mail.thread"].insert({
            model: this.props.activity().res_model,
            id: this.props.activity().res_id,
        });
        this.action.doAction(action, {
            onClose: () => this.props.onActivityChanged?.(thread),
        });
    }

    /**
     * @param {MouseEvent} ev
     * @param {Object} mailTemplate
     */
    async onClickSend(ev, mailTemplate) {
        ev.stopPropagation();
        ev.preventDefault();
        this.props.onClickButtons();
        const thread = this.store["mail.thread"].insert({
            model: this.props.activity().res_model,
            id: this.props.activity().res_id,
        });
        await this.store.orm.call(this.props.activity().res_model, "activity_send_mail", [
            [this.props.activity().res_id],
            mailTemplate.id,
        ]);
        this.props.onActivityChanged?.(thread);
    }
}
