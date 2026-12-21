/**
 * @typedef DependencyInManifest
 * ⚠️ Each dependency of this file in `mail` must be explicitly added in
 * `web.assets_frontend` in the manifest. This error is not caught by the
 * standard runbot, only during staging or nightly. The missing dependency might
 * added by livechat so it only happens when frontend modules are installed and
 * tested while livechat is not installed.
 */
import { createElementFromContent, getInnerHtml, getOuterHtml } from "@mail/utils/common/html";

import { htmlEscape, markup } from "@odoo/owl";

import { router } from "@web/core/browser/router";
import { emojiLoader } from "@web/core/emoji_picker/emoji_loader";
import { formatList } from "@web/core/l10n/utils";
import {
    createElementWithContent,
    htmlJoin,
    htmlReplace,
    htmlReplaceAll,
    htmlTrim,
    isHtmlEmpty,
    setElementContent,
} from "@web/core/utils/html";
import { escapeRegExp, nbsp } from "@web/core/utils/strings";
import { getOrigin } from "@web/core/utils/urls";
import { setAttributes } from "@web/core/utils/xml";

export const urlRegexp =
    /\b(?:https?:\/\/\d{1,3}(?:\.\d{1,3}){3}|(?:https?:\/\/|(?:www\.))[-a-z0-9@:%._+~#=\u00C0-\u024F\u1E00-\u1EFF]{1,256}(?:\.{1})?(?:[a-z]{2,13}))\b(?:[-a-z0-9@:%_+~#?&[\]^|{}`\\'$//=\u00C0-\u024F\u1E00-\u1EFF]|[.]*[-a-z0-9@:%_+~#?&[\]^|{}`\\'$//=\u00C0-\u024F\u1E00-\u1EFF]|,(?!$| )|\.(?!$| |\.)|;(?!$| ))*/gi;
export const messageUrlRegExp = new RegExp(`^${escapeRegExp(getOrigin())}/mail/message/(\\d+)$`);
const recordUrlRegExp = new RegExp(`^${escapeRegExp(getOrigin())}/odoo/\\S+$`);
const MENTION_CLASSNAMES = new Set([
    "o_mail_redirect",
    "o_message_redirect",
    "o_channel_redirect",
    "o-discuss-mention",
]);
export const PARTNER_MENTION_SELECTOR = "a.o_mail_redirect, .o-discuss-readonly-mention";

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
const JS_HANDLED_LINK_ATTRIBUTES = new Set(["oeId", "oeModel", "oeType"]);
const INLINE_FORMAT_TAGS = new Set(["B", "CODE", "EM", "I", "S", "STRONG", "U"]);

/**
 * @param {string|ReturnType<markup>} rawBody
 * @param {Object} [param1]
 * @param {Object} [param1.validMentions]
 * @param {import("models").Persona[]} [param1.validMentions.partners]
 * @param {import("models").Thread[]} [param1.thread]
 * @param {boolean} [param1.trim=true] whether the text content should be trimmed or not.
 *   Trim is useful for when posting message and having the auto-trim of content, but when using auto-sync between html and text the whitespaces should be preserved and should have trim=false.
 * @returns {Promise<string|ReturnType<markup>>}
 */
export function prettifyMessageText(rawBody, { validMentions = {}, thread, trim = true } = {}) {
    if (rawBody instanceof markup().constructor) {
        // markup is already "pretty"
        return rawBody;
    }
    let body = trim ? htmlTrim(rawBody) : htmlJoin([rawBody]);
    body = htmlReplace(body, /(\r|\n)/g, () => markup`<br/>`);
    body = htmlReplace(body, /&nbsp;/g, () => " ");
    body = trim ? htmlTrim(body) : htmlJoin([body]);
    // This message will be received from the mail composer as html content
    // subtype but the urls will not be linkified. If the mail composer
    // takes the responsibility to linkify the urls we end up with double
    // linkification a bit everywhere. Ideally we want to keep the content
    // as text internally and only make html enrichment at display time but
    // the current design makes this quite hard to do.
    body = generateMentionsLinks(body, { ...validMentions, thread });
    body = parseAndTransform(body, addLink);
    body = convertWhitespaceToNbsp(body);
    return body;
}

/**
 * @param {string|ReturnType<markup>} htmlBody
 */
export async function generateEmojisOnHtml(htmlBody, { allowEmojiLoading = true } = {}) {
    let body = htmlBody;
    if (allowEmojiLoading && !emojiLoader.loaded) {
        await emojiLoader.load();
    }
    if (emojiLoader.loaded) {
        body = _generateEmojisOnHtml(body);
    }
    return body;
}

/**
 * @param {string|ReturnType<markup>} rawBody
 * @param {Object} validMentions
 * @param {import("models").Persona[]} validMentions.partners
 * @param rawBody {string|ReturnType<markup>}
 * @param validRecords {Object}
 * @param validRecords.partners {Partner}
 */
export async function prettifyMessageContent(
    rawBody,
    { validMentions = [], allowEmojiLoading = true } = {}
) {
    let body = prettifyMessageText(rawBody, { validMentions });
    body = await generateEmojisOnHtml(body, { allowEmojiLoading });
    return body;
}

/**
 * WARNING: this is not enough to unescape potential XSS contained in htmlString, transformFunction
 * should handle it or it should be handled after/before calling parseAndTransform. So if the result
 * of this function is used in a t-raw, be very careful.
 *
 * @param {string|ReturnType<markup>} htmlString
 * @param {function} transformFunction
 * @returns {ReturnType<markup>}
 */
export function parseAndTransform(htmlString, transformFunction) {
    const div = document.createElement("div");
    try {
        setElementContent(div, htmlString);
    } catch {
        div.appendChild(createElementWithContent("pre", htmlString));
    }
    return _parseAndTransform(Array.from(div.childNodes), transformFunction);
}

/**
 * @param {Node[]} nodes
 * @param {function} transformFunction with:
 *   param node
 *   param function
 *   return string
 * @return {ReturnType<markup>}
 */
function _parseAndTransform(nodes, transformFunction) {
    if (!nodes) {
        return;
    }
    return htmlJoin(
        Object.values(nodes).map((node) =>
            transformFunction(node, function () {
                return _parseAndTransform(node.childNodes, transformFunction);
            })
        )
    );
}

/**
 * Marks the link to a message of this database, and tells whether it is one.
 *
 * @param {HTMLAnchorElement} link
 */
export function markMessageLink(link) {
    const messageId = messageUrlRegExp.exec(link.getAttribute("href"))?.[1];
    if (!messageId) {
        return false;
    }
    for (const [name, value] of Object.entries({
        "data-oe-id": messageId,
        "data-oe-model": "mail.message",
    })) {
        if (link.getAttribute(name) !== value) {
            link.setAttribute(name, value);
        }
    }
    if (!link.classList.contains("o_message_redirect")) {
        link.classList.add("o_message_redirect");
    }
    return true;
}

/**
 * Params of the record opened by a link to this database, as parsed by the web client router.
 *
 * @param {string} [href]
 */
export function getRecordLinkParams(href) {
    if (!recordUrlRegExp.test(href ?? "") || !URL.canParse(href)) {
        return;
    }
    const url = new URL(href);
    // the browser opens the normalized URL, e.g. without its dot segments
    if (url.href !== href) {
        return;
    }
    let state;
    try {
        state = router.urlToState(url);
    } catch {
        return; // e.g. a malformed percent-encoding in the query
    }
    const { action, active_id, model, resId } = state;
    if (Number.isInteger(resId) && (action || model)) {
        return { action, active_id, model, resId };
    }
}

/**
 * @param {string} text
 * @return {ReturnType<markup>} linkified text
 */
function linkify(text) {
    let curIndex = 0;
    let result = "";
    let match;
    while ((match = urlRegexp.exec(text)) !== null) {
        const url = match[0];
        const fixedUrl = !/^https?:\/\//i.test(url) ? `http://${url}` : url;
        if (!URL.canParse(fixedUrl)) {
            continue;
        }
        result = htmlJoin([result, text.slice(curIndex, match.index)]);
        const { href } = URL.parse(fixedUrl);
        const link = document.createElement("a");
        setAttributes(link, {
            target: "_blank",
            rel: "noreferrer noopener",
            href,
        });
        link.textContent = url;
        markMessageLink(link);
        result = htmlJoin([result, getOuterHtml(link)]);
        curIndex = match.index + match[0].length;
    }
    return htmlJoin([result, text.slice(curIndex)]);
}

/**
 * @param {Node} node
 * @param {function} transformFunction
 * @return {ReturnType<markup>}
 */
export function addLink(node, transformChildren) {
    if (node.nodeType === 3) {
        // text node
        const linkified = linkify(node.textContent);
        if (linkified.toString() !== node.textContent) {
            const div = createElementWithContent("div", linkified);
            for (const childNode of [...div.childNodes]) {
                node.parentNode.insertBefore(childNode, node);
            }
            node.parentNode.removeChild(node);
            return linkified;
        }
        return node.textContent;
    }
    if (node.tagName === "A") {
        return getOuterHtml(node);
    }
    transformChildren();
    return getOuterHtml(node);
}

/**
 * Generate a mention element (link or span) with the provided metadata.
 *
 * @param {Object} [param0={}]
 * @param {string} [param0.className] CSS class name for the mention element
 * @param {number} [param0.id] Record ID of the mentioned entity
 * @param {string} [param0.model] Model name of the mentioned entity
 * @param {TranslatedString} param0.text Display text for the mention
 * @param {boolean} [param0.readonly] If true, returns a non-clickable span; if false, returns a clickable link
 * @returns {HTMLElement} Either an HTMLSpanElement(readonly) or HTMLAnchorElement(clickable)
 */
export function generateMentionElement({ className, id, model, text, readonly }) {
    if (readonly) {
        const span = document.createElement("span");
        setAttributes(span, {
            class: "o-discuss-readonly-mention",
            "data-oe-id": id,
            "data-oe-model": model,
            contenteditable: "false",
        });
        span.textContent = String(text);
        return span;
    }
    const link = document.createElement("a");
    setAttributes(link, {
        href: router.stateToUrl({ model: model, resId: id }),
        class: className,
        "data-oe-id": id,
        "data-oe-model": model,
        target: "_blank",
        contenteditable: "false",
    });
    link.textContent = String(text);
    return link;
}

/**
 * Name used to mention a partner, without leading/trailing spaces so that
 * the mention text stays identical everywhere it is built or searched.
 *
 * @param {import("models").ResPartner} partner
 * @param {import("models").Thread} [thread]
 * @returns {string}
 */
export function getPartnerMentionName(partner, thread) {
    return (thread?.getPersonaName?.(partner) || partner.name || partner.displayEmail || "").trim();
}

/**
 * @param {import("models").ResPartner} partner
 * @param {Object} [params]
 * @param {import("models").Thread} [params.thread]
 * @param {boolean} [params.readonly=false] If true, returns a non-clickable mention (<span>)
 *   instead of a link (<a>). Used for log notes where external partners should not be clickable.
 */
export function generatePartnerMentionElement(partner, { thread, readonly } = {}) {
    return generateMentionElement({
        className: "o_mail_redirect",
        id: partner.id,
        model: "res.partner",
        text: `@${getPartnerMentionName(partner, thread)}`,
        readonly,
    });
}

/** @param {import("models").ResRole} role */
export function generateRoleMentionElement(role) {
    return generateMentionElement({
        className: "o-discuss-mention",
        id: role.id,
        model: "res.role",
        text: `@${role.name}`,
    });
}

/** @param {string} label */
export function generateSpecialMentionElement(label) {
    const link = document.createElement("a");
    setAttributes(link, {
        class: "o-discuss-mention",
        contenteditable: "false",
    });
    link.textContent = `@${label}`;
    return link;
}

/**
 * @param {string|ReturnType<markup>} body
 * @param {Object} param1
 * @param {import("models").ResPartner[]} param1.partners
 * @param {import("models").ResRole[]} param1.roles
 * @param {string[]} param1.specialMentions
 * @param {import("models").Thread} param1.thread
 * @return {ReturnType<markup>}
 */
function generateMentionsLinks(body, { partners = [], roles = [], specialMentions = [], thread }) {
    const mentions = [];
    for (const partner of partners) {
        const placeholder = `@-mention-partner-${partner.id}!`;
        const text = `@${getPartnerMentionName(partner, thread)}`;
        mentions.push({
            link: generatePartnerMentionElement(partner, { thread }),
            placeholder,
            text,
        });
    }
    for (const mention of mentions.sort((m1, m2) => m2.text.length - m1.text.length)) {
        body = htmlReplace(body, mention.text, mention.placeholder);
    }
    for (const special of specialMentions) {
        const text = `@${special}`;
        const placeholder = `@-mention-special-${special}`;
        mentions.push({
            link: generateSpecialMentionElement(special),
            placeholder,
        });
        body = htmlReplace(body, text, placeholder);
    }
    for (const role of roles) {
        const placeholder = `@-mention-role-${role.id}`;
        const text = `@${role.name}`;
        mentions.push({
            link: generateRoleMentionElement(role),
            placeholder,
        });
        body = htmlReplace(body, text, placeholder);
    }
    for (const mention of mentions) {
        const link = mention.link;
        body = htmlReplace(body, mention.placeholder, getOuterHtml(link));
    }
    return htmlEscape(body);
}

/**
 * @private
 * @param {string|ReturnType<markup>} htmlString
 */
function _generateEmojisOnHtml(htmlString) {
    for (const emoji of emojiLoader.emojis) {
        for (const source of emoji.shortcodes.concat(emoji.emoticons)) {
            const escapedSource = htmlEscape(source);
            const regexp = new RegExp(
                "(\\s|^)(" + escapeRegExp(escapedSource) + ")(?=\\s|$|<)",
                "g"
            );
            htmlString = htmlReplace(htmlString, regexp, (_, group1) => group1 + emoji.codepoints);
        }
    }
    return htmlEscape(htmlString);
}

/**
 * @param {string|ReturnType<markup>} body
 * @returns {ReturnType<markup>}
 */
export function prepareBodyForEditing(body) {
    const bodyEl = createElementFromContent(body);
    for (const block of bodyEl.querySelectorAll(".o_mail_reply_hide")) {
        block.classList.remove("o_mail_reply_hide");
    }
    // for mentioned partner
    for (const mention of bodyEl.querySelectorAll(".o_mail_redirect")) {
        mention.setAttribute("contenteditable", false);
    }
    // for special mentions
    for (const mention of bodyEl.querySelectorAll(".o-discuss-mention")) {
        mention.setAttribute("contenteditable", false);
    }
    // The "(edited)" label is added by the server and must never be editable.
    // Remove it so that CTRL+A does not select it and it is always re-added at
    // the end by the server upon saving.
    for (const edited of bodyEl.querySelectorAll(".o-mail-Message-edited")) {
        edited.remove();
    }
    return getInnerHtml(bodyEl);
}

/**
 * @param {string|ReturnType<markup>} htmlString
 * @returns {string}
 */
export function htmlToTextContentInline(htmlString) {
    htmlString = htmlReplace(htmlString, /<br\s*\/?>/gi, () => " ");
    return createElementFromContent(htmlString)
        .textContent.trim()
        .replace(/[\n\r]/g, "")
        .replace(/\s\s+/g, " ");
}

export function convertBrToLineBreak(str, { trim = true } = {}) {
    const regex = trim ? /<br\s*\/?>/gi : /<br\/?>/gi;
    str = htmlReplace(str, regex, () => "\n");
    if (!trim) {
        str = htmlReplace(str, / /g, () => markup`&nbsp;`);
    }
    return createElementFromContent(str).textContent.replaceAll(nbsp, " ");
}

export function convertLineBreakToBr(str) {
    return htmlReplace(str, /(\r|\n)/g, () => markup`<br/>`);
}

/**
 * @param {string|ReturnType<markup>} content
 * @returns {ReturnType<markup>}
 */
function convertWhitespaceToNbsp(content) {
    const body = createElementFromContent(content);

    /** @param {Node | null} node */
    const replaceWhitespaceInNodes = (node) => {
        while (node) {
            if (node.nodeType === Node.TEXT_NODE) {
                node.nodeValue = node.nodeValue.replace(/\s{2}/g, ` ${nbsp}`);
            } else if (
                node.nodeType === Node.ELEMENT_NODE &&
                ![...MENTION_CLASSNAMES].some((cls) => node.classList.contains(cls))
            ) {
                replaceWhitespaceInNodes(node.firstChild);
            }
            node = node.nextSibling;
        }
    };
    replaceWhitespaceInNodes(body.firstChild);
    return getInnerHtml(body);
}

/**
 * @param {string|ReturnType<markup>} content
 * @returns {ReturnType<markup>}
 */
export function trimEmptyBlocksAround(content) {
    if (isHtmlEmpty(content)) {
        return content;
    }
    const body = createElementFromContent(content);
    let changed = false;

    /** @param {ChildNode} node */
    const removeNode = (node) => {
        node.remove();
        changed = true;
    };

    /** @typedef {"start" | "end"} BoundarySide */

    /**
     * @param {Element | null | undefined} element
     * @param {BoundarySide} side
     * @returns {ChildNode | null}
     */
    const getBoundaryChild = (element, side) => {
        if (!element) {
            return null;
        }
        return side === "start" ? element.firstChild : element.lastChild;
    };

    /**
     * @param {Element | null | undefined} element
     * @param {BoundarySide} side
     */
    const trimTextNodes = (element, side) => {
        const node = getBoundaryChild(element, side);
        if (!node) {
            return;
        }
        if (node.nodeType === Node.TEXT_NODE) {
            const trimmed =
                side === "start" ? node.textContent.trimStart() : node.textContent.trimEnd();
            if (!trimmed) {
                removeNode(node);
                return trimTextNodes(element, side);
            }
            if (trimmed !== node.textContent) {
                node.textContent = trimmed;
                changed = true;
            }
        } else if (node.nodeType === Node.ELEMENT_NODE) {
            if (node.nodeName === "PRE") {
                // whitespaces are preserved in PRE tag
                return;
            }
            trimTextNodes(node, side);
            // isHtmlEmpty intentionally ignores images, which must not be trimmed.
            const containsImage = node.nodeName === "IMG" || node.querySelector("img");
            if (isHtmlEmpty(node.innerHTML) && !containsImage) {
                removeNode(node);
                return trimTextNodes(element, side);
            }
        }
    };
    trimTextNodes(body, "start");
    trimTextNodes(body, "end");
    return changed ? getInnerHtml(body) : content;
}

/**
 * Converts the content of an element to its inline representation.
 * - Links, mentions and text formats (bold, italic, underline, strike, code) are preserved
 * - For the rest: text content of nodes
 *
 * @param {Element} element modified in place
 * @returns {Element} the same element
 */
export function inlineElement(element) {
    const previewBody = element.ownerDocument.createElement("body");

    /** @param {HTMLElement} [node] */
    const isBlock = (node) =>
        node?.nodeType === Node.ELEMENT_NODE &&
        ["DIV", "LI", "OL", "P", "UL"].includes(node?.tagName);

    /**
     * @param {HTMLElement} parent
     * @param {string} [text]
     */
    const appendText = (parent, text) => {
        if (text) {
            parent.append(element.ownerDocument.createTextNode(text));
        }
    };

    /**
     * @param {HTMLElement} parent
     * @param {HTMLElement[]} nodes
     */
    const appendInlinePreviewChildren = (parent, nodes) => {
        for (let index = 0; index < nodes.length; index++) {
            const node = nodes[index];
            appendInlinePreview(parent, node);
            if (isBlock(node) && isBlock(nodes[index + 1])) {
                appendText(parent, nbsp);
            }
        }
    };

    /**
     * @param {HTMLElement} parent
     * @param {HTMLElement} node
     */
    const appendInlinePreview = (parent, node) => {
        if (node.nodeType === Node.TEXT_NODE) {
            appendText(parent, node.textContent);
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) {
            return;
        }
        if (node.tagName === "BR") {
            appendText(parent, nbsp);
            return;
        }
        if (node.tagName === "A") {
            const href = node.getAttribute("href");
            if ([...node.classList].some((cls) => MENTION_CLASSNAMES.has(cls))) {
                parent.append(node);
            } else if (
                Object.keys(node.dataset).some((attr) => JS_HANDLED_LINK_ATTRIBUTES.has(attr))
            ) {
                appendText(parent, node.textContent);
            } else if (href) {
                const link = element.ownerDocument.createElement("a");
                link.setAttribute("href", href);
                for (const attr of ["target", "rel"]) {
                    if (node.hasAttribute(attr)) {
                        link.setAttribute(attr, node.getAttribute(attr));
                    }
                }
                link.append(element.ownerDocument.createTextNode(href));
                parent.append(link);
            }
            return;
        }
        if (INLINE_FORMAT_TAGS.has(node.tagName)) {
            const formatEl = element.ownerDocument.createElement(node.tagName);
            if (node.classList.contains("o_inline_code")) {
                formatEl.classList.add("o_inline_code");
            }
            appendInlinePreviewChildren(formatEl, [...node.childNodes]);
            parent.append(formatEl);
            return;
        }
        appendInlinePreviewChildren(parent, [...node.childNodes]);
    };

    appendInlinePreviewChildren(previewBody, [...element.childNodes]);
    element.replaceChildren(...previewBody.childNodes);
    return element;
}

const r = String.raw;

const ADDRESS = r`<([^<>@]*@[^<>]*)>`;
/**
 * We want to use "<" as a delimiter to detect where the name ends and the email
 * address starts. Problem: "<" and ">" are valid characters in a name if the
 * name is quoted. Solution: first, try to match a quoted name, which is easy
 * using unescaped quotes as delimiters. If there is no match, it's safe to
 * proceed with a regex that uses "<" as a delimiter, because that character
 * isn't allowed outside of a quoted name.
 */
const QUOTED_NAME = r`"((?:[^"\\]|\\.)*)"`;
const UNQUOTED_NAME = r`([^<]*)`;
const QUOTED_NAME_AND_ADDRESS = new RegExp(r`^${QUOTED_NAME}\s*${ADDRESS}`);
const NAME_AND_ADDRESS = new RegExp(r`^${UNQUOTED_NAME}${ADDRESS}`);

/**
 * Parses a mailbox:
 * "Tagada <tagada@example.com>" -> ["Tagada", "tagada@example.com"]
 * https://www.rfc-editor.org/info/rfc5322/#section-3.4
 *
 * NOT intended for email validation.
 *
 * @param {string} text
 * @returns {[string, string]} [name, email], with email "" if text has no address
 */
export function parseEmail(text) {
    text = text ? text.trim() : "";
    let match = text.match(QUOTED_NAME_AND_ADDRESS);
    if (match) {
        const name = match[1].replace(/\\(.)/g, "$1").trim();
        const email = match[2].trim();
        return [name || email, email];
    }
    match = text.match(NAME_AND_ADDRESS);
    if (match) {
        // remove spaces and stray quotes now, rather than in the regex, as
        // skipping spaces in the regex would make it quadratic
        const name = match[1].trim().replace(/(^"|"$)/g, "");
        const email = match[2].trim();
        return [name || email, email];
    }
    if (text.includes("@")) {
        return [text, text];
    }
    return [text, ""];
}

/**
 * Match Country Subdivision Flags.
 * Black Flag emoji + tag-encoded subdivision name + cancel tag
 * Example:
 * 🏴 + [B] + [E] + [W] + [A] + [L] + [CANCEL] = Flag for Wallonia (BE-WAL)
 */
const SUBDIVISION_FLAG = r`🏴[\u{E0020}-\u{E007E}]+\u{E007F}`;
/**
 * Match Keycaps (e.g., 5️⃣, #️⃣).
 * Numpad character + Variation Selector-16 + Combining Enclosing Keycap
 */
const KEYCAP = r`[#*\d]\uFE0F\u20E3`;
const EMOJI_WITH_SKIN_TONE = r`\p{Emoji_Modifier_Base}\p{Emoji_Modifier}`;
/**
 * Match "regular" emojis.
 * iOS keyboard sometimes appends an extraneous Variation Selector-16, which the
 * optional \uFE0F accounts for.
 */
const EMOJI_PRESENTATION = r`\p{Emoji_Presentation}\uFE0F?`;
/**
 * Match "text-default" emojis (☃, ♥, ☂) that are followed by a Variation
 * Selector-16 (U+FE0F), enabling their emoji representation (☃ → ☃️).
 * Negative lookahead prevents matching incomplete keycap sequences.
 */
const QUALIFIED_TEXT = r`(?![#*\d])\p{Emoji}\uFE0F`;
const EMOJI = r`(?:${SUBDIVISION_FLAG}|${KEYCAP}|${EMOJI_WITH_SKIN_TONE}|${EMOJI_PRESENTATION}|${QUALIFIED_TEXT})`;
export const EMOJI_REGEX = new RegExp(
    r`\p{Regional_Indicator}{2}|` + // Regional Indicator pairs (e.g., 🇧🇪)
        r`${EMOJI}(?:\u200D${EMOJI})*`, // Zero Width Joiner sequences (e.g., 👨‍👩‍👧‍👦)
    "gu"
);

/**
 * Wrap emojis present in `element` with a title.
 *
 * @param {Element} element modified in place
 * @returns {Element} the same element
 */
export function decorateEmojis(element) {
    if (!emojiLoader.loaded) {
        return element;
    }
    const nodes = element.ownerDocument.evaluate(
        ".//text()",
        element,
        null,
        XPathResult.UNORDERED_NODE_SNAPSHOT_TYPE,
        null
    );
    for (let i = 0; i < nodes.snapshotLength; i++) {
        const node = nodes.snapshotItem(i);
        const span = document.createElement("span");
        setElementContent(
            span,
            htmlReplaceAll(node.textContent, EMOJI_REGEX, (codepoints) => {
                if (!emojiLoader.map.has(codepoints)) {
                    return codepoints;
                }
                const title = formatList(emojiLoader.map.get(codepoints).shortcodes, {
                    style: "unit-narrow",
                });
                return markup`<span class="o-mail-emoji" title="${title}">${codepoints}</span>`;
            })
        );
        node.replaceWith(...span.childNodes);
    }
    return element;
}

/**
 * Converts an object of key/value to string, where object represents a attClass with OWL syntax object
 * and value is evaluation of each key.
 * Example: "attClassObjectToString({ a: 1, b: 0, c: 1 })" converts to "a c".
 */
export function attClassObjectToString(obj) {
    return Object.entries(obj)
        .filter(([_, val]) => val)
        .map(([key, _]) => key)
        .join(" ");
}
