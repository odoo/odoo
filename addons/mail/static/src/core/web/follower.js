import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, signal, types, usePlugin, useProps } from "@odoo/owl";
import { FollowerSubtypeDialog } from "@mail/core/web/follower_subtype_dialog";
import { AvatarCard } from "@mail/core/web/avatar_card/avatar_card";
import { usePopover } from "@web/core/popover/popover_hook";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

export class Follower extends Component {
    static template = "mail.Follower";

    isEditing = signal(false);

    setup() {
        this.store = usePlugin(StorePlugin);
        this.dialog = usePlugin(DialogPlugin);
        this.props = useProps({
            follower: types.instanceOf(this.store["mail.followers"]),
            onFollowerChanged: types.function([]).optional(),
        });
        this.avatarCard = usePopover(AvatarCard, { position: "right" });
    }

    /** @param {MouseEvent} ev */
    onClickDetails(ev) {
        if (this.avatarCard.isOpen()) {
            return;
        }
        this.avatarCard.open(ev.currentTarget, {
            id: this.props.follower.partner_id.id,
            model: "res.partner",
        });
    }

    onClickEdit() {
        this.isEditing.set(true);
        this.dialog.add(
            FollowerSubtypeDialog,
            {
                follower: this.props.follower,
                onFollowerChanged: (thread) => this.props.onFollowerChanged?.(thread),
            },
            { onClose: () => this.isEditing.set(false) }
        );
    }

    /** @param {MouseEvent} ev */
    async onClickRemove(ev) {
        // The navigator refocuses the same index: don't leave it on the next row's Remove.
        ev.currentTarget
            .closest(".o-mail-Follower")
            .querySelector(".o-mail-Follower-details")
            .focus();
        const thread = this.props.follower.thread;
        await this.props.follower.remove();
        this.props.onFollowerChanged?.(thread);
    }
}
