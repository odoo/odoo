/**
 * What is copied from the page in translate mode, without the markers.
 * Otherwise they would be pasted elsewhere (a ticket, an email...), invisible.
 */
import { browser } from "@web/core/browser/browser";
import { hasMarker, stripMarkers } from "../core/markers";

/**
 * A selection copied or cut (Ctrl+C, Ctrl+X, the context menu).
 * Something else, like the HTML editor, may already have set what is copied.
 * Then the markers are removed from what it set.
 *
 * @param {ClipboardEvent} ev
 */
export function copyWithoutMarkers(ev) {
    if (!ev.clipboardData) {
        return;
    }
    if (ev.defaultPrevented) {
        for (const type of ev.clipboardData.types) {
            if (type.startsWith("text/")) {
                ev.clipboardData.setData(type, stripMarkers(ev.clipboardData.getData(type)));
            }
        }
        return;
    }
    const doc = ev.target?.ownerDocument || document;
    const field = doc.activeElement;
    let text;
    let html = null;
    let editable;
    if (field && "selectionStart" in field && typeof field.value === "string") {
        text = field.value.slice(field.selectionStart ?? 0, field.selectionEnd ?? 0);
        editable = !field.readOnly && !field.disabled;
    } else {
        const selection = doc.getSelection();
        if (!selection || selection.isCollapsed) {
            return;
        }
        text = selection.toString();
        const container = doc.createElement("div");
        for (let i = 0; i < selection.rangeCount; i++) {
            container.append(selection.getRangeAt(i).cloneContents());
        }
        html = container.innerHTML;
        const node = selection.anchorNode;
        const element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
        editable = Boolean(element?.isContentEditable);
    }
    if (!hasMarker(text) && !hasMarker(html || "")) {
        // Nothing to remove. The browser copies it as usual, with the styles it resolves itself.
        return;
    }
    ev.clipboardData.setData("text/plain", stripMarkers(text));
    if (html) {
        ev.clipboardData.setData("text/html", stripMarkers(html));
    }
    ev.preventDefault();
    if (ev.type === "cut" && editable) {
        // Once prevented, the cut no longer removes the selection.
        // So remove it as the browser would, with the input events and the undo history.
        doc.execCommand("delete");
    }
}

/**
 * Remove the markers from what the code copies (the copy buttons of fields, of error dialogs...).
 *
 * @returns {() => void} undo
 */
export function patchClipboard() {
    const clipboard = browser.navigator.clipboard;
    if (!clipboard) {
        return () => {};
    }
    const { writeText, write } = clipboard;
    clipboard.writeText = (text) => writeText.call(clipboard, stripMarkers(text));
    if (write) {
        // The items are passed on right away, without waiting for their content.
        // Safari only allows writing during the click.
        clipboard.write = (items) => write.call(clipboard, items.map(stripItemMarkers));
    }
    return () => {
        clipboard.writeText = writeText;
        clipboard.write = write;
    };
}

/**
 * @param {ClipboardItem} item
 */
function stripItemMarkers(item) {
    const data = {};
    for (const type of item.types) {
        data[type] = item
            .getType(type)
            .then(async (blob) =>
                type.startsWith("text/")
                    ? new Blob([stripMarkers(await blob.text())], { type })
                    : blob
            );
    }
    return new ClipboardItem(data);
}
