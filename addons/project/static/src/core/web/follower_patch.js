import { Follower } from "@mail/core/web/follower";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

import { patch } from "@web/core/utils/patch";

const followerPatch = {
    setup() {
        super.setup();
        this.dialogService = useService("dialog");
    },
    async onClickRemove() {
        const { follower } = this.props;
        if (follower.partner_id.in(follower.thread.collaborator_ids)) {
            this.dialogService.add(ConfirmationDialog, {
                title: _t("Remove Collaborator"),
                body: _t(
                    "This follower is currently a project collaborator. Removing them will revoke their portal access to the project. Are you sure you want to proceed?"
                ),
                confirmLabel: _t("Remove Collaborator"),
                cancelLabel: _t("Discard"),
                confirm: () => super.onClickRemove(),
                cancel: () => {},
            });
        } else {
            super.onClickRemove();
        }
    },
};
patch(Follower.prototype, followerPatch);
