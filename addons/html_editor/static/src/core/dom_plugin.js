import { Plugin, shared } from "../plugin";
import { closestBlock, isBlock } from "../utils/blocks";
import {
    cleanTrailingBR,
    fillEmpty,
    makeContentsInline,
    removeClass,
    removeStyle,
} from "../utils/dom";
import {
    isEditionBoundary,
    isContentEditable,
    isEmptyBlock,
    isEmpty,
    isListItemElement,
    isParagraphRelatedElement,
    isTextNode,
    isElement,
    isSelfClosingElement,
    isEditorTab,
    isPhrasingContent,
    isVisible,
    getDeepestEditablePosition,
} from "../utils/dom_info";
import {
    childNodes,
    children,
    closestElement,
    descendants,
    firstLeaf,
    lastLeaf,
    findUpTo,
    getConnectedParents,
} from "../utils/dom_traversal";
import { FONT_SIZE_CLASSES, TEXT_STYLE_CLASSES } from "../utils/formatting";
import { childNodeIndex, nodeSize, leftPos, rightPos } from "../utils/position";
import { normalizeCursorPosition, callbacksForCursorUpdate } from "@html_editor/utils/selection";
import {
    baseContainerGlobalSelector,
    createBaseContainer,
} from "@html_editor/utils/base_container";
import { withSequence } from "@html_editor/utils/resource";
import { isFakeLineBreak } from "@html_editor/utils/dom_state";
import { NATIVE_MUTATION_TYPES } from "./dom_observer_plugin";
import { weakMemoize } from "@html_editor/utils/functions";

const IS_MARKER = Symbol("isMarker");
/** @typedef {Text & { isMarker: true }} MarkerNode */
/**
 * Create, position and return an empty text node before which to insert. It
 * will be moved into the document so we can always insert before it. It is
 * flagged as a marker so its mutations can be ignored.
 *
 * @see insertNodes
 * @param {Object} selection
 * @param {Node} selection.focusNode
 * @param {number} selection.focusOffset
 * @returns {MarkerNode}
 */
const createMarkerNode = ({ focusNode: node, focusOffset: offset }) => {
    const marker = /** @type {MarkerNode} */ (node.ownerDocument.createTextNode(""));
    marker[IS_MARKER] = true;
    if (isTextNode(node)) {
        if (offset === 0) {
            node.before(marker);
        } else if (offset === node.length) {
            node.after(marker);
        } else {
            node.splitText(offset).before(marker);
        }
    } else if (isSelfClosingElement(node)) {
        node.before(marker);
    } else {
        node.insertBefore(marker, node.childNodes[offset] || null);
    }
    return marker;
};
/**
 * Return true if the given native mutation is one that deals exclusively with
 * adding/removing insertion markers.
 *
 * @see createMarkerNode
 * @param {import("./dom_observer_plugin").NativeMutation} mutation
 * @returns {boolean}
 */
const isMarkerMutation = (mutation) =>
    mutation.type === NATIVE_MUTATION_TYPES.CHILD_LIST &&
    [...mutation.addedNodes, ...mutation.removedNodes].every((node) => node[IS_MARKER]);
const isFragment = (node) => node && node.nodeType === Node.DOCUMENT_FRAGMENT_NODE;

/**
 * @typedef {(() => void)[]} on_will_insert_handlers
 * @typedef {((insertedNodes: Node[]) => void)[]} on_content_inserted_handlers
 * @typedef {((el: HTMLElement) => void)[]} on_will_set_tag_handlers
 * @typedef {((root: HTMLElement) => void)[]} on_will_normalize_handlers
 * @typedef {((root: HTMLElement) => void)[]} on_normalized_handlers
 *
 * @typedef {((root: EditorContext["editable"] | HTMLElement) => EditorContext["editable"] | HTMLElement)[]} normalize_processors
 * @typedef {((fragment: DocumentFragment) => DocumentFragment)[]} fragment_to_insert_processors
 *
 * @typedef {((parent: HTMLElement, block: HTMLElement) => boolean | void)[]} can_insert_block_in_parent_predicates
 *
 * @typedef {string[]} system_attributes
 * @typedef {string[]} system_classes
 * @typedef {string[]} system_style_properties
 */

export class DomPlugin extends Plugin {
    static id = "dom";
    static dependencies = [
        "baseContainer",
        "selection",
        "history",
        "split",
        "delete",
        "lineBreak",
        "properties",
    ];
    static shared = shared([
        "normalize",
        "insert",
        "copyAttributes",
        "canSetBlock",
        "setBlock",
        "setTagName",
        "supportsHtmlContent",
        "removeSystemProperties",
        "wrapInlinesInBlocks",
    ]);
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "setTag",
                run: this.setBlock.bind(this),
                isAvailable: this.supportsHtmlContent.bind(this),
            },
        ],
        /** Handlers */
        on_editor_started_handlers: withSequence(0, this.normalize.bind(this)),
        /** Processors */
        on_content_inserted_handlers: (insertedContent) => {
            // Remove trailing line breaks.
            getConnectedParents(insertedContent).forEach((node) => cleanTrailingBR(node));
            insertedContent = insertedContent.filter((node) => node.isConnected);
            // Empty blocks at the inserted edges must contain a BR so the browser
            // can place the cursor inside them after insertion.
            const shouldFillEmpty = (node) =>
                isBlock(node) && this.dependencies.selection.isNodeEditable(node);
            [firstLeaf(insertedContent[0]), lastLeaf(insertedContent.at(-1))]
                .filter(shouldFillEmpty)
                .forEach(fillEmpty);
            return insertedContent;
        },
        clean_for_save_processors: (root) => {
            this.removeEmptyClassAndStyleAttributes(root);
            return root;
        },
        clipboard_content_processors: this.removeEmptyClassAndStyleAttributes.bind(this),
        properties: [
            {
                predicate: (node) => isSelfClosingElement(node) || isEditorTab(node),
                functionalEmpty: true,
            },
            { predicate: (node) => node[IS_MARKER], removable: false },
        ],
        /** Predicates */
        is_mutation_savable_predicates: (mutation) => {
            if (isMarkerMutation(mutation)) {
                return false;
            }
        },
        can_insert_block_in_parent_predicates: (parent) => {
            if (isBlock(parent) && !isParagraphRelatedElement(parent)) {
                return true;
            }
        },
    };

    setup() {
        this.systemClasses = this.getResource("system_classes");
        this.systemAttributes = this.getResource("system_attributes");
        this.systemStyleProperties = this.getResource("system_style_properties");
        this.systemPropertiesSelector = [
            ...this.systemClasses.map((className) => `.${className}`),
            ...this.systemAttributes.map((attr) => `[${attr}]`),
            ...this.systemStyleProperties.map((prop) => `[style*="${prop}"]`),
        ].join(",");
        this.isUnsplittable = this.dependencies.split.isUnsplittable.bind(this);
        this.createBaseContainer = this.dependencies.baseContainer.createBaseContainer.bind(this);
        const systemNodeSelector = this.getResource("system_node_selectors").join(",");
        this.isSystemNode = (node) => systemNodeSelector && node.matches?.(systemNodeSelector);
        this.supportsHtmlContentMemoized = weakMemoize(
            // The only valid value for `plaintext` is `true` (or undefined)
            (selection) => !this.dependencies.properties.get(selection.startContainer, "plaintext")
        );
    }

    // Shared

    /**
     * Normalize the contents of the given root element (or the editable if none
     * was given).
     *
     * @param {HTMLElement} [root = this.editable]
     */
    normalize(root = this.editable) {
        this.trigger("on_will_normalize_handlers", root);
        this.processThrough("normalize_processors", root);
        this.trigger("on_normalized_handlers", root);
    }

    /**
     * Wrap inline children nodes in blocks, optionally updating cursors for
     * later selection restore. A paragraph is used for phrasing node, and a div
     * is used otherwise.
     *
     * @param {HTMLElement} element - block element
     * @param {Cursors} [cursors]
     */
    wrapInlinesInBlocks(
        element,
        { baseContainerNodeName = "P", cursors = { update: () => {} } } = {}
    ) {
        // Helpers to manipulate preserving selection.
        const wrapInBlock = (node, cursors) => {
            const nextSibling = node.nextSibling;
            const parent = node.parentElement;
            let block;
            if (isPhrasingContent(node)) {
                block = createBaseContainer(baseContainerNodeName, node.ownerDocument, [node]);
            } else {
                block = node.ownerDocument.createElement("DIV");
                node.remove();
                block.append(node);
            }
            cursors.update(callbacksForCursorUpdate.append(block, node));
            cursors.update(callbacksForCursorUpdate.before(node, block));
            nextSibling ? nextSibling.before(block) : parent.append(block);
            return block;
        };
        const appendToCurrentBlock = (currentBlock, node, cursors) => {
            if (currentBlock.matches(baseContainerGlobalSelector) && !isPhrasingContent(node)) {
                const block = currentBlock.ownerDocument.createElement("DIV");
                cursors.update(callbacksForCursorUpdate.before(currentBlock, block));
                currentBlock.before(block);
                for (const child of childNodes(currentBlock)) {
                    cursors.update(callbacksForCursorUpdate.append(block, child));
                    block.append(child);
                }
                cursors.update(callbacksForCursorUpdate.remove(currentBlock));
                currentBlock.remove();
                currentBlock = block;
            }
            cursors.update(callbacksForCursorUpdate.append(currentBlock, node));
            currentBlock.append(node);
            return currentBlock;
        };
        const removeNode = (node, cursors) => {
            cursors.update(callbacksForCursorUpdate.remove(node));
            node.remove();
        };

        const children = childNodes(element);
        const visibleNodes = new Set(children.filter(isVisible));

        let currentBlock;
        let shouldBreakLine = true;
        for (let i = 0; i < children.length; i++) {
            const node = children[i];
            if (isBlock(node)) {
                shouldBreakLine = true;
            } else if (!visibleNodes.has(node) && !this.dependencies.delete.isUnremovable(node)) {
                // Unremovable descendants take the place of the removed node.
                const unremovableDescendants = [];
                for (const descendant of descendants(node)) {
                    if (
                        !unremovableDescendants.at(-1)?.contains(descendant) &&
                        this.dependencies.delete.isUnremovable(descendant, { cascade: true })
                    ) {
                        cursors.update(callbacksForCursorUpdate.before(node, descendant));
                        node.before(descendant);
                        unremovableDescendants.push(descendant);
                    }
                }
                removeNode(node, cursors);
                // Handle them next, like any other child.
                children.splice(i + 1, 0, ...unremovableDescendants);
            } else if (node.nodeName === "BR") {
                if (shouldBreakLine) {
                    wrapInBlock(node, cursors);
                } else {
                    // BR preceded by inline content: discard it and make sure
                    // next inline goes in a new Block
                    removeNode(node, cursors);
                    shouldBreakLine = true;
                }
            } else if (shouldBreakLine) {
                currentBlock = wrapInBlock(node, cursors);
                shouldBreakLine = false;
            } else {
                currentBlock = appendToCurrentBlock(currentBlock, node, cursors);
            }
        }
    }

    /**
     * @param {string | DocumentFragment | Element | null} content
     * @returns { Node[] }
     */
    insert(content) {
        // Pre-process
        const fragment = this.processThrough(
            "fragment_to_insert_processors",
            this.makeFragment(content)
        );
        this.dependencies.delete.deleteSelection();
        const nodes = this.processFragmentToInsert(fragment);
        if (!nodes.length) {
            return [];
        }

        // Insert
        this.trigger("on_will_insert_handlers");
        const marker = createMarkerNode(this.dependencies.selection.getEditableSelection());
        const observer = new MutationObserver(() => {});
        observer.observe(this.editable, { childList: true, subtree: true });
        this.insertNodesAt(nodes, marker);
        marker.remove();
        const insertedNodes = this.onContentInserted(observer);
        observer.disconnect();

<<<<<<< 5edfcde6225b26bdd330a15b7d01d9fa84307085
        // Move selection
        this.moveSelectionAfterInsertion(insertedNodes);
        return insertedNodes;
||||||| 36ade4b2b4e7af8d47f3a285f39943404b6a339f
        const allInsertedNodes = [];
        // In case the html inserted starts with a list and will be inserted within
        // a list, unwrap the list elements from the list.
        const hasSingleChild = nodeSize(container) === 1;
        const closestList = (node) => {
            if (isBlock(node)) {
                return node && isListItemElement(node);
            }
            return closestList(node.parentElement);
        };

        if (closestList(selection.anchorNode) && isListElement(container.firstChild)) {
            unwrapContents(container.firstChild);
        }
        // Similarly if the html inserted ends with a list.
        if (
            closestList(selection.focusNode) &&
            isListElement(container.lastChild) &&
            !hasSingleChild
        ) {
            unwrapContents(container.lastChild);
        }

        startNode = startNode || this.dependencies.selection.getEditableSelection().anchorNode;

        const shouldUnwrap = (node) =>
            (isParagraphRelatedElement(node) || isListItemElement(node)) &&
            !isEmptyBlock(block) &&
            !isEmptyBlock(node) &&
            isContentEditable(block) &&
            (isContentEditable(node) ||
                (!node.isConnected && !closestElement(node, "[contenteditable]"))) &&
            !this.dependencies.split.isUnsplittable(node) &&
            (node.nodeName === block.nodeName ||
                (this.dependencies.baseContainer.isCandidateForBaseContainer(node) &&
                    this.dependencies.baseContainer.isCandidateForBaseContainer(block)) ||
                block.nodeName === "PRE" ||
                (block.nodeName === "DIV" && this.dependencies.split.isUnsplittable(block))) &&
            // If the selection anchorNode is the editable itself, the content
            // should not be unwrapped.
            !this.isEditionBoundary(selection.anchorNode);

        // Empty block must contain a br element to allow cursor placement.
        const firstLeafNode = firstLeaf(container);
        if (
            isBlock(firstLeafNode) &&
            !(closestElement(firstLeafNode, "[contenteditable]")?.contentEditable === "false")
        ) {
            fillEmpty(firstLeafNode);
        }
        const lastLeafNode = lastLeaf(container);
        if (
            isBlock(lastLeafNode) &&
            !(closestElement(lastLeafNode, "[contenteditable]")?.contentEditable === "false")
        ) {
            fillEmpty(lastLeafNode);
        }

        // In case the html inserted is all contained in a single root <p> or <li>
        // tag, we take the all content of the <p> or <li> and avoid inserting the
        // <p> or <li>.
        if (
            container.childElementCount === 1 &&
            (this.dependencies.baseContainer.isCandidateForBaseContainer(container.firstChild) ||
                shouldUnwrap(container.firstChild))
        ) {
            const nodeToUnwrap = container.firstElementChild;
            container.replaceChildren(...childNodes(nodeToUnwrap));
        } else if (container.childElementCount > 1) {
            const isSelectionAtStart =
                firstLeaf(block) === firstLeaf(selection.anchorNode) &&
                selection.anchorOffset === 0;
            const isSelectionAtEnd =
                lastLeaf(block) === selection.focusNode &&
                selection.focusOffset === nodeSize(selection.focusNode);
            // Grab the content of the first child block and isolate it.
            if (shouldUnwrap(container.firstChild) && !isSelectionAtStart) {
                // Unwrap the deepest nested first <li> element in the
                // container to extract and paste the text content of the list.
                if (isListItemElement(container.firstChild)) {
                    const deepestBlock = closestBlock(firstLeaf(container.firstChild));
                    this.dependencies.split.splitAroundUntil(deepestBlock, container.firstChild);
                    container.firstElementChild.replaceChildren(...childNodes(deepestBlock));
                }
                containerFirstChild.replaceChildren(...childNodes(container.firstElementChild));
                container.firstElementChild.remove();
            }
            // Grab the content of the last child block and isolate it.
            if (shouldUnwrap(container.lastChild) && !isSelectionAtEnd) {
                // Unwrap the deepest nested last <li> element in the container
                // to extract and paste the text content of the list.
                if (isListItemElement(container.lastChild)) {
                    const deepestBlock = closestBlock(lastLeaf(container.lastChild));
                    this.dependencies.split.splitAroundUntil(deepestBlock, container.lastChild);
                    container.lastElementChild.replaceChildren(...childNodes(deepestBlock));
                }
                containerLastChild.replaceChildren(...childNodes(container.lastElementChild));
                container.lastElementChild.remove();
            }
        }

        const textNode = this.document.createTextNode("");
        if (startNode.nodeType === Node.ELEMENT_NODE) {
            if (selection.anchorOffset === 0) {
                if (isSelfClosingElement(startNode)) {
                    startNode.parentNode.insertBefore(textNode, startNode);
                } else {
                    startNode.prepend(textNode);
                }
                startNode = textNode;
                allInsertedNodes.push(textNode);
            } else {
                startNode = childNodes(startNode).at(selection.anchorOffset - 1);
            }
        }

        // If we have isolated block content, first we split the current focus
        // element if it's a block then we insert the content in the right places.
        let currentNode = startNode;
        const _insertAt = (reference, nodes, insertBefore) => {
            for (const child of insertBefore ? nodes.reverse() : nodes) {
                reference[insertBefore ? "before" : "after"](child);
                reference = child;
            }
        };
        const lastInsertedNodes = childNodes(containerLastChild);
        if (containerLastChild.hasChildNodes()) {
            const toInsert = childNodes(containerLastChild); // Prevent mutation
            _insertAt(currentNode, [...toInsert], insertBefore);
            currentNode = insertBefore ? toInsert[0] : currentNode;
            toInsert[toInsert.length - 1];
        }
        const firstInsertedNodes = childNodes(containerFirstChild);
        if (containerFirstChild.hasChildNodes()) {
            const toInsert = childNodes(containerFirstChild); // Prevent mutation
            _insertAt(currentNode, [...toInsert], insertBefore);
            currentNode = toInsert[toInsert.length - 1];
            insertBefore = false;
        }
        allInsertedNodes.push(...firstInsertedNodes);

        // If all the Html have been isolated, We force a split of the parent element
        // to have the need new line in the final result
        if (!container.hasChildNodes()) {
            if (this.dependencies.split.isUnsplittable(closestBlock(currentNode.nextSibling))) {
                this.dependencies.lineBreak.insertLineBreakNode({
                    targetNode: currentNode.nextSibling,
                    targetOffset: 0,
                });
            } else {
                // If we arrive here, the o_enter index should always be 0.
                const parent = currentNode.nextSibling.parentElement;
                const index = childNodes(parent).indexOf(currentNode.nextSibling);
                this.dependencies.split.splitBlockNode({
                    targetNode: parent,
                    targetOffset: index,
                });
            }
        }

        let nodeToInsert;
        let doesCurrentNodeAllowsP = allowsParagraphRelatedElements(currentNode);
        const candidatesForRemoval = [];
        const insertedNodes = [];
        while ((nodeToInsert = container.firstChild)) {
            if (isBlock(nodeToInsert) && !doesCurrentNodeAllowsP) {
                // Split blocks at the edges if inserting new blocks (preventing
                // <p><p>text</p></p> or <li><li>text</li></li> scenarios).
                while (
                    !this.isEditionBoundary(currentNode) &&
                    (!allowsParagraphRelatedElements(currentNode.parentElement) ||
                        (isListItemElement(currentNode.parentElement) &&
                            !this.dependencies.split.isUnsplittable(nodeToInsert)))
                ) {
                    if (this.dependencies.split.isUnsplittable(currentNode.parentElement)) {
                        // If we have to insert an unsplittable element, we cannot afford to
                        // unwrap it we need to search for a more suitable spot to put it
                        if (this.dependencies.split.isUnsplittable(nodeToInsert)) {
                            if (this.isEditionBoundary(currentNode.parentElement)) {
                                break;
                            }
                            currentNode = currentNode.parentElement;
                            doesCurrentNodeAllowsP = allowsParagraphRelatedElements(currentNode);
                            continue;
                        } else {
                            makeContentsInline(container);
                            nodeToInsert = container.firstChild;
                            break;
                        }
                    }
                    let offset = childNodeIndex(currentNode);
                    if (!insertBefore) {
                        offset += 1;
                    }
                    if (
                        (offset === 1 && !insertBefore) ||
                        (offset && isVisible(currentNode?.previousSibling))
                    ) {
                        const [left, right] = this.dependencies.split.splitElement(
                            currentNode.parentElement,
                            offset
                        );
                        currentNode = insertBefore ? right : left;
                        const otherNode = insertBefore ? left : right;
                        if (isBlock(otherNode)) {
                            fillShrunkPhrasingParent(otherNode);
                        }
                        // After the content insertion, the right-part of a
                        // split is evaluated for removal.
                        candidatesForRemoval.push(right);
                    } else {
                        if (isBlock(currentNode)) {
                            fillShrunkPhrasingParent(currentNode);
                        }
                        currentNode = currentNode.parentElement;
                    }
                    doesCurrentNodeAllowsP = allowsParagraphRelatedElements(currentNode);
                }
                if (
                    isListItemElement(currentNode.parentElement) &&
                    isBlock(nodeToInsert) &&
                    this.dependencies.split.isUnsplittable(nodeToInsert)
                ) {
                    const br = this.document.createElement("br");
                    currentNode[
                        isEmptyBlock(currentNode) || !isTangible(currentNode) ? "before" : "after"
                    ](br);
                }
            }
            // Ensure that all adjacent paragraph elements are converted to
            // <li> when inserting in a list.
            const block = closestBlock(currentNode);
            nodeToInsert = this.processThrough("node_to_insert_processors", nodeToInsert, block);
            if (insertBefore) {
                currentNode.before(nodeToInsert);
                insertBefore = false;
            } else {
                currentNode.after(nodeToInsert);
            }
            allInsertedNodes.push(nodeToInsert);
            insertedNodes.push(nodeToInsert);
            if (currentNode.tagName !== "BR" && isShrunkBlock(currentNode)) {
                currentNode.remove();
            }
            currentNode = nodeToInsert;
        }
        // Remove the empty text node created earlier
        textNode.remove();
        allInsertedNodes.push(...lastInsertedNodes);
        this.trigger("on_inserted_handlers", allInsertedNodes);
        let insertedNodesParents = getConnectedParents(allInsertedNodes);
        for (const parent of insertedNodesParents) {
            if (
                !this.areInlinesAllowedAtRoot(parent) &&
                this.isEditionBoundary(parent) &&
                allowsParagraphRelatedElements(parent) &&
                !isPhrasingContent(parent)
            ) {
                // Ensure that edition boundaries do not have inline content.
                this.wrapInlinesInBlocks(parent, {
                    baseContainerNodeName: this.dependencies.baseContainer.getDefaultNodeName(),
                });
            }
        }
        insertedNodesParents = getConnectedParents(allInsertedNodes);
        for (const parent of insertedNodesParents) {
            if (
                !isProtecting(parent) &&
                !(isProtected(parent) && !isUnprotecting(parent)) &&
                parent.isContentEditable
            ) {
                cleanTrailingBR(parent);
            }
        }
        for (const candidateForRemoval of candidatesForRemoval) {
            if (
                candidateForRemoval.isConnected &&
                (isParagraphRelatedElement(candidateForRemoval) ||
                    isListItemElement(candidateForRemoval)) &&
                candidateForRemoval.parentElement.isContentEditable &&
                isEmptyBlock(candidateForRemoval)
            ) {
                candidateForRemoval.remove();
            }
        }
        const lastInsertedNode = allInsertedNodes.findLast((node) => node.isConnected);
        if (!lastInsertedNode) {
            return;
        }
        let lastPosition =
            isParagraphRelatedElement(lastInsertedNode) ||
            isListItemElement(lastInsertedNode) ||
            isListElement(lastInsertedNode)
                ? rightPos(lastLeaf(lastInsertedNode))
                : rightPos(lastInsertedNode);
        lastPosition = normalizeCursorPosition(lastPosition[0], lastPosition[1], "right");

        if (!this.config.allowInlineAtRoot && this.isEditionBoundary(lastPosition[0])) {
            // Correct the position if it happens to be in the editable root.
            lastPosition = getDeepestEditablePosition(...lastPosition);
        }
        this.dependencies.selection.setSelection(
            { anchorNode: lastPosition[0], anchorOffset: lastPosition[1] },
            { normalize: false }
        );
        return firstInsertedNodes.concat(insertedNodes).concat(lastInsertedNodes);
=======
        const allInsertedNodes = [];
        // In case the html inserted starts with a list and will be inserted within
        // a list, unwrap the list elements from the list.
        const hasSingleChild = nodeSize(container) === 1;
        const closestList = (node) => {
            if (isBlock(node)) {
                return node && isListItemElement(node);
            }
            return closestList(node.parentElement);
        };

        if (closestList(selection.anchorNode) && isListElement(container.firstChild)) {
            unwrapContents(container.firstChild);
        }
        // Similarly if the html inserted ends with a list.
        if (
            closestList(selection.focusNode) &&
            isListElement(container.lastChild) &&
            !hasSingleChild
        ) {
            unwrapContents(container.lastChild);
        }

        startNode = startNode || this.dependencies.selection.getEditableSelection().anchorNode;

        const shouldUnwrap = (node) =>
            (isParagraphRelatedElement(node) || isListItemElement(node)) &&
            !isEmptyBlock(block) &&
            !isEmptyBlock(node) &&
            isContentEditable(block) &&
            (isContentEditable(node) ||
                (!node.isConnected && !closestElement(node, "[contenteditable]"))) &&
            !this.dependencies.split.isUnsplittable(node) &&
            (node.nodeName === block.nodeName ||
                (this.dependencies.baseContainer.isCandidateForBaseContainer(node) &&
                    this.dependencies.baseContainer.isCandidateForBaseContainer(block)) ||
                block.nodeName === "PRE" ||
                (block.nodeName === "DIV" && this.dependencies.split.isUnsplittable(block))) &&
            // If the selection anchorNode is the editable itself, the content
            // should not be unwrapped.
            !this.isEditionBoundary(selection.anchorNode);

        // Empty block must contain a br element to allow cursor placement.
        const firstLeafNode = firstLeaf(container);
        if (
            isBlock(firstLeafNode) &&
            !(closestElement(firstLeafNode, "[contenteditable]")?.contentEditable === "false")
        ) {
            fillEmpty(firstLeafNode);
        }
        const lastLeafNode = lastLeaf(container);
        if (
            isBlock(lastLeafNode) &&
            !(closestElement(lastLeafNode, "[contenteditable]")?.contentEditable === "false")
        ) {
            fillEmpty(lastLeafNode);
        }

        // In case the html inserted is all contained in a single root <p> or <li>
        // tag, we take the all content of the <p> or <li> and avoid inserting the
        // <p> or <li>.
        if (
            container.childElementCount === 1 &&
            (this.dependencies.baseContainer.isCandidateForBaseContainer(container.firstChild) ||
                shouldUnwrap(container.firstChild))
        ) {
            const nodeToUnwrap = container.firstElementChild;
            container.replaceChildren(...childNodes(nodeToUnwrap));
        } else if (container.childElementCount > 1) {
            const isSelectionAtStart =
                firstLeaf(block) === selection.anchorNode && selection.anchorOffset === 0;
            const isSelectionAtEnd =
                lastLeaf(block) === selection.focusNode &&
                selection.focusOffset === nodeSize(selection.focusNode);
            // Grab the content of the first child block and isolate it.
            if (shouldUnwrap(container.firstChild) && !isSelectionAtStart) {
                // Unwrap the deepest nested first <li> element in the
                // container to extract and paste the text content of the list.
                if (isListItemElement(container.firstChild)) {
                    const deepestBlock = closestBlock(firstLeaf(container.firstChild));
                    this.dependencies.split.splitAroundUntil(deepestBlock, container.firstChild);
                    container.firstElementChild.replaceChildren(...childNodes(deepestBlock));
                }
                containerFirstChild.replaceChildren(...childNodes(container.firstElementChild));
                container.firstElementChild.remove();
            }
            // Grab the content of the last child block and isolate it.
            if (shouldUnwrap(container.lastChild) && !isSelectionAtEnd) {
                // Unwrap the deepest nested last <li> element in the container
                // to extract and paste the text content of the list.
                if (isListItemElement(container.lastChild)) {
                    const deepestBlock = closestBlock(lastLeaf(container.lastChild));
                    this.dependencies.split.splitAroundUntil(deepestBlock, container.lastChild);
                    container.lastElementChild.replaceChildren(...childNodes(deepestBlock));
                }
                containerLastChild.replaceChildren(...childNodes(container.lastElementChild));
                container.lastElementChild.remove();
            }
        }

        const textNode = this.document.createTextNode("");
        if (startNode.nodeType === Node.ELEMENT_NODE) {
            if (selection.anchorOffset === 0) {
                if (isSelfClosingElement(startNode)) {
                    startNode.parentNode.insertBefore(textNode, startNode);
                } else {
                    startNode.prepend(textNode);
                }
                startNode = textNode;
                allInsertedNodes.push(textNode);
            } else {
                startNode = childNodes(startNode).at(selection.anchorOffset - 1);
            }
        }

        // If we have isolated block content, first we split the current focus
        // element if it's a block then we insert the content in the right places.
        let currentNode = startNode;
        const _insertAt = (reference, nodes, insertBefore) => {
            for (const child of insertBefore ? nodes.reverse() : nodes) {
                reference[insertBefore ? "before" : "after"](child);
                reference = child;
            }
        };
        const lastInsertedNodes = childNodes(containerLastChild);
        if (containerLastChild.hasChildNodes()) {
            const toInsert = childNodes(containerLastChild); // Prevent mutation
            _insertAt(currentNode, [...toInsert], insertBefore);
            currentNode = insertBefore ? toInsert[0] : currentNode;
            toInsert[toInsert.length - 1];
        }
        const firstInsertedNodes = childNodes(containerFirstChild);
        if (containerFirstChild.hasChildNodes()) {
            const toInsert = childNodes(containerFirstChild); // Prevent mutation
            _insertAt(currentNode, [...toInsert], insertBefore);
            currentNode = toInsert[toInsert.length - 1];
            insertBefore = false;
        }
        allInsertedNodes.push(...firstInsertedNodes);

        // If all the Html have been isolated, We force a split of the parent element
        // to have the need new line in the final result
        if (!container.hasChildNodes()) {
            if (this.dependencies.split.isUnsplittable(closestBlock(currentNode.nextSibling))) {
                this.dependencies.lineBreak.insertLineBreakNode({
                    targetNode: currentNode.nextSibling,
                    targetOffset: 0,
                });
            } else {
                // If we arrive here, the o_enter index should always be 0.
                const parent = currentNode.nextSibling.parentElement;
                const index = childNodes(parent).indexOf(currentNode.nextSibling);
                this.dependencies.split.splitBlockNode({
                    targetNode: parent,
                    targetOffset: index,
                });
            }
        }

        let nodeToInsert;
        let doesCurrentNodeAllowsP = allowsParagraphRelatedElements(currentNode);
        const candidatesForRemoval = [];
        const insertedNodes = [];
        while ((nodeToInsert = container.firstChild)) {
            if (isBlock(nodeToInsert) && !doesCurrentNodeAllowsP) {
                // Split blocks at the edges if inserting new blocks (preventing
                // <p><p>text</p></p> or <li><li>text</li></li> scenarios).
                while (
                    !this.isEditionBoundary(currentNode) &&
                    (!allowsParagraphRelatedElements(currentNode.parentElement) ||
                        (isListItemElement(currentNode.parentElement) &&
                            !this.dependencies.split.isUnsplittable(nodeToInsert)))
                ) {
                    if (this.dependencies.split.isUnsplittable(currentNode.parentElement)) {
                        // If we have to insert an unsplittable element, we cannot afford to
                        // unwrap it we need to search for a more suitable spot to put it
                        if (this.dependencies.split.isUnsplittable(nodeToInsert)) {
                            if (this.isEditionBoundary(currentNode.parentElement)) {
                                break;
                            }
                            currentNode = currentNode.parentElement;
                            doesCurrentNodeAllowsP = allowsParagraphRelatedElements(currentNode);
                            continue;
                        } else {
                            makeContentsInline(container);
                            nodeToInsert = container.firstChild;
                            break;
                        }
                    }
                    let offset = childNodeIndex(currentNode);
                    if (!insertBefore) {
                        offset += 1;
                    }
                    if (
                        (offset === 1 && !insertBefore) ||
                        (offset && isVisible(currentNode?.previousSibling))
                    ) {
                        const [left, right] = this.dependencies.split.splitElement(
                            currentNode.parentElement,
                            offset
                        );
                        currentNode = insertBefore ? right : left;
                        const otherNode = insertBefore ? left : right;
                        if (isBlock(otherNode)) {
                            fillShrunkPhrasingParent(otherNode);
                        }
                        // After the content insertion, the right-part of a
                        // split is evaluated for removal.
                        candidatesForRemoval.push(right);
                    } else {
                        if (isBlock(currentNode)) {
                            fillShrunkPhrasingParent(currentNode);
                        }
                        currentNode = currentNode.parentElement;
                    }
                    doesCurrentNodeAllowsP = allowsParagraphRelatedElements(currentNode);
                }
                if (
                    isListItemElement(currentNode.parentElement) &&
                    isBlock(nodeToInsert) &&
                    this.dependencies.split.isUnsplittable(nodeToInsert)
                ) {
                    const br = this.document.createElement("br");
                    currentNode[
                        isEmptyBlock(currentNode) || !isTangible(currentNode) ? "before" : "after"
                    ](br);
                }
            }
            // Ensure that all adjacent paragraph elements are converted to
            // <li> when inserting in a list.
            const block = closestBlock(currentNode);
            nodeToInsert = this.processThrough("node_to_insert_processors", nodeToInsert, block);
            if (insertBefore) {
                currentNode.before(nodeToInsert);
                insertBefore = false;
            } else {
                currentNode.after(nodeToInsert);
            }
            allInsertedNodes.push(nodeToInsert);
            insertedNodes.push(nodeToInsert);
            if (currentNode.tagName !== "BR" && isShrunkBlock(currentNode)) {
                currentNode.remove();
            }
            currentNode = nodeToInsert;
        }
        // Remove the empty text node created earlier
        textNode.remove();
        allInsertedNodes.push(...lastInsertedNodes);
        this.trigger("on_inserted_handlers", allInsertedNodes);
        let insertedNodesParents = getConnectedParents(allInsertedNodes);
        for (const parent of insertedNodesParents) {
            if (
                !this.areInlinesAllowedAtRoot(parent) &&
                this.isEditionBoundary(parent) &&
                allowsParagraphRelatedElements(parent) &&
                !isPhrasingContent(parent)
            ) {
                // Ensure that edition boundaries do not have inline content.
                this.wrapInlinesInBlocks(parent, {
                    baseContainerNodeName: this.dependencies.baseContainer.getDefaultNodeName(),
                });
            }
        }
        insertedNodesParents = getConnectedParents(allInsertedNodes);
        for (const parent of insertedNodesParents) {
            if (
                !isProtecting(parent) &&
                !(isProtected(parent) && !isUnprotecting(parent)) &&
                parent.isContentEditable
            ) {
                cleanTrailingBR(parent);
            }
        }
        for (const candidateForRemoval of candidatesForRemoval) {
            if (
                candidateForRemoval.isConnected &&
                (isParagraphRelatedElement(candidateForRemoval) ||
                    isListItemElement(candidateForRemoval)) &&
                candidateForRemoval.parentElement.isContentEditable &&
                isEmptyBlock(candidateForRemoval)
            ) {
                candidateForRemoval.remove();
            }
        }
        const lastInsertedNode = allInsertedNodes.findLast((node) => node.isConnected);
        if (!lastInsertedNode) {
            return;
        }
        let lastPosition =
            isParagraphRelatedElement(lastInsertedNode) ||
            isListItemElement(lastInsertedNode) ||
            isListElement(lastInsertedNode)
                ? rightPos(lastLeaf(lastInsertedNode))
                : rightPos(lastInsertedNode);
        lastPosition = normalizeCursorPosition(lastPosition[0], lastPosition[1], "right");

        if (!this.config.allowInlineAtRoot && this.isEditionBoundary(lastPosition[0])) {
            // Correct the position if it happens to be in the editable root.
            lastPosition = getDeepestEditablePosition(...lastPosition);
        }
        this.dependencies.selection.setSelection(
            { anchorNode: lastPosition[0], anchorOffset: lastPosition[1] },
            { normalize: false }
        );
        return firstInsertedNodes.concat(insertedNodes).concat(lastInsertedNodes);
>>>>>>> 582a6438f4c323b9e2f1539b1084db11dd56ebbb
    }

    /**
     * Process a fragment before insertion, unwrapping what needs unwrapping,
     * then return a list of nodes to insert (fragments in the case of unwrapped
     * nodes).
     *
     * @see insert
     * @param {DocumentFragment} fragment
     * @returns {(Text|Element|DocumentFragment)[]}
     */
    processFragmentToInsert(fragment) {
        const sel = this.dependencies.selection.getEditableSelection();
        const targetBlock = closestBlock(sel.anchorNode);
        const editableContext = closestElement(sel.focusNode, "[contenteditable=true]");
        const isEditableBlock = isBlock(editableContext);
        const isInEmpty = !isTextNode(sel.focusNode) && isEmpty(sel.focusNode);
        const isSelectionAtStart =
            isInEmpty || (firstLeaf(targetBlock) === sel.anchorNode && sel.anchorOffset === 0);
        const isSelectionAtEnd =
            isInEmpty ||
            (lastLeaf(targetBlock) === sel.focusNode &&
                sel.focusOffset === nodeSize(sel.focusNode));

        const nodes = [];
        const numberOfNodes = fragment.childNodes.length;
        for (const [index, node] of childNodes(fragment).entries()) {
            const wasBlock = isBlock(node);

            // 1. Unwrap the first and last blocks if needed.
            const isFirstOrLastBlock = wasBlock && (index === 0 || index === numberOfNodes - 1);
            let shouldUnwrap = false;
            // Empty blocks would disappear if unwrapped.
            if (isFirstOrLastBlock && !isEmptyBlock(node)) {
                const isSelectionAtEdge = index === 0 ? isSelectionAtStart : isSelectionAtEnd;
                shouldUnwrap = this.shouldUnwrapBlockBeforeInsertion(
                    node,
                    targetBlock,
                    numberOfNodes,
                    isSelectionAtEdge
                );
            }
            // 2. Unwrap blocks if we're trying to insert in a context that
            //    doesn't allow them.
            const shouldInline = isBlock(node) && !isEditableBlock;
            if (shouldUnwrap || shouldInline) {
                if (this.isUnsplittable(node)) {
                    // Skip nodes that cannot be inserted here.
                    continue;
                }
                if (shouldInline) {
                    makeContentsInline(node);
                }
                // Unwrap by replacing the node with a fragment containing its
                // children.
                if (node.childNodes.length) {
                    const fragment = new DocumentFragment();
                    fragment.append(...node.childNodes);
                    nodes.push(fragment);
                }
            } else {
                nodes.push(node);
            }
        }
        return nodes;
    }

    /**
     * Return true if the given node should be unwrapped before insertion at the
     * given target block, false otherwise.
     *
     * @param {Node} node
     * @param {HTMLElement} targetBlock
     * @param {number} numberOfNodes
     * @param {boolean} isSelectionAtEdge
     * @returns {boolean}
     */
    shouldUnwrapBlockBeforeInsertion(node, targetBlock, numberOfNodes, isSelectionAtEdge) {
        if (
            numberOfNodes === 1 &&
            this.dependencies.baseContainer.isCandidateForBaseContainer(node)
        ) {
            // Inline content may arrive wrapped in a single base container (see
            // `wrapInlinesInBlocks` call in `prepareClipboardData`). In that
            // case the wrapper is not meaningful structure.
            // eg, `p(a[]c) + p(b) = p(ab[]c) ≠ p(a)p(b)p(c)`
            return true;
        }
        if (numberOfNodes > 1 && isSelectionAtEdge) {
            // At the edge of a block, the first inserted block has no left-side
            // content to merge with.
            // eg, `h1([]c) + p(a)p(b) = p(a)h1(bc) ≠ h1(abc)`
            // eg, `h1(a[]) + p(b)p(c) = h1(ab)p(c) ≠ h1(abc)`
            // Both these cases would end up as `h1(a)h1(b)h1(c)` after line
            // break restoration.
            return false;
        }
        if (isEditionBoundary(targetBlock, this.editable)) {
            // A root-anchored selection expresses insertion between top-level
            // children. Using its normalized deep position would invent a
            // reference block and incorrectly merge into that child.
            // eg, `p(a)[] + p(b) = p(a)p(b) ≠ p(ab)`
            return false;
        }
        if (this.isUnsplittable(node)) {
            // Don't unwrap an unsplittable block.
            return false;
        }
        if (isEmptyBlock(targetBlock)) {
            // There is no surrounding content to absorb the edge block in an
            // empty reference block, so unwrapping would only erase the pasted
            // block boundary.
            return false;
        }
        if (node.nodeName === targetBlock.nodeName) {
            // Same-tag blocks can merge at the cursor.
            // eg, `p(a[]d) + p(b)div(c) = p(ab)div(c)p(d) ≠ p(a)p(b)div(c)p(d)`
            return true;
        }
        if (targetBlock.nodeName === "DIV" && this.isUnsplittable(targetBlock)) {
            // An unsplittable DIV cannot be split around the inserted block.
            // Unwrapping inserts the edge contents without creating a nested
            // block boundary inside the atomic container.
            return true;
        }
        if (
            this.dependencies.baseContainer.isCandidateForBaseContainer(node) &&
            this.dependencies.baseContainer.isCandidateForBaseContainer(targetBlock)
        ) {
            return true;
        }
        return false;
    }

    /**
     * Insert a list of nodes before the given marker node
     * ( @see createMarkerNode ). Some of the nodes can be document fragments
     * ( @see processFragmentToInsert ), to signal that they were previously
     * unwrapped.
     *
     * @see insert
     * @param {(Node | DocumentFragment)[]} nodes
     * @param {MarkerNode} marker
     */
    insertNodesAt(nodes, marker) {
        for (const [index, item] of nodes.entries()) {
            const previousItem = index > 0 && nodes[index - 1];
            const itemNodes = isFragment(item) ? childNodes(item) : [item];
            for (const [nodeIndex, node] of itemNodes.entries()) {
                if (
                    !nodeIndex &&
                    previousItem &&
                    ((isFragment(previousItem) && !isBlock(item)) ||
                        (isFragment(item) && !isBlock(previousItem))) &&
                    isVisible(item)
                ) {
                    // Restore a lost split before an item that was unwrapped.
                    const position = leftPos(marker);
                    const { lineBreaks } = this.dependencies.split.splitBlockNode(...position);
                    if (lineBreaks?.length > 1 && isFakeLineBreak(lineBreaks.at(-1))) {
                        // The added fake line break will be made unnecessary by the insertion.
                        lineBreaks.pop().remove();
                    }
                }
                if (marker.isConnected) {
                    const next = marker.nextSibling;
                    const wasBeforeFakeLineBreak = next?.nodeName === "BR" && isFakeLineBreak(next);
                    const isNodeBlock = isBlock(node);
                    const target = isNodeBlock ? this.getBlockInsertTarget(node, marker) : marker;
                    if (target) {
                        target.before(node);
                        if (isBlock(target) && isEmptyBlock(target)) {
                            target.before(marker);
                            target.remove();
                        }
                        if (wasBeforeFakeLineBreak && !isNodeBlock) {
                            // Inserting inline content before a fake line break
                            // will make it real. Remove it.
                            next.remove();
                        }
                    }
                }
            }
        }
    }

    /**
     * Return the node before which the given block can be inserted, based on
     * the given marker of insertion. In the process, move the the marker or
     * split elements if needed. If we have no way of reaching an acceptable
     * position, return `undefined`.
     *
     * @see insertNodes
     * @param {HTMLElement} block
     * @param {MarkerNode} marker
     * @returns {Node | undefined} the node before which to insert, if any.
     */
    getBlockInsertTarget(block, marker) {
        // Find the closest ancestor before which it would be possible to insert.
        const canInsert = (parent) =>
            this.checkPredicates("can_insert_block_in_parent_predicates", parent, block) ?? false;
        const possibleTarget = findUpTo(marker, this.editable, (el) => canInsert(el.parentElement));
        if (possibleTarget === marker) {
            return marker;
        }
        // The marker is at the start of the target -> insert before it.
        if (this.isAtAncestorEdge(marker, possibleTarget, "start")) {
            if (isBlock(possibleTarget)) {
                // We don't move the marker so as not to lose the inline context.
                // eg, `p(i([]d))` + `div(a) p(b) p(c)` = `div(a) p(b) p(i(cd))`
                //                                      ≠ `div(a) p(b) p(ci(d))`
                return possibleTarget;
            }
            // This is a special case where we're inserting a block next to an
            // inline node. Inserting the block means we've left the inline
            // context so we should not continue inserting in that context.
            // eg, `p(a) i([]e)` + `div(b) c div(d)` = `p(a) div(b) c    div(d) i(e)`
            //                                       ≠ `p(a) div(b) i(c) div(d) i(e)`
            possibleTarget.before(marker);
            return marker;
        }
        // The marker is at the end of the target -> insert after it.
        if (this.isAtAncestorEdge(marker, possibleTarget, "end")) {
            // We move the marker because we don't want to keep the inline context.
            possibleTarget.after(marker);
            return marker;
        }
        // Split at the left of the marker up until the target if we can, to
        // insert between the two sides of the split target.
        const parent = possibleTarget.parentElement;
        if (!findUpTo(marker, parent, (el) => isElement(el) && this.isUnsplittable(el))) {
            return this.dependencies.split.splitElementUntil(...leftPos(marker), parent)[1];
        }
    }

    /**
     * React to the nodes added during the @see {insert} process and return the
     * (fully) inserted nodes in DOM traversal order.
     *
     * @param {MutationObserver} observer
     * @returns {Node[]}
     */
    onContentInserted(observer) {
        let addedNodes = /** @type {Node[]} */ ([]);
        let removed = /** @type {Set<Node>} */ (new Set());
        const shouldKeepNode = (node) => node.isConnected && !this.isSystemNode(node);
        const handlers = this.getResource("on_content_inserted_handlers");
        for (let index = 0; index <= handlers.length; index += 1) {
            // Include the latest filtered added/removed nodes before calling
            // each handler (and one more time afterwards).
            for (const mutation of observer.takeRecords()) {
                if (!isMarkerMutation(mutation)) {
                    mutation.removedNodes.forEach((node) => removed.add(node));
                    addedNodes.push(...mutation.addedNodes);
                }
            }
            removed = new Set([...removed].filter(shouldKeepNode));
            addedNodes = addedNodes.filter(shouldKeepNode);
            addedNodes.sort((a, b) =>
                a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1
            );
            // Now call the handler.
            handlers[index]?.(addedNodes);
        }
        const added = new Set(addedNodes);
        const mutated = /** @type {Set<Node>} */ (added.union(removed));
        const onlyAdded = /** @type {Set<Node>} */ (added.difference(removed));
        return (
            addedNodes
                .filter((node) => {
                    const children = childNodes(node);
                    return (
                        // Remove nodes that were simply moved.
                        !children.some((child) => mutated.has(child)) ||
                        children.every((child) => onlyAdded.has(child))
                    );
                })
                // Only include highest-level nodes.
                .filter((node, _, nodes) => !nodes.some((n) => n !== node && n.contains(node)))
        );
    }

    /**
     * Move the selection after insertion.
     *
     * @see insert
     * @param {Node[]} insertedNodes
     */
    moveSelectionAfterInsertion(insertedNodes) {
        if (!insertedNodes.length) {
            return;
        }
        let target = insertedNodes.at(-1);
        const mayEnterNode = (node) => isContentEditable(node) && !this.isUnsplittable(node);
        if (mayEnterNode(target)) {
            target = lastLeaf(target, {
                predicate: (child) => isVisible(child) && !this.isSystemNode(child),
            });
            while (target !== insertedNodes.at(-1) && !mayEnterNode(target.parentElement)) {
                target = target.parentElement;
            }
        }
        // Set the selection after or at the end of the last inserted node.
        let position = normalizeCursorPosition(...rightPos(target), "right");
        const deepestPosition = getDeepestEditablePosition(...position);
        if (
            // eg, `p(a[]c)` + `div(b)` = `p(a)div(b)p([]c)`
            //                          ≠ `p(a)div(b)[]p(c)`
            closestBlock(position[0]) !== closestBlock(deepestPosition[0]) ||
            // eg, `div(p(a)[]span(c))` + `p(b)` = `div(p(a)p(b)span([]c))
            //                                   ≠ `div(p(a)p(b)[]span(c))
            (target.nextSibling && isBlock(target) && !isBlock(target.nextSibling))
        ) {
            position = deepestPosition;
        }
        this.dependencies.selection.setSelection(
            { anchorNode: position[0], anchorOffset: position[1] },
            { normalize: false }
        );
    }

    /**
     * Return true if the given node is at the given edge of its parent, false
     * otherwise.
     *
     * @param {Node} node
     * @param {HTMLElement} ancestor
     * @param {"start"|"end"} edge
     * @returns {boolean}
     */
    isAtAncestorEdge(node, ancestor, edge) {
        const isStart = edge === "start";
        while (node !== ancestor) {
            const index = childNodeIndex(node);
            const parent = node.parentElement;
            // Search for the first/last visible child.
            let visibleChild = isStart ? parent.firstChild : parent.lastChild;
            while (visibleChild && !isVisible(visibleChild)) {
                visibleChild = isStart ? visibleChild.nextSibling : visibleChild.previousSibling;
            }
            if (visibleChild) {
                const visibleIndex = childNodeIndex(visibleChild);
                if ((isStart && index > visibleIndex) || (!isStart && index < visibleIndex)) {
                    return false;
                }
            }
            node = parent;
        }
        return true;
    }

    /**
     * @param {string | DocumentFragment | Element | null} content
     * @returns {DocumentFragment}
     */
    makeFragment(content) {
        const fragment = this.document.createDocumentFragment();
        if (typeof content === "string") {
            fragment.textContent = content;
        } else if (content) {
            for (const child of isElement(content) ? [content] : children(content)) {
                this.processThrough("html_compatibility_processors", child);
                this.normalize(child);
            }
            fragment.replaceChildren(content);
        }
        return fragment;
    }

    /**
     * @param {HTMLElement} source
     * @param {HTMLElement} target
     */
    copyAttributes(source, target) {
        if (source?.nodeType !== Node.ELEMENT_NODE || target?.nodeType !== Node.ELEMENT_NODE) {
            return;
        }
        const ignoredAttrs = new Set(this.getResource("system_attributes"));
        const ignoredClasses = new Set(this.getResource("system_classes"));
        for (const attr of source.attributes) {
            if (ignoredAttrs.has(attr.name)) {
                continue;
            }
            if (attr.name !== "class" || ignoredClasses.size === 0) {
                target.setAttribute(attr.name, attr.value);
            } else {
                const classes = [...source.classList];
                for (const className of classes) {
                    if (!ignoredClasses.has(className)) {
                        target.classList.add(className);
                    }
                }
            }
        }
    }

    /**
     * Basic method to change an element tagName.
     * It is a technical function which only modifies a tag and its attributes.
     * It does not modify descendants nor handle the cursor.
     * @see setBlock for the more thorough command.
     *
     * @param {HTMLElement} el
     * @param {string} newTagName
     */
    setTagName(el, newTagName) {
        const document = el.ownerDocument;
        if (el.tagName === newTagName) {
            return el;
        }
        const newEl = document.createElement(newTagName);
        const content = childNodes(el);
        if (isListItemElement(el)) {
            el.append(newEl);
            newEl.replaceChildren(...content);
        } else {
            this.copyAttributes(el, newEl);
            newEl.replaceChildren(...content);
            el.replaceWith(newEl);
        }
        return newEl;
    }

    /**
     *
     * @param {import("@html_editor/core/selection_plugin").EditorSelection} selection
     * @returns {boolean} whether html content can be inserted at the selection
     */
    supportsHtmlContent(selection) {
        return this.supportsHtmlContentMemoized(selection);
    }

    /**
     * Remove system-specific classes, attributes, and style properties from a
     * fragment or an element.
     *
     * @param {DocumentFragment|HTMLElement} root
     */
    removeSystemProperties(root) {
        const clean = (element) => {
            removeClass(element, ...this.systemClasses);
            this.systemAttributes.forEach((attr) => element.removeAttribute(attr));
            removeStyle(element, ...this.systemStyleProperties);
        };
        if (root.matches?.(this.systemPropertiesSelector)) {
            clean(root);
        }
        for (const element of root.querySelectorAll(this.systemPropertiesSelector)) {
            clean(element);
        }
    }

    /**
     * Determines if a block element can be safely retagged.
     *
     * Certain blocks (like 'o_savable') should not be retagged because doing so
     * will recreate the block, potentially causing issues. This function checks
     * if retagging a block is safe.
     *
     * @param {HTMLElement} block
     * @returns {boolean}
     */
    isRetaggingSafe(block) {
        return (
            this.dependencies.properties.get(block, "retaggable") ??
            (block.isContentEditable &&
                !(
                    (isParagraphRelatedElement(block) ||
                        isListItemElement(block) ||
                        isPhrasingContent(block)) &&
                    (this.dependencies.delete.isUnremovable(block) ||
                        !block.parentElement.isContentEditable)
                ))
        );
    }

    /**
     * Gets the list of blocks that will be affected by `setBlock`
     *
     * @returns {[HTMLElement]}
     */
    getBlocksToSet() {
        const isCollapsed = this.dependencies.selection.getEditableSelection().isCollapsed;
        const targetedNodes = this.dependencies.selection.getTargetedNodes();
        const lastTargetedNode = targetedNodes.slice(-1)[0];
        const targetedBlocks = [...new Set(targetedNodes.map(closestBlock).filter(Boolean))];
        return targetedBlocks.filter(
            (block) =>
                // If the selection ends in a block, the block is not visibly
                // selected so exclude it.
                (isCollapsed || block !== lastTargetedNode) &&
                this.isRetaggingSafe(block) &&
                !descendants(block).some((descendant) => targetedBlocks.includes(descendant))
        );
    }

    canSetBlock() {
        return this.getBlocksToSet().length > 0;
    }

    /**
     * @param {Object} param0
     * @param {string} param0.tagName
     * @param {string} [param0.extraClass]
     */
    setBlock({ tagName, extraClass = "" }) {
        const createNewCandidate = () => {
            let newCandidate = this.document.createElement(tagName.toUpperCase());
            if (extraClass) {
                newCandidate.classList.add(extraClass);
            }
            if (this.dependencies.baseContainer.isCandidateForBaseContainer(newCandidate)) {
                const baseContainer = this.createBaseContainer({ nodeName: newCandidate.nodeName });
                this.copyAttributes(newCandidate, baseContainer);
                newCandidate = baseContainer;
            }
            return newCandidate;
        };
        let newCandidate = createNewCandidate();
        this.dependencies.split.splitBlockSegments();
        const cursors = this.dependencies.selection.preserveSelection();
        let newEl;
        for (const block of this.getBlocksToSet()) {
            if (
                this.dependencies.properties.get(block, "retaggable") ??
                (isParagraphRelatedElement(block) ||
                    isListItemElement(block) ||
                    isPhrasingContent(block) ||
                    block.nodeName === "BLOCKQUOTE")
            ) {
                if (newCandidate.matches(baseContainerGlobalSelector) && isListItemElement(block)) {
                    continue;
                }
                const params = { block, newEl, tagName, cursors };
                this.trigger("on_will_set_tag_handlers", params);
                if (this.delegateTo("set_block_overrides", params)) {
                    continue;
                }
                newEl = this.setTagName(params.block, tagName);
                cursors.remapNode(params.block, newEl);
                // We want to be able to edit the case `<h2 class="h3">`
                // but in that case, we want to display "Header 2" and
                // not "Header 3" as it is more important to display
                // the semantic tag being used (especially for h1 ones).
                // This is why those are not in `TEXT_STYLE_CLASSES`.
                const headingClasses = ["h1", "h2", "h3", "h4", "h5", "h6"];
                removeClass(newEl, ...FONT_SIZE_CLASSES, ...TEXT_STYLE_CLASSES, ...headingClasses);
                delete newEl.style.fontSize;
                if (extraClass) {
                    newEl.classList.add(extraClass);
                }
            } else {
                // eg do not change a <div> into a h1: insert the h1
                // into it instead.
                newCandidate.replaceChildren(...childNodes(block));
                block.append(newCandidate);
                cursors.remapNode(block, newCandidate);
                newCandidate = createNewCandidate();
            }
        }
        cursors.restore();
        this.dependencies.history.commit();
    }

    removeEmptyClassAndStyleAttributes(root) {
        for (const node of [root, ...descendants(root)]) {
            if (node.classList && !node.classList.length) {
                node.removeAttribute("class");
            }
            if (node.style && !node.style.length) {
                node.removeAttribute("style");
            }
        }
        return root;
    }
}
