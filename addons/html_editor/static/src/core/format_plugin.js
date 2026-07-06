import { prepareUpdate } from "@html_editor/utils/dom_state";
import { withSequence } from "@html_editor/utils/resource";
import { callbacksForCursorUpdate } from "@html_editor/utils/selection";
import { isMacOS } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { Plugin, shared } from "../plugin";
import { closestBlock, isBlock } from "../utils/blocks";
import {
    BG_CLASSES_REGEX,
    COLOR_COMBINATION_CLASSES_REGEX,
    TEXT_CLASSES_REGEX,
} from "../utils/color";
import { cleanTextNode, fillEmpty, splitTextNode, unwrapContents } from "../utils/dom";
import {
    hasClassesSubset,
    hasPseudoElementContent,
    hasSameClasses,
    hasSameStyleAttributes,
    isBold,
    isContentEditable,
    isElement,
    isEmpty,
    isEmptyBlock,
    isEmptyTextNode,
    isItalic,
    isPhrasingContent,
    isSelfClosingElement,
    isStrikeThrough,
    isTextNode,
    isUnderline,
    isVisible,
    isVisibleTextNode,
    isZWS,
    paragraphRelatedElementsSelector,
    previousLeaf,
} from "../utils/dom_info";
import {
    childNodes,
    closestElement,
    descendants,
    findFurthest,
    findUpTo,
    selectElements,
} from "../utils/dom_traversal";
import { FORMATTABLE_TAGS, removeStyle } from "../utils/formatting";
import { boundariesIn, leftPos, rightPos } from "../utils/position";

const NOT_A_NUMBER = /[^\d]/g;

/**
 * @typedef {Object} FormatSpec
 * @property {string} id
 * @property {string} [tagName]
 * @property {(node: Node, formatProps?: object) => boolean} isFormatted
 * @property {(node: Node) => boolean} [isTag]
 * @property {(node: Node) => boolean} hasStyle
 * @property {(node: Node, formatProps?: object) => void} addStyle
 * @property {(node: Node) => void} [addNeutralStyle]
 * @property {(node: Node) => void} removeStyle
 * @property {(node: Node) => object} [getFormatProps]
 */

/**
 * @typedef {FormatSpec[]} format_specs
 * @typedef {CSSSelector[]} redundant_format_selectors
 * Elements to unwrap on normalize when they are redundant.
 *
 * @typedef {(() => void)[]} before_format_handlers
 * @typedef {(() => void)[]} on_all_formats_removed_handlers
 * @typedef {(() => void)[]} on_format_requested_handlers
 * @typedef {(() => void)[]} on_collapsed_formats_removed_handlers
 * @typedef {((node: Node, formatSpec: FormatSpec, applyStyle: boolean) => void)[]} on_format_applied_handlers
 * @typedef {((root: Node) => void)[]} on_will_merge_adjacent_siblings_handlers
 * @typedef {((root: Node) => void)[]} on_merged_adjacent_siblings_handlers
 *
 * @typedef {((node: Node, options: { applyStyle: boolean, formatProps: object, formatSpec: FormatSpec }) => Node | undefined)[]} formattable_node_providers
 * @typedef {((selection: EditorSelection) => boolean | undefined)[]} can_format_content_predicates
 * @typedef {((className: string, targetClassName?: string) => boolean | undefined)[]} is_format_class_predicates
 * @typedef {((node: Node) => boolean | undefined)[]} can_remove_format_predicates
 * @typedef {((node: Node, blockNode: Node) => boolean | undefined)[]} is_node_in_same_block_segment_predicates
 * @typedef {((ancestor: Node, formatName: string, formatProps: object) => boolean | undefined)[]} is_format_splittable_predicates
 *
 * @typedef {(({
 *      node: Node,
 *      nodeStyle: CSSStyleProperties,
 *      node2: Node,
 *      node2Style: CSSStyleProperties,
 * }) => void | true)[]} are_similar_elements_overrides
 */

export class FormatPlugin extends Plugin {
    static id = "format";
    static dependencies = ["dom", "selection", "history", "input", "split", "delete", "properties"];
    // TODO ABD: refactor to handle Knowledge comments inside this plugin without sharing mergeAdjacentInlines.
    static shared = shared([
        "areSimilarElements",
        "canFormatContent",
        "distributeFormats",
        "getOrCreateZws",
        "mergeAdjacentInlines",
        "removeSelectionFormats",
        "requestFormat",
        "getPendingIntents",
        "moveFormats",
    ]);
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "formatBold",
                description: _t("Toggle bold"),
                icon: "format_bold",
                run: this.requestFormat.bind(this, "bold"),
                isAvailable: this.canFormatContent.bind(this),
            },
            {
                id: "formatItalic",
                description: _t("Toggle italic"),
                icon: "format_italic",
                run: this.requestFormat.bind(this, "italic"),
                isAvailable: this.canFormatContent.bind(this),
            },
            {
                id: "formatUnderline",
                description: _t("Toggle underline"),
                icon: "format_underlined",
                run: this.requestFormat.bind(this, "underline"),
                isAvailable: this.canFormatContent.bind(this),
            },
            {
                id: "formatStrikethrough",
                description: _t("Toggle strikethrough"),
                icon: "strikethrough_s",
                run: this.requestFormat.bind(this, "strikeThrough"),
                isAvailable: this.canFormatContent.bind(this),
            },
            {
                id: "removeFormat",
                description: (sel, nodes) =>
                    nodes && this.canRemoveFormat(nodes)
                        ? _t("Remove Format")
                        : _t("Selection has no format"),
                icon: "ink_eraser",
                run: this.removeAllFormats.bind(this),
                isAvailable: this.dependencies.dom.supportsHtmlContent,
            },
        ],
        shortcuts: [
            { hotkey: "control+b", commandId: "formatBold" },
            { hotkey: "control+i", commandId: "formatItalic" },
            { hotkey: "control+u", commandId: "formatUnderline" },
            { hotkey: "control+5", commandId: "formatStrikethrough" },
            // On macOS, ⌘ + Space opens Spotlight and never reaches the editor.
            ...(isMacOS() ? [] : [{ hotkey: "control+space", commandId: "removeFormat" }]),
        ],
        toolbar_groups: withSequence(20, { id: "decoration", description: _t("Decoration") }),
        toolbar_items: [
            {
                id: "bold",
                description: _t("Bold"),
                groupId: "decoration",
                namespaces: ["compact", "expanded", "text", "table"],
                commandId: "formatBold",
                isActive: () =>
                    this.activeFormats["bold"]?.applyStyle ?? this.isFormatActive("bold"),
            },
            {
                id: "italic",
                description: _t("Italic"),
                groupId: "decoration",
                namespaces: ["compact", "expanded", "text", "table"],
                commandId: "formatItalic",
                isActive: () =>
                    this.activeFormats["italic"]?.applyStyle ?? this.isFormatActive("italic"),
            },
            {
                id: "underline",
                description: _t("Underline"),
                groupId: "decoration",
                namespaces: ["compact", "expanded", "text", "table"],
                commandId: "formatUnderline",
                isActive: () =>
                    this.activeFormats["underline"]?.applyStyle ?? this.isFormatActive("underline"),
            },
            {
                id: "strikethrough",
                description: _t("Strikethrough"),
                groupId: "decoration",
                commandId: "formatStrikethrough",
                isActive: () =>
                    this.activeFormats["strikeThrough"]?.applyStyle ??
                    this.isFormatActive("strikeThrough"),
            },
            withSequence(20, {
                id: "remove_format",
                groupId: "decoration",
                commandId: "removeFormat",
                isDisabled: (sel, nodes) => !this.canRemoveFormat(nodes),
            }),
        ],
        format_specs: [
            {
                id: "italic",
                tagName: "em",
                isFormatted: isItalic,
                isTag: (node) => ["EM", "I"].includes(node.tagName),
                hasStyle: (node) => Boolean(node.style && node.style["font-style"]),
                addStyle: (node) => (node.style["font-style"] = "italic"),
                addNeutralStyle: (node) => (node.style["font-style"] = "normal"),
                removeStyle: (node) => removeStyle(node, "font-style"),
            },
            {
                id: "bold",
                tagName: "strong",
                isFormatted: isBold,
                isTag: (node) => ["STRONG", "B"].includes(node.tagName),
                hasStyle: (node) => Boolean(node.style && node.style["font-weight"]),
                addStyle: (node) => (node.style["font-weight"] = "bolder"),
                addNeutralStyle: (node) => {
                    node.style["font-weight"] = "normal";
                },
                removeStyle: (node) => removeStyle(node, "font-weight"),
            },
            {
                id: "underline",
                tagName: "u",
                isFormatted: isUnderline,
                isTag: (node) => node.tagName === "U",
                hasStyle: (node) =>
                    node.style &&
                    (node.style["text-decoration"].includes("underline") ||
                        node.style["text-decoration-line"].includes("underline")),
                addStyle: (node) => (node.style["text-decoration-line"] += " underline"),
                removeStyle: (node) =>
                    removeStyle(
                        node,
                        node.style["text-decoration"].includes("underline")
                            ? "text-decoration"
                            : "text-decoration-line",
                        "underline"
                    ),
            },
            {
                id: "strikeThrough",
                tagName: "s",
                isFormatted: isStrikeThrough,
                isTag: (node) => node.tagName === "S",
                hasStyle: (node) =>
                    node.style &&
                    (node.style["text-decoration"].includes("line-through") ||
                        node.style["text-decoration-line"].includes("line-through")),
                addStyle: (node) => (node.style["text-decoration-line"] += " line-through"),
                removeStyle: (node) =>
                    removeStyle(
                        node,
                        node.style["text-decoration"].includes("line-through")
                            ? "text-decoration"
                            : "text-decoration-line",
                        "line-through"
                    ),
            },
        ],
        /** Handlers */
        on_beforeinput_handlers: withSequence(20, this.onBeforeInput.bind(this)),
        // Runs before the history starts, so the ZWS is not recorded.
        on_editor_started_handlers: withSequence(5, this.fillEmptyInlines.bind(this)),
        on_selectionchange_handlers: this.clearPendingFormats.bind(this),
        on_will_insert_handlers: this.onWillInsert.bind(this),
        on_deleted_handlers: this.convertEmptyFormatToPendingIntent.bind(this),

        /** Processors */
        clean_for_save_processors: [
            this.cleanForSave.bind(this),
            // Runs last, so the other processors can still read data-oe-zws-empty-inline.
            withSequence(Infinity, this.removeEmptyInlineZWS.bind(this)),
        ],
        normalize_processors: [this.normalize.bind(this), this.unwrapRedundantElements.bind(this)],

        /** Predicates */
        is_char_tangible_for_keyboard_navigation_predicates: (_, char) => {
            if (char === "\u200b") {
                return false;
            }
        },
        is_format_splittable_predicates: (ancestor, formatName, formatProps) => {
            // An element carrying a class no format owns must stay whole:
            // splitting it would copy that class onto every fragment.
            if (
                ancestor.classList.length &&
                ![...ancestor.classList].every(
                    (className) =>
                        this.checkPredicates(
                            "is_format_class_predicates",
                            className,
                            formatProps?.className
                        ) ?? false
                )
            ) {
                return false;
            }
        },
    };

    setup() {
        this.activeFormats = {};
        this.formatSpecs = this.getResource("format_specs");
        this.orphanedZws = new Set();
    }

    fillEmptyInlines() {
        // Give the elements saved empty with data-oe-zws-empty-inline, and the
        // empty inline fields, a ZWS so the cursor can go in, if they are
        // editable.
        for (const element of selectElements(
            this.editable,
            "[data-oe-zws-empty-inline]:empty, [data-oe-field]"
        )) {
            if (!element.isContentEditable) {
                continue;
            }
            if (element.hasAttribute("data-oe-zws-empty-inline")) {
                // fillEmpty skips elements that already have the attribute.
                element.append(this.document.createTextNode("\u200B"));
            } else if (!isVisible(element) && !isBlock(element)) {
                fillEmpty(element);
            }
        }
    }

    getFormatSpec(formatName) {
        return this.formatSpecs.find((spec) => spec.id === formatName);
    }

    /**
     * Remove formats from the current selection, toggling each off via
     * requestFormat.
     *
     * @param {string[]} [formatNames] formats to remove (defaults to all)
     */
    removeSelectionFormats(formatNames = this.formatSpecs.map((spec) => spec.id)) {
        for (const formatName of formatNames) {
            if (this.getFormatSpec(formatName).removeStyle && this.hasFormat(formatName)) {
                this.requestFormat(formatName, { applyStyle: false, commit: false });
            }
        }
    }

    /**
     * When a delete leaves the cursor inside an empty styled inline, convert
     * that inline back into a pending format intent ({@link activeFormats}) so
     * the format survives for the next typed character.
     */
    convertEmptyFormatToPendingIntent() {
        const selection = this.dependencies.selection.getEditableSelection();
        const anchorNode = selection.anchorNode;
        let element = closestElement(anchorNode);
        if (!isZWS(element) || !isPhrasingContent(element)) {
            return;
        }
        const cursor = this.dependencies.selection.preserveSelection();
        while (
            (isZWS(element) || isEmpty(element)) &&
            isPhrasingContent(element) &&
            !this.dependencies.delete.isUnremovable(element)
        ) {
            const specs = this.formatSpecs.filter(
                (spec) => spec.isTag?.(element) || spec.hasStyle?.(element)
            );
            if (!specs.length) {
                break;
            }
            const parent = element.parentElement;
            const restore = prepareUpdate(...leftPos(anchorNode), ...rightPos(anchorNode));
            for (const spec of specs) {
                const formatProps = spec.getFormatProps?.(element);
                this.activeFormats[spec.id] = { applyStyle: true, formatProps };
                element = removeFormat(element, spec, cursor);
                if (!element) {
                    // Unwrapped or removed: nothing left to recover from it.
                    break;
                }
            }
            if (
                element?.isConnected &&
                element.getAttributeNames().length === 1 &&
                element.hasAttribute("data-oe-zws-empty-inline")
            ) {
                cursor.update(callbacksForCursorUpdate.remove(element));
                element.remove();
            }
            restore();
            element = parent;
            // Delete is a special case: it triggers a selectionchange, which
            // would normally discard pending format intents (see
            // clearPendingFormats). Here we have just recorded one from the
            // emptied inline, so we skip that next clear to preserve it.
            this.skipNextFormatClear = true;
        }
        cursor.restore();
    }

    /**
     * Remove every removable format from the selection.
     *
     * For a non-collapsed selection the formats are stripped from the DOM
     * immediately. For a collapsed selection it discards any pending format
     * intents and records a pending removal for each active format, applied to
     * the next typed character (see {@link applyPendingFormats}).
     */
    removeAllFormats() {
        const sel = this.dependencies.selection.getEditableSelection();
        const targetedNodes = this.dependencies.selection.getTargetedNodes();
        if (sel.isCollapsed) {
            this.activeFormats = {}; // discard pending "apply" intents
            for (const spec of this.formatSpecs) {
                if (spec.removeStyle && this.hasFormat(spec.id, targetedNodes)) {
                    this.activeFormats[spec.id] = { applyStyle: false };
                }
            }
            this.trigger("on_collapsed_formats_removed_handlers");
            return;
        }
        this.removeSelectionFormats();
        this.trigger("on_all_formats_removed_handlers");
        this.dependencies.history.commit();
    }

    /**
     * Tells whether the given format can be applied to the given node.
     *
     * @param {Node} node
     * @param {string} formatName
     * @returns {boolean}
     */
    isFormattable(node, formatName) {
        let formattable = this.dependencies.properties.get(node, "formattable");
        if (Array.isArray(formattable)) {
            formattable = formattable.includes(formatName) || undefined;
        }
        if (formattable === false || !this.dependencies.selection.isNodeEditable(node)) {
            return false;
        }
        if (formattable) {
            return true;
        }
        const systemNodesSelector = this.getResource("system_node_selectors").join(", ");
        if (systemNodesSelector && closestElement(node, systemNodesSelector)) {
            return false;
        }
        if (isTextNode(node)) {
            return isVisibleTextNode(node) || isZWS(node);
        }
        if (node.nodeName === "BR") {
            const prevLeaf = previousLeaf(node, closestBlock(node));
            return !prevLeaf || prevLeaf.nodeName === "BR";
        }
        return false;
    }

    /**
     * Return true if the current selection on the editable contains a formatted
     * node
     *
     * @param {String} format 'bold'|'italic'|'underline'|'strikeThrough'|'switchDirection'
     * @param {Node[]} [targetedNodes]
     * @returns {boolean}
     */
    hasFormat(format, targetedNodes = this.dependencies.selection.getTargetedNodes()) {
        const formatSpec = this.getFormatSpec(format);
        const formattableNodes = targetedNodes.filter((node) => this.isFormattable(node, format));
        return formattableNodes.some((node) => {
            if (formatSpec.isFormatted(node)) {
                return true;
            }
            const target = this.getFormatTarget(node, formatSpec, { applyStyle: false });
            return !!target && formatSpec.isFormatted(target);
        });
    }

    /**
     * Returns the element a `formattable_node_providers` redirects the format
     * of the given node to, if that element can be formatted.
     *
     * @param {Node} node
     * @param {FormatSpec} formatSpec
     * @param {Object} [options]
     * @param {boolean} [options.applyStyle]
     * @param {Object} [options.formatProps]
     * @returns {Node | undefined}
     */
    getFormatTarget(node, formatSpec, { applyStyle, formatProps } = {}) {
        for (const provider of this.getResource("formattable_node_providers")) {
            const target = provider(node, { applyStyle, formatProps, formatSpec });
            if (target) {
                return this.dependencies.properties.get(target, "formattable", true)
                    ? target
                    : undefined;
            }
        }
    }

    /**
     * Return true if the current selection on the editable appears as the given
     * format. The selection is considered to appear as that format if every
     * text node in it appears as that format.
     *
     * @param {String} format 'bold'|'italic'|'underline'|'strikeThrough'|'switchDirection'
     * @param {Node[]} [targetedNodes]
     * @returns {boolean}
     */
    isFormatActive(format, targetedNodes = this.dependencies.selection.getTargetedNodes()) {
        const isFormatted = this.getFormatSpec(format).isFormatted;
        const formattableNodes = targetedNodes.filter((node) => this.isFormattable(node, format));
        const selection = this.dependencies.selection.getSelectionData().deepEditableSelection;
        if (!formattableNodes.length && selection.isCollapsed) {
            return isFormatted(selection.anchorNode);
        }
        let hasFormatted = false;
        for (const node of formattableNodes) {
            if (isFormatted(node)) {
                hasFormatted = true;
            } else if (!/^\s+$/.test(node.nodeValue)) {
                // If the node is not formatted and contains some non-whitespace
                // character, the format can't be active.
                return false;
            }
            // unformatted whitespace, skip.
        }
        return hasFormatted;
    }

    canRemoveFormat(targetedNodes) {
        const editableTargetedNodes = targetedNodes.filter(
            this.dependencies.selection.isNodeEditable
        );
        for (const spec of this.formatSpecs) {
            if (spec.removeStyle && this.hasFormat(spec.id, editableTargetedNodes)) {
                return true;
            }
        }
        return this.checkPredicates("can_remove_format_predicates", editableTargetedNodes) ?? false;
    }

    /**
     * Toggle or set a format on the current selection.
     *
     * For a non-collapsed selection, the format is applied immediately to the
     * DOM via {@link formatSelection}.
     *
     * For a collapsed selection, nothing is mutated: the intent is recorded in
     * {@link activeFormats} and applied lazily the next time the user types
     * or a programmatic insert happens (see {@link applyPendingFormats}).
     *
     * @param {string} formatName
     * @param {Object} [options]
     * @param {boolean} [options.applyStyle]
     * @param {Object} [options.formatProps]
     */
    requestFormat(formatName, options) {
        const sel = this.dependencies.selection.getEditableSelection();
        if (!sel.isCollapsed) {
            this.formatSelection(formatName, options);
            return;
        }
        const domActive = this.isFormatActive(formatName);
        const pending = this.activeFormats[formatName];
        if (options?.applyStyle === undefined && pending?.applyStyle === !domActive) {
            delete this.activeFormats[formatName];
        } else {
            this.activeFormats[formatName] = {
                applyStyle: options?.applyStyle ?? !(pending?.applyStyle ?? domActive),
                formatProps: options?.formatProps,
            };
        }
        this.trigger("on_format_requested_handlers");
    }

    /**
     * Moves the formats carried by `fromEl` onto `toEl`. `fromEl` is unwrapped
     * when a removal leaves it with nothing of its own.
     *
     * @param {Element} fromEl
     * @param {Element} toEl
     * @param {string[]} [formatNames] formats to move (defaults to all)
     */
    moveFormats(fromEl, toEl, formatNames = this.formatSpecs.map((spec) => spec.id)) {
        const cursor = this.dependencies.selection.preserveSelection();
        for (const formatSpec of this.formatSpecs) {
            if (
                !formatNames.includes(formatSpec.id) ||
                (!formatSpec.isTag?.(fromEl) && !formatSpec.hasStyle?.(fromEl))
            ) {
                continue;
            }
            const formatProps = formatSpec.getFormatProps?.(fromEl);
            if (formatSpec.getFormatProps && !formatProps) {
                continue;
            }
            fromEl = removeFormat(fromEl, formatSpec, cursor);
            formatSpec.addStyle(toEl, formatProps);
            if (!fromEl) {
                // Unwrapped or removed: nothing left to take a format from.
                return;
            }
        }
    }

    formatSelection(formatName, { applyStyle, formatProps, commit = true } = {}) {
        const selection = this.dependencies.split.splitSelection();
        if (typeof applyStyle === "undefined") {
            applyStyle = !this.isFormatActive(formatName);
        }
        this.trigger("before_format_handlers");
        const cursor = this.dependencies.selection.preserveSelection();
        let targetedNodes = this.dependencies.selection.getTargetedNodes();
        if (!selection.isCollapsed && isEmptyBlock(selection.endContainer)) {
            targetedNodes = [
                ...targetedNodes,
                selection.endContainer,
                ...descendants(selection.endContainer),
            ];
        }

        const formatSpec = this.getFormatSpec(formatName);
        const formattableNodes = targetedNodes.filter((node) =>
            this.isFormattable(node, formatName)
        );
        const unformattedNodes = [
            ...new Set(
                formattableNodes.flatMap((node) => {
                    const target = this.getFormatTarget(node, formatSpec, {
                        applyStyle,
                        formatProps,
                    });
                    if (target) {
                        return [target];
                    }
                    const block = closestElement(node, paragraphRelatedElementsSelector);
                    if (
                        block &&
                        // we only allow to remove style from
                        // paragraphRelatedElements not apply.
                        !applyStyle &&
                        isContentEditable(block) &&
                        (this.dependencies.selection.areNodeContentsFullySelected(block) ||
                            (selection.isCollapsed && isEmptyBlock(block)))
                    ) {
                        return [block];
                    }
                    return [node];
                })
            ),
        ];

        for (const node of unformattedNodes) {
            if (isTextNode(node) || node.nodeName === "BR") {
                const { inlineAncestor, parentNode } = this.splitInlineAncestors(node, {
                    formatName,
                    formatProps,
                    cursor,
                });
                const firstBlockOrClassHasFormat = formatSpec.isFormatted(parentNode, formatProps);
                if (firstBlockOrClassHasFormat && !applyStyle) {
                    formatSpec.addNeutralStyle &&
                        formatSpec.addNeutralStyle(getOrCreateSpan(node, inlineAncestor, cursor));
                } else if (!firstBlockOrClassHasFormat && applyStyle) {
                    const tag =
                        formatSpec.tagName && this.document.createElement(formatSpec.tagName);
                    if (tag) {
                        cursor.update(callbacksForCursorUpdate.after(node, tag));
                        node.after(tag);
                        cursor.update(callbacksForCursorUpdate.append(tag, node));
                        tag.append(node);

                        if (!formatSpec.isFormatted(tag, formatProps)) {
                            cursor.update(callbacksForCursorUpdate.unwrap(tag));
                            unwrapContents(tag);
                            formatSpec.addStyle(
                                getOrCreateSpan(node, inlineAncestor, cursor),
                                formatProps
                            );
                        }
                    } else {
                        formatSpec.addStyle(
                            getOrCreateSpan(node, inlineAncestor, cursor),
                            formatProps
                        );
                    }
                }
            } else {
                const nodesToUnformat = descendants(node).filter(
                    (n) =>
                        isElement(n) &&
                        (this.checkPredicates(
                            "is_node_in_same_block_segment_predicates",
                            n,
                            node
                        ) ??
                            true)
                );
                for (const n of [node, ...nodesToUnformat]) {
                    removeFormat(n, formatSpec, cursor);
                }
                if (applyStyle && !formatSpec.isFormatted(node, formatProps)) {
                    formatSpec.addStyle(node, formatProps);
                } else if (
                    !applyStyle &&
                    formatSpec.isFormatted(node, formatProps) &&
                    formatSpec.addNeutralStyle
                ) {
                    formatSpec.addNeutralStyle(node);
                }
            }
            this.trigger("on_format_applied_handlers", node, formatSpec, applyStyle);
        }

        cursor.restore();
        if (
            unformattedNodes.length === 1 &&
            unformattedNodes[0] &&
            isTextNode(unformattedNodes[0]) &&
            unformattedNodes[0].textContent === "\u200B"
        ) {
            const zws = unformattedNodes[0];
            this.dependencies.selection.setSelection(
                { anchorNode: zws, anchorOffset: zws.length },
                { normalize: false }
            );
            this.orphanedZws.add(zws);
        }
        if (commit) {
            this.dependencies.history.commit();
        }
    }

    splitInlineAncestors(node, { formatName, formatProps, cursor }) {
        let inlineAncestor;
        /** @type { Node } */
        let currentNode = node;
        let parentNode = node.parentElement;
        const formatSpec = this.getFormatSpec(formatName);

        // Remove the format on all inline ancestors until a block or an
        // ancestor no plugin allows to be split.
        while (parentNode && !isBlock(parentNode)) {
            const splittable =
                // A text effect is unsplittable structurally, but formats are
                // still allowed to break it up.
                (!this.dependencies.split.isUnsplittable(parentNode) ||
                    parentNode.dataset.textEffect) &&
                (this.checkPredicates(
                    "is_format_splittable_predicates",
                    parentNode,
                    formatName,
                    formatProps
                ) ??
                    true);

            if (splittable) {
                const newLastAncestorInlineFormat = this.dependencies.split.splitAroundUntil(
                    currentNode,
                    parentNode
                );
                removeFormat(newLastAncestorInlineFormat, formatSpec, cursor);
                if (newLastAncestorInlineFormat.isConnected) {
                    inlineAncestor = newLastAncestorInlineFormat;
                    currentNode = newLastAncestorInlineFormat;
                }
                parentNode = currentNode.parentElement;
            } else {
                break;
            }
        }
        return { inlineAncestor, parentNode };
    }

    normalize(root) {
        for (const zws of this.orphanedZws) {
            this.orphanedZws.delete(zws);
            if (!zws.isConnected) {
                continue;
            }
            const cursor = this.dependencies.selection.preserveSelection();
            const restore = prepareUpdate(...leftPos(zws), ...rightPos(zws));
            cleanTextNode(zws, "\u200B", cursor);
            restore();
            cursor.restore();
        }

        for (const el of selectElements(root, "[data-oe-zws-empty-inline]")) {
            if (isVisible(el)) {
                // The element has some meaningful text. Remove the ZWS in it.
                delete el.dataset.oeZwsEmptyInline;
                this.cleanZWS(el);
                if (
                    el.tagName === "SPAN" &&
                    el.getAttributeNames().length === 0 &&
                    el.classList.length === 0
                ) {
                    // Useless span, unwrap it.
                    unwrapContents(el);
                }
            }
        }
        this.mergeAdjacentInlines(root);
        return root;
    }

    cleanForSave(root, { preserveSelection = false } = {}) {
        for (const element of root.querySelectorAll("[data-oe-zws-empty-inline]")) {
            let currentElement = element.parentElement;
            this.cleanElement(element, { preserveSelection });
            while (
                currentElement &&
                !isBlock(currentElement) &&
                !currentElement.childNodes.length
            ) {
                const parentElement = currentElement.parentElement;
                currentElement.remove();
                currentElement = parentElement;
            }
            if (currentElement && isBlock(currentElement)) {
                fillEmpty(currentElement);
            }
        }
        this.mergeAdjacentInlines(root, { preserveSelection });
        return root;
    }

    removeEmptyInlineZWS(root, { preserveSelection = false } = {}) {
        // The ZWS is only needed while editing, so don't save it. The attribute
        // is kept so the ZWS is put back on load.
        for (const element of selectElements(root, "[data-oe-zws-empty-inline]")) {
            this.cleanZWS(element, { preserveSelection });
        }
        return root;
    }

    cleanElement(element, { preserveSelection }) {
        if (isVisible(element)) {
            // The element has some meaningful text. Remove the ZWS in it.
            delete element.dataset.oeZwsEmptyInline;
            this.cleanZWS(element, { preserveSelection });
            return;
        }
        // Removing the element would also remove the unremovable nodes inside it.
        if (
            [element, ...descendants(element)].some((node) =>
                this.dependencies.delete.isUnremovable(node)
            )
        ) {
            return;
        }
        if (
            ![...element.classList].every(
                (c) => this.checkPredicates("is_format_class_predicates", c) ?? false
            )
        ) {
            // Original comment from web_editor:
            // We only remove the empty element if it has no class, to ensure we
            // don't break visual styles (in that case, its ZWS was kept to
            // ensure the cursor can be placed in it).
            return;
        }
        delete element.dataset.oeZwsEmptyInline;
        const restore = prepareUpdate(...leftPos(element), ...rightPos(element));
        element.remove();
        restore();
    }

    cleanZWS(element, { preserveSelection = true } = {}) {
        const textNodes = descendants(element).filter(isTextNode);
        const cursors = preserveSelection ? this.dependencies.selection.preserveSelection() : null;
        for (const node of textNodes) {
            cleanTextNode(node, "\u200B", cursors);
        }
        cursors?.restore();
    }

    insertText(selection, content) {
        if (selection.anchorNode.nodeType === Node.TEXT_NODE) {
            selection = this.dependencies.selection.setSelection(
                {
                    anchorNode: selection.anchorNode.parentElement,
                    anchorOffset: splitTextNode(selection.anchorNode, selection.anchorOffset),
                },
                { normalize: false }
            );
        }

        const txt = this.document.createTextNode(content || "#");
        const restore = prepareUpdate(selection.anchorNode, selection.anchorOffset);
        selection.anchorNode.insertBefore(
            txt,
            selection.anchorNode.childNodes[selection.anchorOffset]
        );
        restore();
        const [anchorNode, anchorOffset, focusNode, focusOffset] = boundariesIn(txt);
        this.dependencies.selection.setSelection(
            { anchorNode, anchorOffset, focusNode, focusOffset },
            { normalize: false }
        );
        return txt;
    }

    /**
     * Use the actual selection (assumed to be collapsed) and insert a
     * zero-width space at its anchor point. Then, select that zero-width
     * space.
     *
     * @returns {Node} the inserted zero-width space
     */
    getOrCreateZws() {
        const selection = this.dependencies.selection.getEditableSelection();
        const zws = this.insertText(selection, "\u200B");
        splitTextNode(zws, selection.anchorOffset);
        return zws;
    }

    /**
     * Discard pending format intents when the selection changes.
     */
    clearPendingFormats() {
        if (this.skipNextFormatClear) {
            this.skipNextFormatClear = false;
            return;
        }
        this.activeFormats = {};
    }

    /**
     * Apply the pending format intents recorded in {@link activeFormats} onto
     * a ZWS at the cursor.
     */
    applyPendingFormats() {
        if (!Object.keys(this.activeFormats).length) {
            return;
        }
        this.getOrCreateZws();
        for (const [formatName, { applyStyle, formatProps }] of Object.entries(
            this.activeFormats
        )) {
            this.formatSelection(formatName, { applyStyle, formatProps, commit: false });
        }
        this.activeFormats = {};
    }

    onWillInsert() {
        const selection = this.dependencies.selection.getEditableSelection();
        if (!selection.isCollapsed) {
            return;
        }
        this.applyPendingFormats();
    }

    onBeforeInput(ev) {
        if (
            ev.inputType.startsWith("format") &&
            !this.dependencies.dom.supportsHtmlContent(
                this.dependencies.selection.getEditableSelection()
            )
        ) {
            ev.preventDefault();
        }
        if (ev.inputType === "insertText") {
            const selection = this.dependencies.selection.getEditableSelection();
            if (!selection.isCollapsed) {
                return;
            }
            this.applyPendingFormats();
        }
    }

    /**
     * @param {Node} root
     * @param {Object} [options]
     * @param {boolean} [options.preserveSelection=true]
     */
    mergeAdjacentInlines(root, { preserveSelection = true } = {}) {
        this.trigger("on_will_merge_adjacent_siblings_handlers", root);
        let selectionToRestore = null;
        for (const node of [root, ...descendants(root)].filter(isElement)) {
            if (this.shouldBeMergedWithPreviousSibling(node)) {
                if (preserveSelection) {
                    selectionToRestore ??= this.dependencies.selection.preserveSelection();
                    selectionToRestore.update(callbacksForCursorUpdate.merge(node));
                }
                node.previousSibling.append(...childNodes(node));
                node.remove();
            }
        }
        selectionToRestore?.restore();
        this.trigger("on_merged_adjacent_siblings_handlers", root);
    }

    shouldBeMergedWithPreviousSibling(node) {
        const isMergeable = (node) =>
            FORMATTABLE_TAGS.includes(node.nodeName) &&
            !this.dependencies.split.isUnsplittable(node);
        const previousSibling = node.previousSibling;
        return (
            !isSelfClosingElement(node) &&
            isMergeable(node) &&
            this.areSimilarElements(node, previousSibling)
        );
    }

    areSimilarElements(node, node2) {
        if (![node, node2].every((n) => n?.nodeType === Node.ELEMENT_NODE)) {
            return false; // The nodes don't both exist or aren't both elements.
        }
        if (node.nodeName !== node2.nodeName) {
            return false; // The nodes aren't the same type of element.
        }
        for (const name of new Set([...node.getAttributeNames(), ...node2.getAttributeNames()])) {
            if (name === "style") {
                if (!hasSameStyleAttributes(node, node2)) {
                    return false;
                }
            } else if (name === "class") {
                if (!hasSameClasses(node, node2)) {
                    return false; // The nodes don't have the same classes.
                }
            } else if (node.getAttribute(name) !== node2.getAttribute(name)) {
                return false; // The nodes don't have the same attributes.
            }
        }
        if (
            [node, node2].some(
                (n) => hasPseudoElementContent(n, ":before") || hasPseudoElementContent(n, ":after")
            )
        ) {
            return false; // The nodes have pseudo elements with content.
        }
        if (isBlock(node)) {
            return false;
        }
        const nodeStyle = getComputedStyle(node);
        const node2Style = getComputedStyle(node2);
        for (const override of this.getResource("are_similar_elements_overrides")) {
            const overrideResult = override({ node, nodeStyle, node2, node2Style });
            if (overrideResult !== undefined) {
                return overrideResult;
            }
        }
        return (
            !+nodeStyle.padding.replace(NOT_A_NUMBER, "") &&
            !+node2Style.padding.replace(NOT_A_NUMBER, "") &&
            !+nodeStyle.margin.replace(NOT_A_NUMBER, "") &&
            !+node2Style.margin.replace(NOT_A_NUMBER, "")
        );
    }

    /**
     * Unwraps the elements of `redundant_format_selectors` that are redundant.
     *
     * @param {HTMLElement} root
     * @returns {HTMLElement} root
     */
    unwrapRedundantElements(root) {
        const selector = this.getResource("redundant_format_selectors").join(", ");
        if (!selector) {
            return root;
        }
        // Check all elements first, then unwrap. Unwrapping changes the DOM,
        // so checking after each unwrap would make the browser recompute the
        // styles every time.
        const redundantElements = [...selectElements(root, selector)].filter((el) =>
            this.isRedundantElement(el)
        );
        if (!redundantElements.length) {
            return root;
        }
        const cursors = this.dependencies.selection.preserveSelection();
        for (const el of redundantElements) {
            cursors.update(callbacksForCursorUpdate.unwrap(el));
            unwrapContents(el);
        }
        cursors.restore();
        return root;
    }

    /**
     * Checks if a node is redundant based on its closest element with same tag,
     * or based on its parent's visual formatting / styles.
     *
     * @param {Node} node - The DOM node to evaluate.
     * @returns {boolean} True if the node is redundant, false otherwise.
     */
    isRedundantElement(node) {
        // Ignore invalid nodes, non-elements, nodes without a parent, or nodes outside the document.
        if (
            !node ||
            node.nodeType !== Node.ELEMENT_NODE ||
            !node.parentElement ||
            !node.isConnected
        ) {
            return false;
        }

        // Semantic formatting tags without attributes whose visual formatting is
        // already inherited from their parent.
        if (!node.hasAttributes()) {
            const formatSpec = this.formatSpecs.find((spec) => spec.isTag?.(node));
            if (formatSpec) {
                return formatSpec.isFormatted(node.parentElement);
            }
            // Other tags without attributes are only redundant inside the same tag.
            return !!closestElement(node.parentElement, node.tagName);
        }

        // Check if inline styles or color classes are already provided by ancestors.
        if (node.tagName === "SPAN" || node.tagName === "FONT") {
            const hasStyle = node.hasAttribute("style");
            const hasClass = node.hasAttribute("class");

            // Only handle nodes with style or class, not exotic attributes (e.g. id).
            const expectedAttrCount = (hasStyle ? 1 : 0) + (hasClass ? 1 : 0);
            if (node.attributes.length !== expectedAttrCount) {
                return false;
            }

            // Check if inline styles match the parent's computed styles.
            // Bolder font weights stack numerically, so judge a format style
            // (bold, italic, ...) as boolean: the node and its parent must have it.
            let styleRedundant = !hasStyle;
            const formatSpec = this.formatSpecs.find((spec) => spec.isTag && spec.hasStyle(node));
            if (formatSpec) {
                styleRedundant =
                    formatSpec.isFormatted(node) && formatSpec.isFormatted(node.parentElement);
            } else if (hasStyle) {
                const parentElement = node.parentElement;
                const nodeStyle = getComputedStyle(node);
                const parentStyle = getComputedStyle(parentElement);
                styleRedundant = [...node.style].every((styleKey) => {
                    const nodeStyleValue = nodeStyle.getPropertyValue(styleKey);
                    return (
                        nodeStyleValue && nodeStyleValue === parentStyle.getPropertyValue(styleKey)
                    );
                });
            }

            // Check if color classes are covered by a closer ancestor span/font.
            let classRedundant = !hasClass;
            if (hasClass) {
                const COLOR_CLASS_REGEXES = [
                    TEXT_CLASSES_REGEX,
                    BG_CLASSES_REGEX,
                    COLOR_COMBINATION_CLASSES_REGEX,
                ];
                const nodeClasses = [...node.classList];
                // All classes must be recognized color classes.
                if (
                    !nodeClasses.every((nodeClass) =>
                        COLOR_CLASS_REGEXES.some((colorRegex) => colorRegex.test(nodeClass))
                    )
                ) {
                    return false;
                }
                const blockBoundary = closestBlock(node);
                let ancestor = node.parentElement;
                while (ancestor && ancestor !== blockBoundary) {
                    if (ancestor.tagName === "SPAN" || ancestor.tagName === "FONT") {
                        const ancestorClasses = [...ancestor.classList];
                        // Check if this node overrides a color class of the ancestor.
                        const isOverridingAncestor = nodeClasses.some((nodeClass) => {
                            const sameTypeRegex = COLOR_CLASS_REGEXES.find((colorRegex) =>
                                colorRegex.test(nodeClass)
                            );
                            return ancestorClasses.some(
                                (ancestorClass) =>
                                    ancestorClass !== nodeClass &&
                                    sameTypeRegex?.test(ancestorClass)
                            );
                        });
                        if (isOverridingAncestor) {
                            return false;
                        } else if (
                            hasClassesSubset(
                                node.getAttribute("class"),
                                ancestor.getAttribute("class")
                            )
                        ) {
                            classRedundant = true;
                            break;
                        }
                    }
                    ancestor = ancestor.parentElement;
                }
            }
            return styleRedundant && classRedundant;
        }

        return false;
    }

    /**
     * Moves the format tags wrapping the element (bold, italic, underline,
     * strikethrough) inside it, so that they apply to its content and can be
     * removed from it: `<s>a<a>b</a>c</s>` becomes
     * `<s>a</s><a><s>b</s></a><s>c</s>`. Only the formats inside the closest
     * block or unsplittable ancestor (e.g. a QWeb directive) are moved.
     *
     * @param {HTMLElement} element
     */
    distributeFormats(element) {
        const isFormat = (node) => this.formatSpecs.some((spec) => spec.isTag?.(node));
        const limitAncestor = closestElement(
            element.parentElement,
            (ancestor) => isBlock(ancestor) || this.dependencies.split.isUnsplittable(ancestor)
        );
        const outerFormat = findFurthest(element.parentElement, limitAncestor, isFormat);
        if (!outerFormat) {
            return;
        }
        const cursors = this.dependencies.selection.preserveSelection();
        // Remove the empty text nodes around the element, so that the split
        // leaves no empty format.
        for (const node of childNodes(element.parentElement).filter(isEmptyTextNode)) {
            cursors.update(callbacksForCursorUpdate.remove(node));
            node.remove();
        }
        const formats = this.dependencies.split.splitAroundUntil(element, outerFormat);
        cursors.update(callbacksForCursorUpdate.unwrap(element));
        unwrapContents(element);
        cursors.update(callbacksForCursorUpdate.before(formats, element));
        formats.before(element);
        cursors.update(callbacksForCursorUpdate.append(element, formats));
        element.append(formats);
        cursors.restore();
    }

    canFormatContent(selection) {
        const predicatesResult = this.checkPredicates("can_format_content_predicates", selection);
        if (predicatesResult !== undefined) {
            return predicatesResult && this.dependencies.dom.supportsHtmlContent(selection);
        }
        const { anchorNode, focusNode } = selection;
        if (anchorNode === focusNode && !isContentEditable(anchorNode)) {
            return false;
        }
        return this.dependencies.dom.supportsHtmlContent(selection);
    }

    /**
     * Returns the pending format intent for a collapsed selection.
     * @returns {{ applyStyle: boolean, formatProps?: Object }}
     */
    getPendingIntents() {
        return this.activeFormats;
    }
}

function getOrCreateSpan(node, ancestor, cursor) {
    const document = node.ownerDocument;
    if (ancestor) {
        const reusableSpan = findUpTo(
            node,
            ancestor.parentElement,
            (el) => el.tagName === "SPAN" && !el.dataset.textEffect && isContentEditable(el)
        );
        if (reusableSpan) {
            return reusableSpan;
        }
    }
    const span = document.createElement("span");
    const wrapTarget = ancestor ?? node;
    cursor.update(callbacksForCursorUpdate.after(wrapTarget, span));
    wrapTarget.after(span);
    cursor.update(callbacksForCursorUpdate.append(span, wrapTarget));
    span.append(wrapTarget);
    return span;
}
/**
 * Removes a format from an element.
 *
 * @returns {Element | undefined} the element now carrying the content - the
 *  same node, or its replacement when the removal renames the element's tag
 *  or `undefined` when the element was unwrapped or removed entirely.
 */
export function removeFormat(node, formatSpec, cursor) {
    const document = node.ownerDocument;
    node = closestElement(node);
    if (formatSpec.hasStyle(node)) {
        formatSpec.removeStyle(node);
        if (["SPAN", "FONT"].includes(node.tagName) && !node.getAttributeNames().length) {
            cursor?.update(callbacksForCursorUpdate.unwrap(node));
            unwrapContents(node);
            return;
        }
    }

    if (formatSpec.isTag && formatSpec.isTag(node)) {
        const attributesNames = node
            .getAttributeNames()
            .filter((name) => name !== "data-oe-zws-empty-inline");
        if (attributesNames.length) {
            // Change tag name
            const newNode = document.createElement("span");
            while (node.firstChild) {
                cursor?.update(callbacksForCursorUpdate.append(newNode, node.firstChild));
                newNode.appendChild(node.firstChild);
            }
            for (let index = node.attributes.length - 1; index >= 0; --index) {
                newNode.attributes.setNamedItem(node.attributes[index].cloneNode());
            }
            cursor?.remapNode(node, newNode);
            node.parentNode.replaceChild(newNode, node);
            return newNode;
        } else if (
            node.getAttributeNames().length === 1 &&
            node.hasAttribute("data-oe-zws-empty-inline")
        ) {
            cursor?.update(callbacksForCursorUpdate.remove(node));
            node.remove();
            return;
        } else {
            cursor?.update(callbacksForCursorUpdate.unwrap(node));
            unwrapContents(node);
            return;
        }
    }
    return node;
}
