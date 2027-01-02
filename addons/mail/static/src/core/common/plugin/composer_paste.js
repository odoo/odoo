import { isWhitelistedClass } from "@html_editor/core/clipboard_plugin";

export const PRESERVED_CLASSNAMES = new Set([
    "o_mail_redirect",
    "o_message_redirect",
    "o_record_redirect",
    "o-discuss-mention",
]);

/**
 * Removes the style and the classes of an element pasted in a composer, except the classes of mentions
 * and buttons. Buttons open in a new tab.
 *
 * @param {HTMLElement} node
 */
export function cleanComposerPastedAttributes(node) {
    const isButton = node.matches("a.btn");
    node.removeAttribute("style");
    if (isButton) {
        node.target = "_blank";
    }
    if (node.hasAttribute("class")) {
        const preservedClasses = [...node.classList].filter(
            (className) =>
                PRESERVED_CLASSNAMES.has(className) || (isButton && isWhitelistedClass(className))
        );
        if (preservedClasses.length) {
            node.className = preservedClasses.join(" ");
        } else {
            node.removeAttribute("class");
        }
    }
}
