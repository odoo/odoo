import { ActionList } from "@mail/core/common/action_list";
import { ImStatus } from "@mail/core/common/im_status";
import { PopoverCard } from "@mail/core/common/popover_card/popover_card";

import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, computed, signal, t, useListener, usePlugin, useProps } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { usePopover } from "@web/core/popover/popover_hook";
import { Tooltip } from "@web/core/tooltip/tooltip";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class AvatarCard extends Component {
    static template = "mail.AvatarCard";
    static components = { ActionList, Dropdown, DropdownItem, ImStatus, PopoverCard };
    static get allowedModels() {
        return ["res.users", "res.partner"];
    }

    viewProfileBtnRef = signal.ref();

    setup() {
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            close: t.function([]),
            id: t.number(),
            mentionMessage: t.instanceOf(this.store["mail.message"]).optional(),
            model: t.selection(AvatarCard.allowedModels),
        });
        this.action = usePlugin(ActionPlugin);
        this.dialog = usePlugin(DialogPlugin);
        this.store.fetchStoreData("avatar_card", {
            id: this.props.id,
            model: this.props.model,
        });
        this.partnerLocalDateTimeFormatted = computed(() =>
            this.store.localTimeIn(this.partner?.tz)
        );
        this.notification = computed(() =>
            this.props.mentionMessage?.getPartnerNotification(this.props.id)
        );
        this.notificationTooltip = usePopover(Tooltip, { position: "bottom" });
    }

    /** @param {MouseEvent} ev */
    onClickNotification(ev) {
        if (this.notificationTooltip.isOpen()) {
            this.notificationTooltip.close();
            return;
        }
        const notification = this.notification();
        this.notificationTooltip.open(ev.currentTarget, {
            tooltip: notification.isSent
                ? notification.deliveryMessage()
                : notification.autoCanceledFailureType || notification.failureMessage,
        });
    }

    get avatarUrl() {
        if (this.partner) {
            return this.partner.avatarUrl;
        }
        if (this.user) {
            return this.user.avatarUrl;
        }
        return `/web/image/${this.props.model}/${this.props.id}/avatar_128`;
    }

    get displayAvatar() {
        return Boolean(this.partner || this.user);
    }

    get user() {
        if (this.props.model === "res.users") {
            return this.store["res.users"].get(this.props.id);
        }
        if (this.props.model === "res.partner") {
            return this.store["res.partner"].get(this.props.id)?.main_user_id;
        }
        return undefined;
    }

    get partner() {
        if (this.props.model === "res.partner") {
            return this.store["res.partner"].get(this.props.id);
        }
        return this.user?.partner_id;
    }

    get name() {
        return this.partner?.name;
    }

    get email() {
        return this.partner?.displayEmail;
    }

    get phone() {
        return this.partner?.phone;
    }

    get showViewProfileBtn() {
        return Boolean(this.partner);
    }

    get hasDetails() {
        return false;
    }

    get hasFooter() {
        return this.hasDetails;
    }

    async getProfileAction() {
        return {
            res_id: this.partner.id,
            res_model: "res.partner",
            type: "ir.actions.act_window",
            views: [[false, "form"]],
        };
    }

    onSendClick() {
        if (this.user) {
            this.store.openChat({ userId: this.user.id });
        }
        this.props.close();
    }

    async onClickViewProfile(newWindow) {
        const action = await this.getProfileAction();
        this.props.close();
        if (!action) {
            return;
        }
        this.action.doAction(action, { newWindow });
    }
}

/**
 * @param {import("@odoo/owl").Signal<HTMLElement>} ref
 * @param {() => import("models").ResPartner | undefined} getPartner
 */
export function usePartnerAvatarCardOnClick(ref, getPartner) {
    const avatarCard = usePopover(AvatarCard);
    useListener(ref, "click", () => {
        const partner = getPartner();
        if (!partner || avatarCard.isOpen()) {
            return;
        }
        avatarCard.open(ref(), {
            id: partner.id,
            model: "res.partner",
        });
    });
}
