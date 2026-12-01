import { Component, onMounted, signal, t, useListener, usePlugin } from "@odoo/owl";

import { PopoverCard } from "@mail/core/common/popover_card/popover_card";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { useService } from "@web/core/utils/hooks";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class ActivityMarkAsDone extends Component {
    static template = "mail.ActivityMarkAsDone";
    static components = { PopoverCard };

    textArea = signal.ref();

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.action = usePlugin(ActionPlugin);
        this.props = usePropsPlus({
            activity: propStatic(t.signal(t.instanceOf(this.store["mail.activity"]))),
            close: propStatic(t.function([t.instanceOf(MouseEvent)]).optional()),
            hasHeader: propStatic(t.boolean().optional(false)),
            onActivityChanged: propStatic(t.function([t.instanceOf(this.store["mail.thread"])])),
            onClickDone: propStatic(t.function([]).optional()),
            onClickDoneAndScheduleNext: propStatic(t.function([]).optional()),
        });
        this.disableDoneButton = signal(false);
        onMounted(() => {
            this.textArea()?.focus();
        });
        useListener(window, "keydown", (ev) => this.onKeydown(ev));
    }

    onKeydown(ev) {
        if (ev.key === "Escape" && this.props.close) {
            this.props.close();
        }
    }

    async onClickDone() {
        if (this.disableDoneButton()) {
            return;
        }
        const { res_id, res_model } = this.props.activity();
        const thread = this.env.services["mail.store"]["mail.thread"].insert({
            model: res_model,
            id: res_id,
        });
        this.disableDoneButton.set(true);
        try {
            if (this.props.onClickDone) {
                this.props.onClickDone();
            }
            await this.props.activity().markAsDone();
            this.props.onActivityChanged(thread);
            await thread.fetchNewMessages();
        } finally {
            this.disableDoneButton.set(false);
        }
    }

    async onClickDoneAndScheduleNext() {
        const { res_id, res_model } = this.props.activity();
        const thread = this.env.services["mail.store"]["mail.thread"].insert({
            model: res_model,
            id: res_id,
        });
        this.props.onClickDoneAndScheduleNext?.();
        this.props.close?.();
        const action = await this.props.activity().markAsDoneAndScheduleNext();
        thread.fetchNewMessages();
        this.props.onActivityChanged(thread);
        if (!action) {
            return;
        }
        await new Promise((resolve) => {
            this.action.doAction(action, {
                onClose: resolve,
            });
        });
        this.props.onActivityChanged(thread);
    }
}
