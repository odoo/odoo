import { Plugin } from "@html_editor/plugin";
import { isBlock, closestBlock } from "@html_editor/utils/blocks";
import { splitTextNode, unwrapContents } from "@html_editor/utils/dom";
import { isElement, isTextNode, isVisible, isZwnbsp } from "@html_editor/utils/dom_info";
import { closestElement, selectElements, findFurthest } from "@html_editor/utils/dom_traversal";
import { DIRECTIONS, nodeSize } from "@html_editor/utils/position";
import { withSequence } from "@html_editor/utils/resource";
import { DISABLED_NAMESPACE } from "./toolbar/toolbar_plugin";

/** @typedef {((codeElement: HTMLElement) => HTMLElement)[]} to_inline_code_processors */

export class InlineCodePlugin extends Plugin {
    static id = "inlineCode";
    static dependencies = ["clipboard", "feff", "history", "input", "selection", "split"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        on_input_handlers: this.onInput.bind(this),
        on_selectionchange_handlers: this.handleSelectionChange.bind(this),
        normalize_processors: this.normalize.bind(this),

        /** Providers */
        feff_providers: (root, cursors) =>
            selectElements(root, ".o_inline_code").flatMap((code) =>
                this.dependencies.feff.surroundWithFeffs(code, cursors)
            ),
        toolbar_namespace_providers: withSequence(70, (targetedNodes) => {
            const hasInlineCode = targetedNodes.some((node) =>
                closestElement(node, "code.o_inline_code")
            );
            if (
                targetedNodes.length &&
                hasInlineCode &&
                targetedNodes.every(
                    (node) => closestElement(node, "code.o_inline_code") || !isVisible(node)
                )
            ) {
                return DISABLED_NAMESPACE;
            }
        }),

        /** Overrides */
        are_similar_elements_overrides: ({ node, node2 }) => {
            if (node.matches("code.o_inline_code") && node2.matches("code.o_inline_code")) {
                return true;
            }
        },
        paste_overrides: (selection, clipboardData) => {
            const caretNode =
                selection.direction === DIRECTIONS.RIGHT
                    ? selection.anchorNode
                    : selection.focusNode;
            if (closestElement(caretNode, "code.o_inline_code")) {
                this.dependencies.clipboard.pasteText(clipboardData.getData("text/plain"));
                return true;
            }
        },

        /** Predicates */
        is_formattable_node_predicates: (node) => {
            if (closestElement(node, "code.o_inline_code")) {
                return false;
            }
        },
        should_show_hint_predicates: (el) => {
            // The FEFFs around a space make it visible.
            if (
                [...selectElements(el, "code.o_inline_code")].some((code) =>
                    code.textContent.replaceAll("\ufeff", "")
                )
            ) {
                return false;
            }
        },
        is_powerbox_available_predicates: (node) => {
            if (closestElement(node, "code.o_inline_code")) {
                return false;
            }
        },
        is_link_allowed_on_selection_predicates: () => {
            const targetedNodes = this.dependencies.selection.getTargetedNodes();
            if (
                targetedNodes.length &&
                targetedNodes.every((node) => closestElement(node, "code.o_inline_code"))
            ) {
                return false;
            }
        },
    };

    setup() {
        this.addDomListener(this.document, "keydown", this.onKeyDown.bind(this));
    }

    handleSelectionChange() {
        if (this.historySavePointRestore) {
            delete this.historySavePointRestore;
        }
    }

    onKeyDown() {
        delete this.historySavePointRestore;
        const selection = this.dependencies.selection.getEditableSelection();
        if (
            selection.isCollapsed ||
            closestElement(selection.anchorNode, "code") ||
            closestElement(selection.focusNode, "code")
        ) {
            return;
        }
        const targetBlocks = this.dependencies.selection.getTargetedBlocks();
        const hasTextNode = this.dependencies.selection.getTargetedNodes().some(isTextNode);
        if (targetBlocks.size === 1 && hasTextNode) {
            this.historySavePointRestore = this.dependencies.history.makeSavePoint();
        }
    }

    onInput(ev) {
        const selection = this.dependencies.selection.getEditableSelection();
        if (ev.data !== "`" || closestElement(selection.anchorNode, "code")) {
            return;
        }
        if (this.historySavePointRestore) {
            this.historySavePointRestore();
            let { anchorNode, anchorOffset, focusNode, focusOffset, direction } =
                this.dependencies.split.splitSelection();
            const blockEl = closestBlock(anchorNode);
            // Adjust if anchor/focus directly equals block element
            const deepChild = (node, offset) => (node === blockEl ? node.childNodes[offset] : node);
            anchorNode = deepChild(anchorNode, anchorOffset);
            focusNode = deepChild(focusNode, focusOffset);
            if (direction === DIRECTIONS.LEFT) {
                // Swap anchorNode and focusNode
                [anchorNode, anchorOffset, focusNode, focusOffset] = [
                    focusNode,
                    focusOffset,
                    anchorNode,
                    anchorOffset,
                ];
            }
            const furthestAnchorElement = findFurthest(anchorNode, blockEl, (n) => !isBlock(n));
            let start = this.dependencies.split.splitAroundUntil(anchorNode, furthestAnchorElement);
            const furthestFocusElement = findFurthest(focusNode, blockEl, (n) => !isBlock(n));
            const end = this.dependencies.split.splitAroundUntil(focusNode, furthestFocusElement);

            let codeElement = this.document.createElement("code");
            codeElement.classList.add("o_inline_code");
            start.before(codeElement);
            while (start) {
                if (isElement(start)) {
                    for (const code of selectElements(start, "code")) {
                        start = unwrapContents(code)[0];
                    }
                }
                const next = start.nextSibling;
                if (start.nodeName === "IMG") {
                    // Only create <code> if we still have nodes to process
                    // after this one.
                    if (start !== end && next) {
                        codeElement = this.document.createElement("code");
                        codeElement.classList.add("o_inline_code");
                    }
                } else {
                    if (!codeElement.isConnected) {
                        start.before(codeElement);
                    }
                    codeElement.appendChild(start);
                }
                if (start === end) {
                    break;
                }
                start = next;
            }
            codeElement = this.processThrough("to_inline_code_processors", codeElement);
            this.dependencies.selection.setSelection({
                anchorNode: codeElement,
                anchorOffset: nodeSize(codeElement),
            });
            this.dependencies.history.commit();
            delete this.historySavePointRestore;
            return;
        }

        // We just inserted a backtick, check if there was another
        // one in the text.
        let textNode = selection.startContainer;
        const wholeText = textNode.wholeText;
        const textHasTwoTicks = /`[^ `][^`]*`/.test(wholeText);
        // We don't apply the code tag if there is no content between the two `
        if (textHasTwoTicks && wholeText.replace(/`/g, "").length) {
            let offset = selection.startOffset;
            let sibling = textNode.previousSibling;
            while (sibling && sibling.nodeType === Node.TEXT_NODE) {
                if (!isZwnbsp(sibling)) {
                    offset += sibling.textContent.length;
                }
                sibling.textContent += textNode.textContent;
                textNode.remove();
                textNode = sibling;
                sibling = sibling.previousSibling;
            }
            sibling = textNode.nextSibling;
            while (sibling && sibling.nodeType === Node.TEXT_NODE) {
                if (!isZwnbsp(sibling)) {
                    textNode.textContent += sibling.textContent;
                }
                sibling.remove();
                sibling = sibling.nextSibling;
            }
            this.dependencies.selection.setSelection({
                anchorNode: textNode,
                anchorOffset: offset,
            });
            this.dependencies.history.commit();
            const insertedBacktickIndex = offset - 1;
            const textBeforeInsertedBacktick = textNode.textContent.substring(
                0,
                insertedBacktickIndex
            );
            let startOffset, endOffset;
            const isClosingForward = textBeforeInsertedBacktick.includes("`");
            if (isClosingForward) {
                // There is a backtick before the new backtick.
                startOffset = textBeforeInsertedBacktick.lastIndexOf("`");
                endOffset = insertedBacktickIndex;
            } else {
                // There is a backtick after the new backtick.
                const textAfterInsertedBacktick = textNode.textContent.substring(offset);
                startOffset = insertedBacktickIndex;
                endOffset = offset + textAfterInsertedBacktick.indexOf("`");
            }
            // Split around the backticks if needed so text starts
            // and ends with a backtick.
            if (endOffset && endOffset < textNode.textContent.length) {
                splitTextNode(textNode, endOffset + 1, DIRECTIONS.LEFT);
            }
            if (startOffset) {
                splitTextNode(textNode, startOffset);
            }
            const splitLimit = findFurthest(textNode, closestBlock(textNode), (n) => !isBlock(n));
            const splitNode = this.dependencies.split.splitAroundUntil(textNode, splitLimit);
            // Insert code element with plain text.
            const codeElement = this.document.createElement("code");
            codeElement.classList.add("o_inline_code");
            // Remove ticks from the text content.
            codeElement.textContent = splitNode.textContent.substring(
                1,
                splitNode.textContent.length - 1
            );
            splitNode.replaceWith(codeElement);
            if (!codeElement.textContent.length) {
                this.dependencies.history.commit();
                this.dependencies.selection.setSelection({
                    anchorNode: codeElement.firstChild,
                    anchorOffset: 1,
                });
            } else if (isClosingForward) {
                // Move selection out of code element.
                this.dependencies.history.commit();
                this.dependencies.selection.setSelection({
                    anchorNode: codeElement.nextSibling,
                    anchorOffset: 1,
                });
            } else {
                this.dependencies.history.commit();
                this.dependencies.selection.setSelection({
                    anchorNode: codeElement.firstChild,
                    anchorOffset: 0,
                });
            }
        }
    }

    normalize(rootEl) {
        for (const el of selectElements(rootEl, "code.o_inline_code")) {
            if (
                [...el.childNodes].every(
                    (node) => node.nodeType === Node.TEXT_NODE && /^\uFEFF*$/.test(node.nodeValue)
                )
            ) {
                el.remove();
            }
        }
        return rootEl;
    }
}
