import { Action } from "@mail/core/common/action";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { NotificationSettings } from "@mail/discuss/core/common/notification_settings";

import { Component, computed, signal, t, useEffect, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";
import { FileUploader } from "@web/views/fields/file_handler";

export class ConversationSettings extends Component {
    static components = {
        DiscussAvatar,
        FileUploader,
        NotificationSettings,
    };
    static template = "mail.ConversationSettings";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = useProps({
            action: t.instanceOf(Action),
            channel: t.instanceOf(this.store["discuss.channel"]),
        });
        this.name = signal("");
        this.description = signal("");
        useEffect(() => this.resetName());
        useEffect(() => this.resetDescription());
        this.hasNotificationSettings = computed(() =>
            Boolean(this.props.action.actions.get("notification-settings"))
        );
    }

    resetName() {
        this.name.set(this.props.channel.displayName || "");
    }

    resetDescription() {
        this.description.set(this.props.channel.description || "");
    }

    onBlurName() {
        this.props.channel.rename(this.name());
        this.resetName();
    }

    onBlurDescription() {
        this.props.channel.updateDescription(this.description());
        this.resetDescription();
    }

    /**
     * @param {KeyboardEvent} ev
     * @param {() => void} reset
     */
    onKeydownField(ev, reset) {
        const isEscape = ev.key === "Escape";
        const isEnter = ev.key === "Enter" && !ev.shiftKey;
        if (ev.isComposing || !(isEscape || isEnter)) {
            return;
        }
        if (isEscape) {
            ev.stopPropagation();
            reset();
        }
        ev.preventDefault();
        ev.target.blur();
    }
}
