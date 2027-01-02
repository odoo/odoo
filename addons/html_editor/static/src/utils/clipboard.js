/**
 * Add origin to relative img src.
 * @param {Document} doc
 * @param {string} origin
 */
function prependOriginToImages(doc, origin) {
    doc.querySelectorAll("img").forEach((img) => {
        const src = img.getAttribute("src");
        if (src && !/^(http|\/\/|data:)/.test(src)) {
            img.src = origin + (src.startsWith("/") ? src : "/" + src);
        }
    });
}

/**
 * Fills clipboard or dataTransfer data, including the
 * application/vnd.odoo.odoo-editor MIME type so it can be recognized
 * when pasted or dropped inside an editor.
 *
 * @param {ClipboardEvent | DragEvent} ev - The event on which to set the data.
 * @param {'clipboardData' | 'dataTransfer'} transferObjectProperty
 * @param {DocumentFragment} clonedContents
 * @param {Object} [options]
 * @param {boolean} [options.setEditorTransferData=true]
 * @param {string} [options.textContent]
 */

export function fillHtmlTransferData(
    ev,
    transferObjectProperty,
    clonedContents,
    { setEditorTransferData = true, textContent } = {}
) {
    const doc = ev.target.ownerDocument;
    const dataHtmlElement = doc.createElement("data");
    dataHtmlElement.append(clonedContents);
    prependOriginToImages(dataHtmlElement, doc.defaultView.location.origin);
    const htmlContent = dataHtmlElement.innerHTML;
    if (textContent) {
        ev[transferObjectProperty].setData("text/plain", textContent);
    }
    ev[transferObjectProperty].setData("text/html", htmlContent);
    if (setEditorTransferData) {
        ev[transferObjectProperty].setData("application/vnd.odoo.odoo-editor", htmlContent);
    }
}

/**
 * Fill the clipboard with the current selection, html included, so that it
 * keeps its formatting once pasted in an editor. Meant as a `copy` handler for
 * readonly content.
 *
 * @param {ClipboardEvent} ev
 */
export function fillClipboardWithSelection(ev) {
    ev.preventDefault();
    const selection = ev.target.ownerDocument.defaultView.getSelection();
    const range = selection.getRangeAt(0);
    const clonedContents = range.cloneContents();
    requireEmbeddedComponentsPlugin(clonedContents);
    fillHtmlTransferData(ev, "clipboardData", clonedContents, {
        setEditorTransferData: !isInRenderedPartOfEmbeddedComponent(range.commonAncestorContainer),
        textContent: selection.toString(),
    });
}

/**
 * Whether the node is in what an embedded component rendered, outside of its
 * editable parts. Like a copy from a non editable node in the editor, such
 * content should not be pasted as editor content, as it would keep the
 * component's structure and classes (e.g. code highlighting, toolbars).
 *
 * @param {Node} node
 * @returns {boolean}
 */
function isInRenderedPartOfEmbeddedComponent(node) {
    const element = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    return !!element
        ?.closest("[data-embedded], [data-embedded-editable]")
        ?.hasAttribute("data-embedded");
}

/**
 * Mark the embedded components as requiring the embedded components plugin,
 * as the editor does on copy, so that editors without it (e.g. the composer)
 * drop them on paste instead of keeping what they rendered. Code blocks are
 * excluded, so they are pasted there as a plain `<pre>`.
 *
 * @param {DocumentFragment} content
 */
function requireEmbeddedComponentsPlugin(content) {
    for (const host of content.querySelectorAll(
        "[data-embedded]:not([data-embedded='readonlySyntaxHighlighting'])"
    )) {
        const plugins = host.dataset.requirePlugins?.split(",") || [];
        plugins.push("embeddedComponents");
        host.dataset.requirePlugins = plugins.join(",");
    }
}
