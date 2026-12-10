import { Plugin } from "@html_editor/plugin";
import { isBlock } from "@html_editor/utils/blocks";
import { closestElement, selectElements } from "@html_editor/utils/dom_traversal";
import { removeClass } from "@html_editor/utils/dom";
import { isProtected, isProtecting } from "@html_editor/utils/dom_info";

/*
    This plugin solves selection issues around links (allowing the cursor at the
    inner and outer edges of links).

    Every link receives 4 zero-width non-breaking spaces (unicode FEFF
    characters, hereafter referred to as ZWNBSP):
    - one before the link
    - one before the first leaf of the link
    - one after the last leaf of the link
    - one after the link
    like so: `//ZWNBSP//<a>//ZWNBSP//label//ZWNBSP//</a>//ZWNBSP`.
    The inner ones go inside the formats of the label, like so:
    `<a><s>//ZWNBSP//label//ZWNBSP//</s></a>`, so that text typed at the inner
    edges of the link keeps them.

    A visual indication ( `o_link_in_selection` class) is added to a link when
    the selection is contained within it.

    This is not applied in the following cases:

    - in a navbar (since its links are managed via the snippets system, not
    via pure edition) and, similarly, in .nav-link links
    - in links that have content more complex than simple text
    - on non-editable links or links that are not within the editable area
 */

/**
 * @typedef {((link: HTMLLinkElement) => boolean | void)[]} is_link_eligible_for_visual_indication_predicates
 */

export class LinkSelectionPlugin extends Plugin {
    static id = "linkSelection";
    static dependencies = ["selection", "feff", "properties"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        /** Handlers */
        on_selectionchange_handlers: this.resetLinkInSelection.bind(this),

        /** Processors */
        clean_for_save_processors: (root) => this.clearLinkInSelectionClass(root),
        normalize_processors: (root) => {
            this.resetLinkInSelection();
            // Normalize the whole link holding the root, as its inner FEFFs can
            // be outside the root.
            return closestElement(root, "a") || root;
        },

        /** Providers */
        feff_providers: this.addFeffsToLinks.bind(this),

        /** Predicates */
        is_feff_legit_predicates: (node) => {
            const link = closestElement(node, "a");
            if (
                link?.classList.contains("o_link_in_selection") &&
                (node === this.dependencies.feff.getDeepestFeffContainer(link, 0).firstChild ||
                    node === this.dependencies.feff.getDeepestFeffContainer(link, -1).lastChild)
            ) {
                // The inner FEFFs of the focused link are legit where its
                // provider puts them, so that an emptied link is not removed
                // with the cursor.
                return true;
            } else if (
                link &&
                this.isLinkEligibleForZwnbsp(link) &&
                node.previousSibling?.nodeName !== "BR"
            ) {
                // In a link, only the FEFFs of its provider and the ones
                // following a line break are legit.
                return false;
            }
        },

        /** Properties */
        properties: {
            predicate: (link) =>
                selectElements(link, "*").some((el) => el.nodeName === "IMG" || isBlock(el)),
            feff: false,
        },

        system_classes: ["o_link_in_selection"],
    };

    setup() {
        this.addDomListener(this.editable, "pointerdown", () => {
            this.isPointerDown = true;
        });
        const onPointerUp = () => {
            if (this.isPointerDown) {
                this.isPointerDown = false;
                this.resetLinkInSelection();
            }
        };
        this.addDomListener(this.document, "pointerup", onPointerUp);
        this.addDomListener(this.document, "pointercancel", onPointerUp);
    }

    addFeffsToLinks(root, cursors) {
        // The inner FEFFs of the link holding the root can be in the root.
        return selectElements(closestElement(root, "a") || root, "a")
            .filter(this.isLinkEligibleForZwnbsp.bind(this))
            .flatMap((link) => this.dependencies.feff.surroundWithFeffs(link, cursors));
    }

    isLinkEligibleForZwnbsp(link) {
        const { anchorNode, focusNode } = this.dependencies.selection.getEditableSelection();
        // we can't rely on `o_link_in_selection` class because it can be
        // added to siblings while splitting link element.
        const isLinkSelected = link.contains(anchorNode) || link.contains(focusNode);
        const linkHasContentOrSelected =
            isLinkSelected || link.textContent.replaceAll("\ufeff", "");
        return (
            link.isConnected &&
            linkHasContentOrSelected &&
            link.isContentEditable &&
            link.parentElement.isContentEditable &&
            this.editable.contains(link) &&
            !isProtected(link) &&
            !isProtecting(link) &&
            this.dependencies.properties.get(link, "feff", true)
        );
    }

    isLinkEligibleForVisualIndication(link) {
        return (
            this.isLinkEligibleForZwnbsp(link) &&
            (this.checkPredicates("is_link_eligible_for_visual_indication_predicates", link) ??
                true)
        );
    }

    /**
     * Apply the o_link_in_selection class if the selection is in a single link,
     * remove it otherwise.
     *
     * @param {SelectionData} [selectionData]
     */
    resetLinkInSelection(selectionData = this.dependencies.selection.getSelectionData()) {
        if (this.isPointerDown) {
            // The selection may still change until the pointer is released.
            return;
        }
        this.clearLinkInSelectionClass(this.editable);

        const { anchorNode, focusNode } = selectionData.editableSelection;
        const [anchorLink, focusLink] = [anchorNode, focusNode].map((node) =>
            closestElement(node, "a")
        );
        const singleLinkInSelection = anchorLink === focusLink && anchorLink;

        if (
            singleLinkInSelection &&
            this.isLinkEligibleForVisualIndication(singleLinkInSelection) &&
            this.document.activeElement === this.editable
        ) {
            singleLinkInSelection.classList.add("o_link_in_selection");
        }
    }

    clearLinkInSelectionClass(root) {
        for (const link of selectElements(root, ".o_link_in_selection")) {
            removeClass(link, "o_link_in_selection");
        }
        return root;
    }
}
