import { Plugin } from "@html_editor/plugin";

import { PARTNER_MENTION_SELECTOR } from "@mail/utils/common/format";

import { renderToElement } from "@web/core/utils/render";

const RENDER_CLASSES = [
    "o-mail-partnerMention",
    "o-mail-partnerMention-failed",
    "o-mail-partnerMention-pending",
    "o-mail-partnerMention-sent",
];

/**
 * Edits the mention in place, so that what is in its text (e.g. a search highlight) is kept: the
 * avatar replaces the "@", which is only hidden. Can be called again on a rendered mention to
 * update its avatar.
 *
 * @param {HTMLElement} mentionEl
 * @param {string} [avatarUrl]
 */
export function renderPartnerMention(mentionEl, avatarUrl) {
    mentionEl.classList.add("o-mail-partnerMention");
    let avatarEl = mentionEl.querySelector(":scope > .o-mail-partnerMention-avatar");
    const atEl = mentionEl.querySelector(".o-mail-partnerMention-at");
    if (!avatarUrl) {
        avatarEl?.remove();
        atEl?.replaceWith(...atEl.childNodes);
        return;
    }
    if (!avatarEl) {
        avatarEl = document.createElement("img");
        avatarEl.className = "o-mail-partnerMention-avatar rounded-circle object-fit-cover me-1";
        avatarEl.alt = "";
        avatarEl.draggable = false;
        mentionEl.prepend(avatarEl);
    }
    if (avatarEl.getAttribute("src") !== avatarUrl) {
        avatarEl.setAttribute("src", avatarUrl);
    }
    const textNode = document.createTreeWalker(mentionEl, NodeFilter.SHOW_TEXT).nextNode();
    if (!atEl && textNode?.data.startsWith("@")) {
        textNode.splitText(1);
        const newAtEl = document.createElement("span");
        newAtEl.className = "o-mail-partnerMention-at";
        textNode.replaceWith(newAtEl);
        newAtEl.append(textNode);
    }
}

/**
 * @param {HTMLElement} mentionEl
 * @param {import("models").Notification} [notification]
 */
export function renderPartnerMentionState(mentionEl, notification) {
    const isFailure = Boolean(notification?.isUndelivered);
    const isSent = Boolean(notification?.isSent);
    mentionEl.classList.toggle("o-mail-partnerMention-failed", isFailure);
    mentionEl.classList.toggle(
        "o-mail-partnerMention-pending",
        ["ready", "process", "pending"].includes(notification?.notification_status)
    );
    mentionEl.classList.toggle("o-mail-partnerMention-sent", isSent);
    // the color alone doesn't tell a failure to color-blind users
    const failureIconEl = mentionEl.querySelector(":scope > .o-mail-partnerMention-failureIcon");
    if (isFailure && !failureIconEl) {
        mentionEl.append(renderToElement("mail.Message.partnerMentionFailureIcon"));
    } else if (!isFailure) {
        failureIconEl?.remove();
    }
}

/** @param {HTMLElement} mentionEl */
function unrenderPartnerMention(mentionEl) {
    mentionEl.classList.remove(...RENDER_CLASSES);
    mentionEl.replaceChildren(mentionEl.textContent);
}

/** @param {HTMLElement | DocumentFragment} root */
export function unrenderPartnerMentions(root) {
    for (const mentionEl of root.querySelectorAll(".o-mail-partnerMention")) {
        unrenderPartnerMention(mentionEl);
    }
    return root;
}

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
