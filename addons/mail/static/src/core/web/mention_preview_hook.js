import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { AvatarCard, avatarCardShowsRoles } from "@mail/core/web/avatar_card/avatar_card";
import { RoleCard } from "@mail/core/web/role_card";

import { usePopover } from "@web/core/popover/popover_hook";

const PREVIEWED_MENTION_SELECTOR =
    "a.o_mail_redirect[data-oe-id], a.o-discuss-mention[data-oe-model='res.role'][data-oe-id]";

/**
 * Previews the mention clicked in a message or a draft instead of following its link: the avatar
 * card of a partner, the members of a role.
 *
 * @returns {(ev: MouseEvent, options?: { message?: import("models").Message }) => boolean} whether
 *  the click was on a mention
 */
export function useMentionPreview() {
    const ancestors = useAncestors();
    const avatarCard = usePopover(AvatarCard);
    const roleCard = usePopover(RoleCard);
    return (ev, { message } = {}) => {
        const link = ev.composedPath()[0].closest(PREVIEWED_MENTION_SELECTOR);
        if (!link) {
            return false;
        }
        ev.preventDefault();
        const id = Number(link.dataset.oeId);
        const isRole = link.dataset.oeModel === "res.role";
        const card = isRole ? roleCard : avatarCard;
        if (!card.isOpen()) {
            card.open(
                link,
                isRole
                    ? { roleId: id, name: link.textContent.replace(/^@/, "") }
                    : {
                          id,
                          mentionMessage: message,
                          model: "res.partner",
                          showRoles: avatarCardShowsRoles(ancestors),
                      }
            );
        }
        return true;
    };
}
