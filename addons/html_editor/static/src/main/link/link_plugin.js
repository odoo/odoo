import { Plugin } from "@html_editor/plugin";
<<<<<<< ea8c422a8af4fec1ae192cac791f6e9afa0808e1
import { closestElement, descendants, selectElements } from "@html_editor/utils/dom_traversal";
import { mergeAdjacentTextNodes, removeClass, unwrapContents } from "@html_editor/utils/dom";
||||||| a2eb3129f1892f546ed2ce8368b72b71dc51b2ec
import { cleanTrailingBR, mergeAdjacentTextNodes, unwrapContents } from "@html_editor/utils/dom";
import { childNodes, closestElement, selectElements } from "@html_editor/utils/dom_traversal";
=======
import { cleanTrailingBR, mergeAdjacentTextNodes, unwrapContents } from "@html_editor/utils/dom";
import {
    childNodes,
    closestElement,
    getAdjacentPreviousSiblings,
    selectElements,
} from "@html_editor/utils/dom_traversal";
>>>>>>> 11bcd54554e1d605206ad3d8ffd578b1b37bb77b
import { findInSelection, callbacksForCursorUpdate } from "@html_editor/utils/selection";
import { _t } from "@web/core/l10n/translation";
import { LinkPopover } from "./link_popover";
import { DIRECTIONS, leftPos, nodeSize, rightPos } from "@html_editor/utils/position";
import { EMAIL_REGEX, URL_REGEX, cleanZWChars, deduceURLfromText } from "./utils";
<<<<<<< ea8c422a8af4fec1ae192cac791f6e9afa0808e1
import {
    isContentEditable,
    isElement,
    isPhrasingContent,
    isProtected,
    isProtecting,
    isTextNode,
    isVisible,
    isZwnbsp,
} from "@html_editor/utils/dom_info";
||||||| a2eb3129f1892f546ed2ce8368b72b71dc51b2ec
import { isVisible, isZwnbsp } from "@html_editor/utils/dom_info";
=======
import { isTextNode, isVisible, isZwnbsp } from "@html_editor/utils/dom_info";
>>>>>>> 11bcd54554e1d605206ad3d8ffd578b1b37bb77b
import { KeepLast } from "@web/core/utils/concurrency";
import { rpc } from "@web/core/network/rpc";
import { memoize } from "@web/core/utils/functions";
import { withSequence } from "@html_editor/utils/resource";
import { isBlock, closestBlock } from "@html_editor/utils/blocks";
import { isHtmlContentSupported } from "@html_editor/core/selection_plugin";
import { removeFormat } from "@html_editor/core/format_plugin";
import { isBrowserFirefox, isBrowserSafari } from "@web/core/browser/feature_detection";
import { FONT_SIZE_CLASSES, formatsSpecs } from "@html_editor/utils/formatting";

const FONT_SIZED_SPAN_SELECTOR = [
    ...FONT_SIZE_CLASSES.map((className) => `span.${className}`),
    'span[style*="font-size"]',
].join(", ");
const FONT_SIZED_BUTTON_CLASS = "o_btn_with_font_size";

/** @typedef {import("@odoo/owl").Component} Component */
/** @typedef {import("plugins").CSSSelector} CSSSelector */
/**
 * @typedef {import("@html_editor/core/selection_plugin").EditorSelection} EditorSelection
 */

/**
 * @param {EditorSelection} selection
 */
function isLinkActive(selection) {
    const linkElementAnchor = closestElement(selection.anchorNode, "A");
    const linkElementFocus = closestElement(selection.focusNode, "A");
    if (linkElementFocus && linkElementAnchor) {
        return linkElementAnchor === linkElementFocus;
    }
    if (linkElementAnchor || linkElementFocus) {
        return true;
    }

    return false;
}

/**
 * @param { HTMLAnchorElement } link
 * @param {number} offset
 * @returns {"start"|"end"|false}
 */
function isPositionAtEdgeofLink(link, offset) {
    const childNodes = [...link.childNodes];
    if (!childNodes.length) {
        return "end";
    }
    let firstVisibleIndex = childNodes.findIndex(isVisible);
    firstVisibleIndex = firstVisibleIndex === -1 ? 0 : firstVisibleIndex;
    if (offset <= firstVisibleIndex) {
        return "start";
    }
    let lastVisibleIndex = childNodes.reverse().findIndex(isVisible);
    lastVisibleIndex = lastVisibleIndex === -1 ? 0 : childNodes.length - lastVisibleIndex;
    if (offset >= lastVisibleIndex) {
        return "end";
    }
    return false;
}

async function fetchExternalMetaData(url) {
    // Get the external metadata
    try {
        return await rpc("/html_editor/link_preview_external", {
            preview_url: url,
        });
    } catch {
        // when it's not possible to fetch the metadata we don't want to block the ui
        return;
    }
}

async function fetchInternalMetaData(url) {
    // Get the internal metadata
    const keepLastPromise = new KeepLast();
    const urlParsed = new URL(url);
    // Enforce the current page's protocol to prevent mixed content issues.
    if (urlParsed.protocol !== window.location.protocol) {
        urlParsed.protocol = window.location.protocol;
    }

    const result = await keepLastPromise
        .add(fetch(urlParsed, { headers: { "Odoo-Link-Preview": "True" } }))
        .then((response) => response.text())
        .then(async (content) => {
            const html_parser = new window.DOMParser();
            const doc = html_parser.parseFromString(content, "text/html");
            const internalUrlMetaData = await rpc("/html_editor/link_preview_internal", {
                preview_url: urlParsed.href,
            });

            internalUrlMetaData["favicon"] = doc.querySelector("link[rel~='icon']");
            internalUrlMetaData["ogTitle"] = doc.querySelector("[property='og:title']");
            internalUrlMetaData["title"] = doc.querySelector("title");

            return internalUrlMetaData;
        })
        .catch((error) => {
            // HTTP error codes should not prevent to edit the links, so we
            // only check for proper instances of Error.
            if (error instanceof Error) {
                return Promise.reject(error);
            }
        });
    return result;
}

async function fetchAttachmentMetaData(url, ormService) {
    try {
        const urlParsed = new URL(url, window.location.origin);
        const attachementId = parseInt(urlParsed.pathname.split("/").pop());
        const result = (
            await ormService.read("ir.attachment", [attachementId], ["name", "mimetype", "type"])
        )[0];
        return result || { name: url, type: "url" };
    } catch {
        return { name: url, type: "url" };
    }
}

/**
 * @typedef { Object } LinkShared
 * @property { LinkPlugin['createLink'] } createLink
 * @property { LinkPlugin['getPathAsUrlCommand'] } getPathAsUrlCommand
 * @property { LinkPlugin['insertLink'] } insertLink
 */

/**
 * @typedef {((link: HTMLLinkElement) => boolean)[]} is_link_editable_predicates
 * @typedef {((link: HTMLLinkElement) => boolean)[]} legit_empty_link_predicates
 * @typedef {(() => boolean)[]} link_compatible_selection_predicates
 * @typedef {CSSSelector[]} immutable_link_selectors
 * @typedef {{
 *      PopoverClass: Component;
 *      isAvailable: (linkEl: HTMLLinkElement) => boolean;
 *      getProps: (props) => props;
 *  }[]} link_popovers
 * @typedef {((linkEl: HTMLAnchorElement) => void)[]} create_link_handlers
 */

export class LinkPlugin extends Plugin {
    static id = "link";
    static dependencies = [
        "dom",
        "history",
        "input",
        "selection",
        "split",
        "lineBreak",
        "overlay",
        "color",
        "baseContainer",
        "feff",
    ];
    static defaultConfig = {
        allowStripDomain: true,
    };
    // @phoenix @todo: do we want to have createLink and insertLink methods in link plugin?
    static shared = ["createLink", "insertLink", "getPathAsUrlCommand"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "openLinkTools",
                title: _t("Link"),
                description: _t("Add a link"),
                icon: "fa-link",
                run: ({ link, type } = {}) => this.openLinkTools(link, type),
                isAvailable: (selection) => {
                    const linkEl = findInSelection(selection, "a");
                    return linkEl
                        ? this.getResource("link_popovers").some((p) => p.isAvailable(linkEl))
                        : isHtmlContentSupported(selection);
                },
            },
            {
                id: "removeLinkFromSelection",
                title: _t("Remove Link"),
                description: _t("Remove Link"),
                icon: "fa-unlink",
                isAvailable: (selection) => {
                    if (!isHtmlContentSupported(selection)) {
                        return false;
                    }
                    for (const node of this.dependencies.selection.getTargetedNodes()) {
                        const linkEl = closestElement(node, "a");
                        if (
                            linkEl &&
                            !this.isLinkImmutable(linkEl) &&
                            linkEl.parentElement.isContentEditable
                        ) {
                            return true;
                        }
                    }
                },
                run: this.removeLinkFromSelection.bind(this),
            },
        ],

        toolbar_groups: [
            withSequence(40, { id: "link", namespaces: ["compact", "expanded"] }),
            withSequence(30, { id: "image_link", namespaces: ["image", "icon"] }),
        ],
        toolbar_items: [
            {
                id: "link",
                groupId: "link",
                commandId: "openLinkTools",
                isActive: isLinkActive,
                isDisabled: () => !this.isLinkAllowedOnSelection(),
            },
            {
                id: "unlink",
                groupId: "link",
                commandId: "removeLinkFromSelection",
                isDisabled: () => this.removeLinkFromSelectionIsDisabled(),
            },
            {
                id: "link",
                groupId: "image_link",
                commandId: "openLinkTools",
                isActive: isLinkActive,
                isDisabled: () => !this.isLinkAllowedOnSelection(),
            },
            {
                id: "unlink",
                groupId: "image_link",
                commandId: "removeLinkFromSelection",
                isDisabled: () => this.removeLinkFromSelectionIsDisabled(),
            },
        ],

        powerbox_categories: withSequence(50, { id: "navigation", name: _t("Navigation") }),
        powerbox_items: [
            {
                categoryId: "navigation",
                commandId: "openLinkTools",
            },
            {
                title: _t("Button"),
                description: _t("Add a button"),
                categoryId: "navigation",
                commandId: "openLinkTools",
                commandParams: { type: "primary" },
            },
        ],

        power_buttons: withSequence(10, {
            commandId: "openLinkTools",
            commandParams: { type: "primary" },
            description: _t("Add a button"),
            icon: "fa-square",
        }),

        link_popovers: [
            withSequence(50, {
                //Default option
                PopoverClass: LinkPopover,
                isAvailable: (linkEl) => !linkEl || !this.isLinkImmutable(linkEl),
                getProps: (props) => props,
            }),
        ],

        immutable_link_selectors: [
            '[data-bs-toggle="tab"]',
            '[data-bs-toggle="collapse"]',
            '[data-bs-toggle="dropdown"]',
            ".dropdown-item",
            "[data-oe-model]",
            ":has(>[data-oe-model])",
            ".o_prevent_link_editor a",
        ],
        legit_empty_link_predicates: (linkEl) => linkEl.hasAttribute("data-mimetype"),
        unsplittable_node_predicates: (node) => node.nodeName === "A",
        // When the selection fully covers a link, we consider that the link is selected.
        fully_selected_node_predicates: (node, selection) =>
            node.nodeName === "A" &&
            !node.classList.contains("btn") &&
            cleanZWChars(selection.textContent()) === cleanZWChars(node.innerText),

        /** Handlers */
        beforeinput_handlers: [
            withSequence(5, this.onBeforeInputPrepareConvertToLink.bind(this)),
            this.onBeforeInputFixFirefoxSelection.bind(this),
            withSequence(20, this.onBeforeInputConvertToLink.bind(this)),
        ],
        input_handlers: [
            this.onInputDeleteNormalizeLink.bind(this),
            this.onInputConvertToLink.bind(this),
        ],
        before_delete_handlers: this.updateCurrentLinkSyncState.bind(this),
        delete_handlers: this.onInputDeleteNormalizeLink.bind(this),
        before_paste_handlers: this.updateCurrentLinkSyncState.bind(this),
        after_paste_handlers: this.onPasteNormalizeLink.bind(this),
        selectionchange_handlers: this.handleSelectionChange.bind(this),
        clean_for_save_handlers: ({ root }) => {
            this.removeEmptyLinks(root);
            this.clearFontSizedButtonClass(root);
        },
        normalize_handlers: [
            this.normalizeLink.bind(this),
            this.updateFontSizedButtonClass.bind(this),
        ],
        system_classes: [FONT_SIZED_BUTTON_CLASS],
        after_insert_handlers: this.handleAfterInsert.bind(this),
        format_selection_handlers: this.applyFormatToLinks.bind(this),
        on_will_remove_handlers: () => this.closeLinkTools(),

        /** Overrides */
        split_element_block_overrides: this.handleSplitBlock.bind(this),
        insert_line_break_element_overrides: this.handleInsertLineBreak.bind(this),
        delete_image_overrides: this.deleteImageLink.bind(this),
        delete_backward_overrides: withSequence(15, this.handleDeleteBackward.bind(this)),
        delete_forward_overrides: withSequence(15, this.handleDeleteForward.bind(this)),
        double_click_overrides: this.doubleClickLinkOverrides.bind(this),
        triple_click_overrides: this.tripleClickButtonOverrides.bind(this),

        /** Processors */
        to_inline_code_processors: (node) => {
            this.removeEmptyLinks(node);
            for (const btn of selectElements(node, "a.btn")) {
                // Remove all attributes from the button link except "href"
                [...btn.attributes].forEach(
                    (attr) => attr.name !== "href" && btn.removeAttribute(attr.name)
                );
            }
        },
    };

    setup() {
        this.initializePopovers();
        this.currentOverlay = this.getActivePopover().overlay;
        this.addDomListener(this.editable, "click", (ev) => {
            const linkEl = ev.target.closest("a");
            if (linkEl) {
                const selection = this.dependencies.selection.getEditableSelection();
                const clickedInsideNonEditableLink =
                    !linkEl.isContentEditable &&
                    !isContentEditable(closestElement(selection.anchorNode));
                const selectionEntirelyInLink =
                    linkEl.contains(selection.anchorNode) && linkEl.contains(selection.focusNode);
                if (ev.ctrlKey || ev.metaKey) {
                    window.open(linkEl.href, "_blank");
                } else if (clickedInsideNonEditableLink && !selectionEntirelyInLink) {
                    this.dependencies.selection.setSelection({
                        anchorNode: linkEl,
                        anchorOffset: 0,
                    });
                }
                ev.preventDefault();
            }
        });
        this.addDomListener(this.editable, "pointerdown", (ev) => {
            this.isPointerDown = true;
            this.outsideLinkFeff = null;
            const clickedEl = this.document.elementFromPoint(ev.clientX, ev.clientY);
            if (!clickedEl || !isContentEditable(clickedEl)) {
                return;
            }
            let caretPosition = {};
            if (this.document.caretPositionFromPoint) {
                // Firefox API
                const pos = this.document.caretPositionFromPoint(ev.clientX, ev.clientY);
                caretPosition = pos;
            } else if (this.document.caretRangeFromPoint) {
                // Chrome / Safari API
                const range = document.caretRangeFromPoint(ev.clientX, ev.clientY);
                caretPosition.offsetNode = range?.startContainer;
                caretPosition.offset = range?.startOffset;
            }
            const link = caretPosition?.offsetNode && closestElement(caretPosition.offsetNode, "A");
            if (clickedEl.closest("a") && isZwnbsp(caretPosition.offsetNode)) {
                // This handles the case of clicking at the start of the button
                const isFirstFeff = !caretPosition.offsetNode.previousSibling;
                if (isFirstFeff && caretPosition.offset === 0) {
                    ev.preventDefault();
                    this.dependencies.selection.setSelection({
                        anchorNode: clickedEl,
                        anchorOffset: 1,
                    });
                    this.dependencies.selection.focusEditable();
                }
            } else if (!clickedEl.closest("a") && link) {
                // This handles the case of clicking outside the link that is
                // at the start/end of paragraph
                const anchorFeff =
                    nodeSize(caretPosition.offsetNode) === caretPosition.offset
                        ? link.nextSibling
                        : link.previousSibling;
                if (anchorFeff && isZwnbsp(anchorFeff)) {
                    // Don't prevent the event, as it would also prevent the
                    // native drag selection. Let the browser place the caret
                    // (inside the link) and move it outside on pointerup if
                    // nothing got selected.
                    this.outsideLinkFeff = anchorFeff;
                }
            }
        });
        const onPointerUp = () => {
            if (!this.isPointerDown) {
                return;
            }
            const selection = this.dependencies.selection.getEditableSelection();
            if (selection.isCollapsed && this.outsideLinkFeff?.isConnected) {
                this.dependencies.selection.setSelection({
                    anchorNode: this.outsideLinkFeff,
                    anchorOffset: 1,
                });
                this.dependencies.selection.focusEditable();
            }
            this.outsideLinkFeff = null;
            this.isPointerDown = false;
            // The link tools are not updated while the pointer is down.
            this.handleSelectionChange(this.dependencies.selection.getSelectionData());
        };
        // Capture, so the caret is moved outside the link before other
        // pointerup listeners update the UI from the selection.
        this.addDomListener(this.document, "pointerup", onPointerUp, { capture: true });
        this.addDomListener(this.document, "pointercancel", onPointerUp, { capture: true });
        this.addDomListener(this.editable, "auxclick", (ev) => {
            if (ev.button === 1) {
                const link = closestElement(ev.target, "a");
                if (link?.href) {
                    window.open(link.href, "_blank");
                    ev.preventDefault();
                }
            }
        });
        // link creation is added to the command service because of a shortcut conflict,
        // as ctrl+k is used for invoking the command palette
        this.unregisterLinkCommandCallback = this.services.command?.add(
            "Create link",
            () => {
                this.dependencies.selection.focusEditable();
                // To avoid a race condition between the events spawn by :
                // 1. the `focus editable` and
                // 2. the odoo `Shortcut bar` closure
                // Which can affect the link overlay opening sequence if we keep it in sync.
                // Therefore we need to wait for the next tick before triggering openLinkTools.
                setTimeout(() => this.openLinkTools());
            },
            {
                hotkey: "control+k",
                category: "shortcut_conflict",
                isAvailable: () => {
                    const selectionData = this.dependencies.selection.getSelectionData();
                    return (
                        selectionData.documentSelectionIsInEditable &&
                        isHtmlContentSupported(selectionData.editableSelection) &&
                        this.isLinkAllowedOnSelection()
                    );
                },
            }
        );

        this.getExternalMetaData = memoize(fetchExternalMetaData);
        this.getInternalMetaData = memoize(fetchInternalMetaData);
        this.getAttachmentMetadata = memoize((url) =>
            fetchAttachmentMetaData(url, this.services.orm)
        );
        this.LinkPopoverState = { editing: false };
        this.newlyInsertedLinks = new Set();
    }

    destroy() {
        this.unregisterLinkCommandCallback?.();
    }

    // -------------------------------------------------------------------------
    // Commands
    // -------------------------------------------------------------------------

    /**
     * @param {string} url
     * @param {string} label
     *
     * @return {HTMLElement} link
     */
    createLink(url, label = "") {
        const link = this.document.createElement("a");
        if (url !== undefined) {
            link.setAttribute("href", url);
        }
        for (const [param, value] of Object.entries(this.config.defaultLinkAttributes || {})) {
            link.setAttribute(param, `${value}`);
        }
        link.innerText = label;
        this.dispatchTo("create_link_handlers", link);
        return link;
    }

    /**
     * @param {string} url
     * @param {string} label
     */
    insertLink(url, label) {
        const selection = this.dependencies.selection.getEditableSelection();
        let link = closestElement(selection.anchorNode, "a");
        if (link) {
            link.setAttribute("href", url);
            link.innerText = label;
        } else {
            link = this.createLink(url, label);
            this.dependencies.dom.insert(link);
        }
        this.dependencies.history.addStep();
        const linkParent = link.parentElement;
        const linkOffset = Array.from(linkParent.childNodes).indexOf(link);
        this.dependencies.selection.setSelection(
            { anchorNode: linkParent, anchorOffset: linkOffset + 1 },
            { normalize: false }
        );
    }

    /**
     * @param {string} text
     * @param {string} url
     */
    getPathAsUrlCommand(text, url) {
        const pasteAsURLCommand = {
            title: _t("Paste as URL"),
            description: _t("Create an URL."),
            icon: "fa-link",
            run: () => {
                this.dispatchTo(
                    "before_paste_handlers",
                    this.dependencies.selection.getEditableSelection()
                );
                this.dependencies.dom.insert(this.createLink(url, text));
                this.dependencies.history.addStep();
            },
        };
        return pasteAsURLCommand;
    }

    /**
     * Apply the format on the fully selected links.
     *
     * @param {string} formatName
     * @param {Object} options
     */
    applyFormatToLinks(formatName, { applyStyle, formatProps } = {}) {
        const formatSpec = formatsSpecs[formatName];
        if (!formatSpec.addNeutralStyle) {
            return;
        }
        // Links often have styles applied to them by css which can only be
        // overriden by applying the style to the link itself. Buttons are
        // excluded as their font size only applies from inside them.
        const links = new Set();
        for (const node of this.dependencies.selection.getTargetedNodes()) {
            if (!isTextNode(node)) {
                continue;
            }
            const link = closestElement(node, "a:not(.btn)");
            // Keep only the selected text that can be edited and formatted.
            if (
                link &&
                isContentEditable(node) &&
                (this.checkPredicates("is_formattable_node_predicates", node) ?? true) &&
                !formatSpec.isFormatted(link.parentElement, formatProps) &&
                this.dependencies.selection.areNodeContentsFullySelected(link)
            ) {
                links.add(link);
            }
        }
        if (!links.size) {
            return;
        }
        const cursors = this.dependencies.selection.preserveSelection();
        for (const link of links) {
            for (const node of [link, ...descendants(link).filter(isElement)]) {
                removeFormat(node, formatSpec, cursors);
            }
            if (applyStyle && !formatSpec.isFormatted(link, formatProps)) {
                formatSpec.addStyle(link, formatProps);
            } else if (!applyStyle && formatSpec.isFormatted(link, formatProps)) {
                formatSpec.addNeutralStyle(link);
            }
        }
        cursors.restore();
    }

    isLinkAllowedOnSelection() {
        const isLinkCompatible = this.checkPredicates("link_compatible_selection_predicates");
        if (isLinkCompatible !== undefined) {
            return isLinkCompatible;
        }
        const targetedNodes = this.dependencies.selection.getTargetedNodes();
        const targetedBlocks = targetedNodes.filter(isBlock);
        const linksInSelection = targetedNodes.filter((n) => n.tagName === "A");
        return (
            linksInSelection.length < 2 &&
            // Prevent a link across sibling blocks:
            targetedBlocks.every((node) =>
                targetedNodes.every((other) => node.contains(other) || other.contains(node))
            ) &&
            targetedNodes.some(this.dependencies.selection.isNodeEditable)
        );
    }

    /**
     * open the Link popover to edit links
     *
     * @param {HTMLElement} [linkElement]
     */
    openLinkTools(linkElement, type) {
        this.currentOverlay.close();
        this.LinkPopoverState.editing = false;
        let selection = this.dependencies.selection.getEditableSelection();
        const commonAncestor = closestElement(selection.commonAncestorContainer);
        const closestLink = closestElement(commonAncestor, "A");
        const isNonEditableLink = closestLink && !closestLink.isContentEditable;
        if (!this.isLinkAllowedOnSelection() && !isNonEditableLink) {
            return this.services.notification.add(
                _t("Unable to create a link on the current selection."),
                { type: "danger" }
            );
        }
        let cursorsToRestore = this.dependencies.selection.preserveSelection();
        linkElement = linkElement || findInSelection(selection, "a");
        this.type = type;
        if (
            linkElement &&
            (!linkElement.contains(selection.anchorNode) ||
                !linkElement.contains(selection.focusNode))
        ) {
            this.extendLinkToSelection(linkElement, selection);
            linkElement = findInSelection(selection, "a");
            this.dependencies.history.addStep();
            cursorsToRestore = this.dependencies.selection.preserveSelection();
        }
        this.linkInDocument = linkElement;
        if (!linkElement) {
            // create a new link element
            linkElement = this.createLink(undefined, selection.textContent());
        }

        const selectionTextContent = cleanZWChars(selection?.textContent());
        const isImage = !!findInSelection(selection, "img, .fa");

        const applyCallback = (
            url,
            label,
            classes,
            customStyle,
            linkTarget,
            attachmentId,
            relValue
        ) => {
            if (this.linkInDocument) {
                if (url) {
                    this.linkInDocument.href = url;
                } else {
                    this.linkInDocument.removeAttribute("href");
                }
                if (relValue) {
                    this.linkInDocument.setAttribute("rel", relValue);
                } else {
                    this.linkInDocument.removeAttribute("rel");
                }
                if (linkTarget) {
                    this.linkInDocument.setAttribute("target", linkTarget);
                } else {
                    this.linkInDocument.removeAttribute("target");
                }
                if (!isImage) {
                    if (classes) {
                        this.linkInDocument.className = classes;
                    } else {
                        this.linkInDocument.removeAttribute("class");
                    }
                    if (customStyle) {
                        this.linkInDocument.setAttribute("style", customStyle);
                    } else {
                        this.linkInDocument.removeAttribute("style");
                    }
                    if (
                        this.linkInDocument.childElementCount == 0 &&
                        cleanZWChars(this.linkInDocument.innerText) !== label
                    ) {
                        this.linkInDocument.textContent = label;
                        cursorsToRestore = null;
                    }
                }
            } else if (url) {
                // prevent the link creation if the url field was empty

                // create a new link with current selection as a content
                if ((selectionTextContent && selectionTextContent === label) || isImage) {
                    const link = this.createLink(url);
                    if (relValue) {
                        link.setAttribute("rel", relValue);
                    }
                    const image = isImage && findInSelection(selection, "img");
                    const figure =
                        image?.parentElement?.matches("figure[contenteditable=false]") &&
                        image.parentElement;
                    if (figure) {
                        figure.before(link);
                        link.append(figure);
                        if (link.parentElement === this.editable) {
                            const baseContainer =
                                this.dependencies.baseContainer.createBaseContainer();
                            link.before(baseContainer);
                            baseContainer.append(link);
                        }
                    } else {
                        const content = this.dependencies.selection.extractContent(selection);
                        link.append(content);
                        link.normalize();
                        cursorsToRestore = null;
                        selection = this.dependencies.selection.getEditableSelection();
                        const anchorClosestElement = closestElement(selection.anchorNode);
                        if (commonAncestor !== anchorClosestElement) {
                            // We force the cursor after the anchorClosestElement
                            // To be sure the link is inserted in the correct place in the dom.
                            const [anchorNode, anchorOffset] = rightPos(anchorClosestElement);
                            this.dependencies.selection.setSelection(
                                { anchorNode, anchorOffset },
                                { normalize: false }
                            );
                        }
                        this.dependencies.dom.insert(link);
                    }
                    this.linkInDocument = link;
                } else if (label) {
                    const link = this.createLink(url, label);
                    if (classes) {
                        link.className = classes;
                    }
                    if (customStyle) {
                        link.setAttribute("style", customStyle);
                    }
                    if (linkTarget) {
                        link.setAttribute("target", linkTarget);
                    }
                    this.linkInDocument = link;
                    cursorsToRestore = null;
                    this.dependencies.dom.insert(link);
                }
            }
            if (attachmentId) {
                this.linkInDocument.dataset.attachmentId = attachmentId;
            }
        };

        this.restoreSavePoint = this.dependencies.history.makeSavePoint();
        const props = {
            document: this.document,
            linkElement,
            isImage: isImage,
            onApply: (...args) => {
                delete this._isNavigatingByMouse;
                applyCallback(...args);
                this.closeLinkTools(cursorsToRestore);
                this.dependencies.selection.focusEditable();
                this.dependencies.history.addStep();
            },
            onChange: applyCallback,
            onDiscard: () => {
                this.restoreSavePoint();
                if (linkElement.isConnected) {
                    this.openLinkTools(linkElement);
                } else {
                    this.linkInDocument = null;
                    this.currentOverlay.close();
                }
                this.dependencies.selection.focusEditable();
            },
            onRemove: () => {
                this.removeLinkInDocument();
                this.linkInDocument = null;
                this.currentOverlay.close();
            },
            onCopy: () => {
                this.linkInDocument = null;
                this.currentOverlay.close();
            },
            onEdit: () => {
                this.restoreSavePoint = this.dependencies.history.makeSavePoint();
            },
            getInternalMetaData: this.getInternalMetaData,
            getExternalMetaData: this.getExternalMetaData,
            getAttachmentMetadata: this.getAttachmentMetadata,
            recordInfo: this.config.getRecordInfo?.() || {},
            canEdit:
                (!this.linkInDocument ||
                    !this.linkInDocument.classList.contains("o_link_readonly")) &&
                this.linkInDocument?.isContentEditable,
            canRemove:
                this.linkInDocument &&
                this.linkInDocument.parentElement.isContentEditable &&
                !this.isUnremovable(this.linkInDocument),
            canUpload: this.config.allowFile,
            onUpload: this.config.onAttachmentChange,
            type: this.type || "",
            LinkPopoverState: this.LinkPopoverState,
            showReplaceTitleBanner: this.newlyInsertedLinks.has(linkElement),
            allowCustomStyle: this.config.allowCustomStyle,
            allowTargetBlank: this.config.allowTargetBlank,
            allowStripDomain: this.config.allowStripDomain,
        };

        const popover = this.getActivePopover(linkElement);
        if (popover) {
            this.currentOverlay = popover.overlay;
            if (
                !linkElement.href &&
                (!this.linkInDocument || this.linkInDocument?.isContentEditable)
            ) {
                this.LinkPopoverState.editing = true;
            }
            this.currentOverlay.open({ props: popover.getProps(props) });
            if (this.linkInDocument) {
                if (this.newlyInsertedLinks.has(this.linkInDocument)) {
                    this.newlyInsertedLinks.delete(this.linkInDocument);
                }
            }
        }
    }

    /**
     * close the link tool
     *
     */
    closeLinkTools(cursors = null) {
        const link = this.linkInDocument;
        this.linkInDocument = null;
        // Some unit tests fail when this.overlay.isOpen but the DOM don't contain the linkPopover yet.
        // Because of some kind of race condition between the hoot mock event and the owl renderer.
        // This is why we check for the popover in the DOM.
        if (this.currentOverlay.isOpen && document.querySelector(".o-we-linkpopover")) {
            this.currentOverlay.close();
            if (link && link.isConnected) {
                this.dependencies.selection.setSelection({
                    anchorNode: link,
                    anchorOffset: 0,
                    focusNode: link,
                    focusOffset: nodeSize(link),
                });
                const saveCustomStyle = link.getAttribute("style");
                link.removeAttribute("style");
                this.dependencies.color.removeAllColor();
                if (
                    saveCustomStyle &&
                    this.config.allowCustomStyle &&
                    link.className.includes("custom")
                ) {
                    link.setAttribute("style", saveCustomStyle);
                }
                // Remove the current link (linkInDocument) if it has no content
                if (cleanZWChars(link.textContent) === "" && !link.querySelector("img, .fa")) {
                    const [anchorNode, anchorOffset] = rightPos(link);
                    // We force the cursor after the link before removing the link
                    // to ensure we don't lose the selection position.
                    this.dependencies.selection.setSelection(
                        { anchorNode, anchorOffset },
                        { normalize: false }
                    );
                    link.remove();
                } else if (cursors) {
                    cursors.restore();
                } else {
                    this.dependencies.selection.setCursorEnd(link);
                }
            }
        }
    }

    normalizeLink(root) {
        for (const anchorEl of selectElements(root, "a")) {
            if (/btn(-[a-z0-9_-]*)custom/.test(anchorEl.className)) {
                // if the link is a customized button, we don't want to change the color
                continue;
            }
            const { color } = anchorEl.style;
            const childNodes = [...anchorEl.childNodes];
            // For each anchor element, if it has an inline color style,
            // (converted from an external style), remove it from the anchor,
            // create a font tag inside it, and move the color to the font tag.
            // This ensures the color is applied to the font element instead of
            // the anchor element itself.
            if (color && childNodes.length && childNodes.every(isPhrasingContent)) {
                anchorEl.style.removeProperty("color");
                const font = selectElements(anchorEl, "font").next().value;
                if (font && cleanZWChars(anchorEl.textContent) === font.textContent) {
                    continue;
                }
                const newFont = this.document.createElement("font");
                newFont.append(...childNodes);
                anchorEl.appendChild(newFont);
                this.dependencies.color.colorElement(newFont, color, "color");
            }

            // When a link contains unsupported element (like an iframe or a link),
            // we remove the link. Cases can happen when a image link is replaced
            // by a document or a video
            const hasUnsupportedMedia = anchorEl.querySelector("a, iframe");
            if (hasUnsupportedMedia) {
                this.removeLinkInDocument(anchorEl);
            }
        }
    }

    handleSelectionChange(selectionData) {
        if (this.isPointerDown) {
            // The selection may still change until the pointer is released.
            return;
        }
        const selection = selectionData.editableSelection;
        const anchorNode = this.document.getSelection()?.anchorNode;
        const isSelectionInProtected =
            this.document.getSelection()?.isCollapsed &&
            (isProtecting(anchorNode) || isProtected(anchorNode));
        if (!selectionData.currentSelectionIsInEditable || isSelectionInProtected) {
            const popoverEl = document.querySelector(".o-we-linkpopover");
            const anchorNode = document.getSelection()?.anchorNode;
            if (
                (popoverEl && !selectionData.documentSelection) ||
                (anchorNode && isElement(anchorNode) && anchorNode.closest(".o-we-linkpopover"))
            ) {
                return;
            }
            this.linkInDocument = null;
            this.closeLinkTools();
        } else if (!selection.isCollapsed) {
            // Open the link tool only if we have an image selected and the selection
            // is fully contained in the image parent link.
            const imageNode = findInSelection(selection, "img, .fa");
            const parentElement = imageNode?.parentElement;
            const linkContainingImage = imageNode && closestElement(imageNode, "a");
            if (
                linkContainingImage &&
                this.isLinkAllowedOnSelection() &&
                parentElement.contains(selection.anchorNode) &&
                parentElement.contains(selection.focusNode)
            ) {
                this.openLinkTools(linkContainingImage);
            } else {
                this.linkInDocument = null;
                this.closeLinkTools();
            }
        } else {
            const closestLinkElement = closestElement(selection.anchorNode, "A");
            const isLinkEditable = this.getResource("is_link_editable_predicates").some((p) =>
                p(closestLinkElement)
            );
            if (closestLinkElement) {
                if (closestLinkElement !== this.linkInDocument || !this.currentOverlay.isOpen) {
                    this.openLinkTools(closestLinkElement);
                }
            } else if (isLinkEditable) {
                this.openLinkTools(closestLinkElement);
            } else {
                this.linkInDocument = null;
                this.closeLinkTools();
            }
        }
    }

    /**
     * extend the given link element to include all content from the given selection
     *
     * @param {HTMLLinkElement} linkElement
     * @return {boolean}
     */
    extendLinkToSelection(linkElement) {
        this.dependencies.split.splitSelection();
        const selectedNodes = this.dependencies.selection.getTargetedNodes();
        let before = linkElement.previousSibling;
        while (before !== null && selectedNodes.includes(before)) {
            linkElement.insertBefore(before, linkElement.firstChild);
            before = linkElement.previousSibling;
        }
        let after = linkElement.nextSibling;
        while (after && selectedNodes.includes(after)) {
            linkElement.appendChild(after);
            after = linkElement.nextSibling;
        }
        this.dependencies.selection.setCursorEnd(linkElement);
    }

    isUnremovable(linkEl) {
        return this.getResource("unremovable_node_predicates").some((p) => p(linkEl));
    }

    /**
     * Remove the link from the collapsed selection
     */
    removeLinkInDocument(link = this.linkInDocument) {
        if (!link.parentElement.isContentEditable || this.isUnremovable(link)) {
            return;
        }
        const cursors = this.dependencies.selection.preserveSelection();
        if (link && link.isContentEditable && link.parentElement.isContentEditable) {
            cursors.update(callbacksForCursorUpdate.unwrap(link));
            unwrapContents(link);
        }
        cursors.restore();
        this.linkInDocument = null;
        this.dependencies.selection.focusEditable();
        this.dependencies.history.addStep();
    }

    removeLinkFromSelectionIsDisabled(selection) {
        for (const node of this.dependencies.selection.getTargetedNodes()) {
            const linkEl = closestElement(node, "a");
            if (linkEl && !this.isLinkImmutable(linkEl) && !this.isUnremovable(linkEl)) {
                return false;
            }
        }
        return true;
    }
    removeLinkFromSelection() {
        const selection = this.dependencies.split.splitSelection();

        // If not, unlink only the part(s) of the link(s) that are selected:
        // `<a>a[b</a>c<a>d</a>e<a>f]g</a>` => `<a>a</a>[bcdef]<a>g</a>`.
        let { anchorNode, focusNode, anchorOffset, focusOffset } = selection;
        const direction = selection.direction;
        // Split the links around the selection.
        let [startLink, endLink] = [
            closestElement(anchorNode, "a"),
            closestElement(focusNode, "a"),
        ];
        let cursors;
        if (startLink) {
            // If a FEFF character is present as anchorNode or focusNode,
            // restoring the selection later may throw an error. Therefore,
            // FEFF characters should be cleaned before splitting the link.
            cursors = this.dependencies.selection.preserveSelection();
            this.dependencies.feff.removeFeffs(startLink, cursors);
            cursors.restore();
        }
        if (endLink && startLink !== endLink) {
            cursors = this.dependencies.selection.preserveSelection();
            this.dependencies.feff.removeFeffs(endLink, cursors);
            cursors.restore();
        }
        ({ anchorNode, focusNode, anchorOffset, focusOffset } =
            this.dependencies.selection.getEditableSelection());
        cursors = this.dependencies.selection.preserveSelection();
        // to remove link from selected images
        let targetedNodes = this.dependencies.selection.getTargetedNodes();
        const selectedImageNodes = targetedNodes.filter((node) => node.tagName === "IMG");
        if (selectedImageNodes.length && startLink && endLink && startLink === endLink) {
            for (const imageNode of selectedImageNodes) {
                let imageLink;
                const figure = closestElement(imageNode, "figure");
                if (direction === DIRECTIONS.RIGHT) {
                    imageLink = this.dependencies.split.splitAroundUntil(
                        figure || imageNode,
                        endLink
                    );
                } else {
                    imageLink = this.dependencies.split.splitAroundUntil(
                        figure || imageNode,
                        startLink
                    );
                }
                cursors.update(callbacksForCursorUpdate.unwrap(imageLink));
                unwrapContents(imageLink);
                if (figure && figure.parentElement !== this.editable) {
                    // Remove the base container parent if there is one. Figure
                    // is a block so it's not needed.
                    unwrapContents(figure.parentElement);
                }
                // update the links at the selection
                [startLink, endLink] = [
                    closestElement(anchorNode, "a"),
                    closestElement(focusNode, "a"),
                ];
            }
            cursors.restore();
            // when only unlink an inline image, add step after the unwrapping
            if (
                selectedImageNodes.length === 1 &&
                selectedImageNodes.length === targetedNodes.length
            ) {
                this.dependencies.history.addStep();
                return;
            }
        }
        const startBlock = closestBlock(startLink);
        const endBlock = closestBlock(endLink);
        if (
            startLink &&
            startLink.isConnected &&
            startLink.parentElement.isContentEditable &&
            !this.isUnremovable(startLink)
        ) {
            anchorNode = this.dependencies.split.splitAroundUntil(anchorNode, startLink);
            anchorOffset = direction === DIRECTIONS.RIGHT ? 0 : nodeSize(anchorNode);
            this.dependencies.selection.setSelection(
                { anchorNode, anchorOffset, focusNode, focusOffset },
                { normalize: true }
            );
        }
        // Only split the end link if it was not already done above.
        if (
            endLink &&
            endLink.isConnected &&
            endLink.parentElement.isContentEditable &&
            !this.isUnremovable(endLink)
        ) {
            focusNode = this.dependencies.split.splitAroundUntil(
                focusNode,
                closestElement(focusNode, "a")
            );
            focusOffset = direction === DIRECTIONS.RIGHT ? nodeSize(focusNode) : 0;
            this.dependencies.selection.setSelection(
                { anchorNode, anchorOffset, focusNode, focusOffset },
                { normalize: true }
            );
        }
        targetedNodes = this.dependencies.selection.getTargetedNodes();
        const links = new Set(
            targetedNodes
                .map((node) => closestElement(node, "a"))
                .filter(
                    (a) =>
                        a &&
                        a.isContentEditable &&
                        a.parentElement.isContentEditable &&
                        !this.isUnremovable(a)
                )
        );
        if (links.size) {
            for (const link of links) {
                const styleClasses = [...link.classList].filter(
                    (c) => !c.startsWith("btn") && !this.getResource("system_classes").includes(c)
                );
                const hasStyle = styleClasses.length || link.style.length;
                if (hasStyle && isVisible(link)) {
                    const span = this.document.createElement("span");
                    link.after(span);
                    cursors.update(callbacksForCursorUpdate.after(link, span));
                    span.append(link);
                    cursors.update(callbacksForCursorUpdate.append(span, link));
                    span.classList.add(...styleClasses);
                    if (link.style.length) {
                        span.style.cssText = link.style.cssText;
                    }
                }
                cursors.update(callbacksForCursorUpdate.unwrap(link));
                unwrapContents(link);
            }
            cursors.restore();
        }
        if (startBlock) {
            // Remove empty links splitted by `splitAroundUntil` due to
            // adjacent invisible text nodes.
            this.removeEmptyLinks(startBlock);
        }
        if (endBlock && endBlock !== startBlock) {
            this.removeEmptyLinks(endBlock);
        }
        this.dependencies.history.addStep();
    }

    updateFontSizedButtonClass(root) {
        const buttons = [...selectElements(root, ".btn")];
        const parentButton = closestElement(root, ".btn");
        if (parentButton && parentButton !== root) {
            buttons.push(parentButton);
        }
        for (const button of buttons) {
            if (button.querySelector(FONT_SIZED_SPAN_SELECTOR)) {
                button.classList.add(FONT_SIZED_BUTTON_CLASS);
            } else if (button.classList.contains(FONT_SIZED_BUTTON_CLASS)) {
                removeClass(button, FONT_SIZED_BUTTON_CLASS);
            }
        }
    }

    clearFontSizedButtonClass(root) {
        for (const button of selectElements(root, `.${FONT_SIZED_BUTTON_CLASS}`)) {
            removeClass(button, FONT_SIZED_BUTTON_CLASS);
        }
    }

    removeEmptyLinks(root) {
        const remove = (node) => {
            for (const child of node.childNodes) {
                remove(child);
            }
            if (!this.isUnremovable(node)) {
                node.before(...node.childNodes);
                node.remove();
            }
        };
        // @todo: preserve spaces
        for (const link of root.querySelectorAll("a")) {
            if (
                [...link.childNodes].some(isVisible) ||
                !link.parentElement.isContentEditable ||
                this.isUnremovable(link) ||
                this.getResource("legit_empty_link_predicates").some((p) => p(link))
            ) {
                continue;
            }
            remove(link);
        }
    }

    updateCurrentLinkSyncState() {
        const { anchorNode } = this.dependencies.selection.getEditableSelection();
        const linkEl = closestElement(anchorNode, "a");
        if (linkEl && linkEl.isContentEditable) {
            const label = linkEl.innerText;
            const url = deduceURLfromText(label, linkEl);
            const href = linkEl.getAttribute("href");
            if (
                url &&
                (url === href || url + "/" === href || url === deduceURLfromText(href, linkEl))
            ) {
                this.isCurrentLinkInSync = true;
            }
        }
    }

    onBeforeInputPrepareConvertToLink(ev) {
        if (
            ev.inputType === "insertParagraph" ||
            ev.inputType === "insertLineBreak" ||
            (ev.inputType === "insertText" && ev.data === " ")
        ) {
            this.convertToLink = this.prepareConvertToLink();
            if (this.convertToLink && ev.inputType === "insertText" && isBrowserSafari()) {
                // The splitText calls in prepareConvertToLink leave Safari's
                // native selection anchored on an empty text node, so letting
                // the browser insert the space would put it in the wrong node
                // and leave the selection with an out-of-range offset
                // (IndexSizeError). Instead, take over: cancel the native
                // insertion and perform the conversion, the space insertion
                // and the selection placement ourselves.
                ev.preventDefault();
                // prepareConvertToLink left the selection collapsed on the
                // text node following the future link.
                const { anchorNode } = this.dependencies.selection.getEditableSelection();
                // Use a non-breaking space: a regular space at the end of a
                // block would be collapsed by the HTML whitespace rules.
                anchorNode.textContent = "\u00a0" + anchorNode.textContent;
                this.dependencies.selection.setSelection({
                    anchorNode,
                    anchorOffset: 1,
                });
                // Two steps, so that undo reverts the link conversion but
                // keeps the typed space, as with the native insertion.
                this.dependencies.history.addStep();
                this.convertToLink();
                this.dependencies.history.addStep();
                delete this.convertToLink;
            }
        }
    }

    onBeforeInputFixFirefoxSelection(ev) {
        // Firefox: avoid corrupted selection inside link.
        const selection = this.document.getSelection();
        if (
            ev.inputType === "insertText" &&
            selection.isCollapsed &&
            selection.anchorNode.nodeType === Node.TEXT_NODE &&
            selection.anchorNode.parentElement.tagName === "A"
        ) {
            // Reset hidden internal selection state.
            const offset = selection.anchorOffset;
            selection.collapse(selection.anchorNode, 0);
            selection.collapse(selection.anchorNode, offset);
        }
        this.updateCurrentLinkSyncState();
    }

    onBeforeInputConvertToLink(ev) {
        if (this.convertToLink) {
            if (ev.inputType === "insertParagraph" || ev.inputType === "insertLineBreak") {
                this.convertToLink();
                this.dependencies.history.addStep();
                delete this.convertToLink;
            }
        }
    }

    onInputConvertToLink(ev) {
        if (this.convertToLink) {
            if (ev.inputType === "insertText" && ev.data === " ") {
                this.convertToLink();
                this.dependencies.history.addStep();
                delete this.convertToLink;
            }
        }
    }

    onInputDeleteNormalizeLink() {
        const { anchorNode } = this.dependencies.selection.getEditableSelection();
        const linkEl = closestElement(anchorNode, "a");
        if (linkEl && linkEl.isContentEditable) {
            const label = linkEl.innerText;
            const url = deduceURLfromText(label, linkEl);
            if (url && this.isCurrentLinkInSync) {
                linkEl.setAttribute("href", url);
                this.isCurrentLinkInSync = false;
                if (this.currentOverlay.isOpen) {
                    this.currentOverlay.close();
                }
            }
        }
    }
    onPasteNormalizeLink() {
        this.updateCurrentLinkSyncState();
        this.onInputDeleteNormalizeLink();
    }

    deleteImageLink(imageToDelete) {
        if (
            imageToDelete.parentElement.tagName === "A" &&
            !this.isUnremovable(imageToDelete.parentElement) &&
            imageToDelete.parentElement.parentElement.isContentEditable
        ) {
            // If the link is empty after removing the image, remove it.
            const cursors = this.dependencies.selection.preserveSelection();
            cursors.update(callbacksForCursorUpdate.remove(imageToDelete));
            imageToDelete.remove();
            this.closeLinkTools(cursors);
            this.dependencies.history.addStep();
            return true;
        }
        return false;
    }

    /**
     * Inserts a link in the editor. Called after pressing space or (shif +) enter.
     * Performs a regex check to determine if the url has correct syntax.
     * TODO Delete in master: kept for stable
     */
    handleAutomaticLinkInsertion() {
        const convertToLink = this.prepareConvertToLink();
        if (convertToLink) {
            return convertToLink();
        }
    }

    /**
     * If a link must be inserted after pressing space or (shift +) enter,
     * returns information that will be needed to insert the link.
     * Performs a regex check to determine if the url has correct syntax.
     *
     * @returns {Function} that performs the link conversion
     */
    prepareConvertToLink() {
        let selection = this.dependencies.selection.getEditableSelection();
        if (
            isHtmlContentSupported(selection) &&
            !closestElement(selection.anchorNode, "a") &&
            selection.anchorNode.nodeType === Node.TEXT_NODE
        ) {
            // In Safari, changing the DOM or the selection during beforeinput
            // cancels the native insertion: only touch them if there is a URL.
            const textBeforeCaret =
                getAdjacentPreviousSiblings(selection.anchorNode, isTextNode)
                    .reverse()
                    .map((node) => node.textContent)
                    .join("") + selection.anchorNode.textContent.slice(0, selection.anchorOffset);
            const potentialUrl = textBeforeCaret.split(/\s/).pop();
            // In case of multiple matches, only the last one will be converted.
            const match = [
                ...potentialUrl.matchAll(new RegExp(URL_REGEX.source, URL_REGEX.flags + "g")),
            ].pop();

            if (match) {
                // Merge adjacent text nodes.
                const cursor = this.dependencies.selection.preserveSelection();
                mergeAdjacentTextNodes(selection.anchorNode.parentNode, cursor);
                cursor.restore();
                selection = this.dependencies.selection.getEditableSelection();
                const nodeForSelectionRestore = selection.anchorNode.splitText(
                    selection.anchorOffset
                );
                let url;
                if (!EMAIL_REGEX.test(match[0])) {
                    url = match[2] ? match[0] : "https://" + match[0];
                } else {
                    url = "mailto:" + match[0];
                }

                const startOffset = selection.anchorOffset - potentialUrl.length + match.index;
                const text = selection.anchorNode.textContent.slice(
                    startOffset,
                    startOffset + match[0].length
                );
                // split the text node and replace the url text with the link
                const textNodeToReplace = selection.anchorNode.splitText(startOffset);
                textNodeToReplace.splitText(match[0].length);
                // The splitText calls above leave Safari's native selection
                // anchored on an empty text node with stale offsets. Anything
                // reading the selection afterwards (e.g. splitBlock when
                // converting through Enter) would then throw an
                // IndexSizeError. Re-anchor the selection at the caret
                // position, right after the future link.
                this.dependencies.selection.setSelection(
                    { anchorNode: nodeForSelectionRestore, anchorOffset: 0 },
                    { normalize: false }
                );
                const link = this.createLink(url, text);
                return () => {
                    textNodeToReplace.splitText(match[0].length); // this will keep the space (that will have been added in the meantime)
                    textNodeToReplace.parentNode.replaceChild(link, textNodeToReplace);
                    if (link.getAttribute("href") === link.textContent) {
                        this.newlyInsertedLinks.add(link);
                    }
                    // TODO Remove in master: kept for stable
                    return nodeForSelectionRestore;
                };
            }
        }
    }

    /**
     * Special behavior for links: do not break the link at its edges, but
     * rather before/after it.
     *
     * @param {Object} params
     * @param {Element} params.targetNode
     * @param {number} params.targetOffset
     * @param {Element} params.blockToSplit
     */
    handleSplitBlock(params) {
        return this.handleEnterAtEdgeOfLink(params, this.dependencies.split.splitElementBlock);
    }

    /**
     * Special behavior for links: do not add a line break at its edges, but
     * rather outside it.
     *
     * @param {Object} params
     * @param {Element} params.targetNode
     * @param {number} params.targetOffset
     */
    handleInsertLineBreak(params) {
        return this.handleEnterAtEdgeOfLink(
            params,
            this.dependencies.lineBreak.insertLineBreakElement
        );
    }

    /**
     * @param {Object} params
     * @param {Element} params.targetNode
     * @param {number} params.targetOffset
     * @param {Element} [params.blockToSplit]
     * @param {Function} splitOrLineBreakCallback
     */
    handleEnterAtEdgeOfLink(params, splitOrLineBreakCallback) {
        // @todo: handle target Node being a descendent of a link (iterate over
        // leaves inside the link, rather than childNodes)
        let { targetNode, targetOffset, blockToSplit } = params;
        if (targetNode.tagName !== "A") {
            return;
        }
        const edge = isPositionAtEdgeofLink(targetNode, targetOffset);
        if (!edge) {
            return;
        }
        [targetNode, targetOffset] = edge === "start" ? leftPos(targetNode) : rightPos(targetNode);
        blockToSplit = targetNode;
        splitOrLineBreakCallback({ ...params, targetNode, targetOffset, blockToSplit });
        return true;
    }

    handleDeleteBackward({ startContainer, startOffset, endContainer, endOffset }) {
        // Detect if selection is around FEFF after the end edge of a button.
        if (startContainer !== endContainer || startOffset !== 0 || endOffset !== 1) {
            return;
        }
        if (startContainer.nodeType !== Node.TEXT_NODE || startContainer.textContent != "\uFEFF") {
            return;
        }
        const previousSibling = startContainer.previousSibling;
        // We must ensure that previous sibling is an element node before
        // calling `matches` (text nodes do not implement this method).
        if (previousSibling?.nodeType !== Node.ELEMENT_NODE || !previousSibling.matches("a.btn")) {
            return;
        }
        // Move before inner FEFF of the button.
        this.dependencies.selection.setSelection({
            anchorNode: startContainer.previousSibling,
            anchorOffset: startContainer.previousSibling.childNodes.length - 1,
        });
        return true;
    }

    handleDeleteForward({ startContainer, startOffset }) {
        if (
            startContainer?.nextSibling?.textContent !== "\uFEFF" ||
            nodeSize(startContainer) !== startOffset
        ) {
            return;
        }
        const feff = startContainer.nextSibling;
        if (!feff.nextSibling || feff.nextSibling.nodeName !== "A") {
            return;
        }
        const link = feff.nextSibling;
        if (!link?.matches(".btn")) {
            return;
        }
        this.dependencies.selection.setSelection({
            anchorNode: link.firstChild,
            anchorOffset: 1,
        });
        return true;
    }

    handleAfterInsert(insertedNodes) {
        for (const node of insertedNodes) {
            if (node.nodeType === Node.ELEMENT_NODE) {
                for (const link of selectElements(node, "A")) {
                    if (link.getAttribute("href") === link.textContent && !this.isImage) {
                        this.newlyInsertedLinks.add(link);
                    }
                }
            }
        }
    }

    initializePopovers() {
        this.overlays = [];
        this.getResource("link_popovers").map((link_popover) => {
            this.overlays.push({
                overlay: this.dependencies.overlay.createOverlay(
                    link_popover.PopoverClass,
                    {
                        closeOnPointerdown: true,
                    },
                    {
                        sequence: 50,
                    }
                ),
                isAvailable: link_popover.isAvailable,
                getProps: (...args) => ({
                    ...link_popover.getProps(...args),
                    publicAttachments: this.config.publicAttachments,
                }),
            });
        });
    }

    getActivePopover(linkElement) {
        return this.overlays.find((overlay) => overlay.isAvailable(linkElement));
    }

    isLinkImmutable(linkEl) {
        return this.getResource("immutable_link_selectors").some((s) => linkEl.matches(s));
    }

    doubleClickLinkOverrides(ev) {
        const clickedLink = closestElement(ev.target, "a");
        // If we double click on a link, limit the selection inside the link
        if (clickedLink) {
            // mimic the double click behavior of browsers
            this.dependencies.selection.modifySelection("extend", "backward", "word");
            this.document.getSelection().collapseToStart();
            this.dependencies.selection.modifySelection("extend", "forward", "word");

            const { anchorNode, focusNode, anchorOffset, focusOffset } =
                this.dependencies.selection.getEditableSelection();

            // We reset the word selection of double click to be inside the current clicked link
            // when it spreads over different links. Because it's a word selection, we need to keep
            // the correct offsets when resetting.
            if (clickedLink.contains(anchorNode) && !clickedLink.contains(focusNode)) {
                this.dependencies.selection.setSelection({
                    anchorNode,
                    anchorOffset,
                    focusNode: clickedLink,
                    focusOffset: nodeSize(clickedLink) - 1, // -1 to avoid the FEFF char
                });
            } else if (!clickedLink.contains(anchorNode) && clickedLink.contains(focusNode)) {
                this.dependencies.selection.setSelection({
                    anchorNode: clickedLink,
                    anchorOffset: 1, // 1 to avoid the FEFF char
                    focusNode,
                    focusOffset,
                });
            } else if (!clickedLink.contains(anchorNode) && !clickedLink.contains(focusNode)) {
                this.dependencies.selection.setSelection({
                    anchorNode: clickedLink,
                    anchorOffset: 1, // 1 to avoid the FEFF char
                    focusNode: clickedLink,
                    focusOffset: nodeSize(clickedLink) - 1, // -1 to avoid the FEFF char
                });
            } else {
                this.dependencies.selection.setSelection({
                    anchorNode,
                    anchorOffset,
                    focusNode,
                    focusOffset,
                });
            }

            return true;
        }
    }

    tripleClickButtonOverrides(ev) {
        const selection = this.dependencies.selection.getEditableSelection();
        const buttonElement = isBrowserFirefox()
            ? findInSelection(selection, "a.btn")
            : closestElement(selection.anchorNode, "a.btn");
        if (buttonElement) {
            this.dependencies.selection.setSelection({
                anchorNode: buttonElement,
                anchorOffset: 0,
                focusNode: buttonElement,
                focusOffset: nodeSize(buttonElement),
            });
            ev.preventDefault();
            return true;
        }
    }
}
