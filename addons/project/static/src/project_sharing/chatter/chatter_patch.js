import { Chatter } from "@mail/chatter/web_portal_project/chatter";
import { RecipientsInput } from "@mail/core/web/recipients_input";
import { mergeProps } from "@mail/utils/common/hooks";
import { t, usePlugin, useProps, useScope } from "@odoo/owl";
import { ORM } from "@web/core/orm_plugin";
import { patch } from "@web/core/utils/patch";

Object.assign(Chatter.components, { RecipientsInput });

patch(Chatter.prototype, {
    setup() {
        super.setup(...arguments);
        mergeProps(
            this.props,
            useProps({
                displayFollowButton: t.boolean(),
                isFollower: t.boolean(),
            })
        );
        Object.assign(this.state, {
            isFollower: this.props.isFollower,
            isCcEnabled: false,
        });
        this.orm = usePlugin(ORM);
        this.scope = useScope();
    },

    async load(thread) {
        await super.load(...arguments);
        if (
            !this.ancestors.projectSharingId ||
            !thread?.id ||
            !this.thread()?.eq(thread) ||
            this.scope.isDestroyed()
        ) {
            return;
        }
        this.store.insert(
            await this.orm.call(thread.model, "get_project_sharing_chatter_data", [[thread.id]])
        );
        thread.additionalRecipients = thread.additionalRecipients.filter((additionalRecipient) =>
            thread.suggestedRecipients.every(
                (suggestedRecipient) =>
                    suggestedRecipient.partner_id !== additionalRecipient.partner_id
            )
        );
        if (
            this.thread()?.eq(thread) &&
            thread.suggestedRecipients.some((recipient) => recipient.recipient_type === "cc")
        ) {
            this.state.isCcEnabled = true;
        }
    },

    async toggleIsFollower() {
        this.state.isFollower = await this.orm.call(
            this.thread().model,
            "project_sharing_toggle_is_follower",
            [this.thread().id]
        );
    },
    onPostCallback() {
        super.onPostCallback();
        this.state.isFollower = true;
    },
});
