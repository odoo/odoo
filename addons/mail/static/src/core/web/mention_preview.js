import { AvatarCard } from "@mail/core/web/avatar_card/avatar_card";
import { RoleCard } from "@mail/core/web/role_card";

import { usePopover } from "@web/core/popover/popover_hook";

const PREVIEWED_MENTION_SELECTOR =
    "a.o_mail_redirect[data-oe-id], a.o-discuss-mention[data-oe-model='res.role'][data-oe-id]";

export function useMentionPreview() {
    const avatarCard = usePopover(AvatarCard);
    const roleCard = usePopover(RoleCard);
    return {
        /**
         * @param {MouseEvent} ev
         * @returns {boolean} whether the click was on a mention, which is then previewed
         */
        handleClick(ev) {
            const link = ev.target.closest(PREVIEWED_MENTION_SELECTOR);
            if (!link) {
                return false;
            }
            ev.preventDefault();
            if (avatarCard.isOpen() || roleCard.isOpen()) {
                return true;
            }
            const id = Number(link.dataset.oeId);
            if (link.dataset.oeModel === "res.role") {
                // the name of the mention, for a role deleted or archived since it was mentioned
                roleCard.open(link, { roleId: id, name: link.textContent.replace(/^@/, "") });
            } else {
                avatarCard.open(link, { id, model: "res.partner" });
            }
            return true;
        },
    };
}
