import { ActionList } from "@mail/core/common/action_list";
import { AvatarCardRoles } from "@mail/core/web/avatar_card/avatar_card_roles";
import { ImStatus } from "@mail/core/common/im_status";
import { PopoverCard } from "@mail/core/common/popover_card/popover_card";

import { Component, computed, signal, t, useListener, usePlugin, useProps } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { usePopover } from "@web/core/popover/popover_hook";
import { Tooltip } from "@web/core/tooltip/tooltip";
import { useService } from "@web/core/utils/hooks";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class AvatarCard extends Component {
    static template = "mail.AvatarCard";
    static components = {
        ActionList,
        AvatarCardRoles,
        Dropdown,
        DropdownItem,
        ImStatus,
        PopoverCard,
    };
    static get allowedModels() {
        return ["res.users", "res.partner"];
    }

    viewProfileBtnRef = signal.ref();

    setup() {
        this.store = useService("mail.store");
        this.props = useProps({
            close: t.function([]),
            id: t.number(),
            mentionMessage: t.instanceOf(this.store["mail.message"]).optional(),
            model: t.selection(AvatarCard.allowedModels),
            showRoles: t.boolean().optional(),
        });
        this.action = usePlugin(ActionPlugin);
        this.dialog = usePlugin(DialogPlugin);
        this.store.fetchStoreData("avatar_card", {
            id: this.props.id,
            model: this.props.model,
            with_roles: this.props.showRoles,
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
 * Roles are only shown on the cards opened from the Discuss app or a chat window.
 *
 * @param {Object} ancestors - @see useAncestors
 */
export function avatarCardShowsRoles(ancestors) {
    return Boolean(ancestors.inDiscussApp || ancestors.inChatWindow);
}

/**
 * @param {import("@odoo/owl").Signal<HTMLElement>} ref
 * @param {() => import("models").ResPartner | undefined} getPartner
 * @param {Object} ancestors - @see useAncestors
 */
export function usePartnerAvatarCardOnClick(ref, getPartner, ancestors) {
    const avatarCard = usePopover(AvatarCard);
    useListener(ref, "click", () => {
        const partner = getPartner();
        if (!partner || avatarCard.isOpen()) {
            return;
        }
        avatarCard.open(ref(), {
            id: partner.id,
            model: "res.partner",
            showRoles: avatarCardShowsRoles(ancestors),
        });
    });
}
