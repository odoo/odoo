import { Plugin } from "@html_editor/plugin";

import { unrenderPartnerMention, unrenderPartnerMentions } from "@mail/core/common/partner_mention";
import { PARTNER_MENTION_SELECTOR } from "@mail/utils/common/format";

/**
 * Renders the partner mentions like in the message body. Only shown: the saved content keeps the
 * mention text.
 */
export class PartnerMentionPlugin extends Plugin {
    static id = "partnerMention";
    static dependencies = ["domObserver"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        clean_for_save_processors: (root) => unrenderPartnerMentions(root),
        // e.g. pasted into another HTML field, which would keep the avatar
        clipboard_content_processors: (fragment) => unrenderPartnerMentions(fragment),
        // e.g. copied from a message where it is rendered: rendered again once inserted
        fragment_to_insert_processors: (fragment) => {
            for (const mentionEl of fragment.querySelectorAll(PARTNER_MENTION_SELECTOR)) {
                unrenderPartnerMention(mentionEl);
            }
            return fragment;
        },
        on_content_updated_handlers: () => this.renderEditablePartnerMentions(),
    };

    /** Not recorded in the history, so that undo never comes back to an unrendered mention. */
    renderEditablePartnerMentions() {
        this.dependencies.domObserver.ignore(() =>
            this.services["mail.store"].renderPartnerMentions(this.editable)
        );
    }
}
