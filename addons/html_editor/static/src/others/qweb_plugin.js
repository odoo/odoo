import { Plugin } from "@html_editor/plugin";
import { closestElement, descendants, selectElements } from "@html_editor/utils/dom_traversal";
import { childNodeIndex, leftPos, rightPos } from "@html_editor/utils/position";
import { QWebPicker } from "./qweb_picker";
import { QWEB_STYLE_ATTRS, isElement } from "@html_editor/utils/dom_info";
import { withSequence } from "@html_editor/utils/resource";

const isUnsplittableQWebElement = (node) =>
    isElement(node) &&
    (node.tagName === "T" ||
        [
            "t-field",
            "t-if",
            "t-elif",
            "t-else",
            "t-foreach",
            "t-value",
            "t-esc",
            "t-out",
            "t-raw",
        ].some((attr) => node.hasAttribute(attr)));

const QWEB_DATA_ATTRIBUTES = [
    "data-oe-t-group",
    "data-oe-t-inline",
    "data-oe-t-selectable",
    "data-oe-t-group-active",
];
const dataAttributesSelector = QWEB_DATA_ATTRIBUTES.map((attr) => `[${attr}]`).join(", ");

// Selector for QWeb-specific attributes
const PROTECTED_QWEB_SELECTOR = "[t-esc], [t-raw], [t-out], [t-field]";

export const isUnremovableQWebElement = (node) =>
    node.getAttribute?.("t-set") || node.getAttribute?.("t-call");

export class QWebPlugin extends Plugin {
    static id = "qweb";
    static dependencies = ["color", "overlay", "protectedNode", "selection"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        /** Handlers */
        on_selectionchange_handlers: withSequence(8, this.onSelectionChange.bind(this)),

        /** Overrides */
        apply_color_overrides: this.applyColorToFieldNodes.bind(this),

        /** Processors */
        clean_for_save_processors: (root) => {
            this.clearDataAttributes(root);
            for (const element of root.querySelectorAll(PROTECTED_QWEB_SELECTOR)) {
                element.removeAttribute("contenteditable");
                delete element.dataset.oeProtected;
            }
            return root;
        },
        normalize_processors: withSequence(0, this.normalize.bind(this)),
        clipboard_content_processors: this.clearDataAttributes.bind(this),

        /** Predicates */
        is_node_removable_predicates: (node) => {
            if (isUnremovableQWebElement(node)) {
                return false;
            }
        },
        is_node_splittable_predicates: (node) => {
            if (isUnsplittableQWebElement(node)) {
                return false;
            }
        },
        is_empty_link_legit_predicates: (linkEl) => {
            if (linkEl.getAttributeNames().some((name) => name.startsWith("t-"))) {
                return true;
            }
        },
        is_formattable_node_predicates: (node) => {
            if (node.matches?.(PROTECTED_QWEB_SELECTOR)) {
                return true;
            }
        },
<<<<<<< 9e3f5ee3ea8d789b9e2e291418deeb71cfbbcb70
        can_format_content_predicates: (selection) => {
            const targetedNodes = new Set(
                this.dependencies.selection.getTargetedNodes().map((n) => closestElement(n))
            );
            if (
                QWEB_STYLE_ATTRS.some((att) =>
                    [...targetedNodes].some((node) => node.hasAttribute(att))
                )
            ) {
                return false;
            }
            const { anchorNode, focusNode } = selection;
            if (anchorNode === focusNode && closestElement(anchorNode, PROTECTED_QWEB_SELECTOR)) {
                return true;
            }
        },

        /** Providers */
        color_target_providers: (node) => closestElement(node, PROTECTED_QWEB_SELECTOR),
        formattable_node_providers: (node) => closestElement(node, PROTECTED_QWEB_SELECTOR),

        system_attributes: QWEB_DATA_ATTRIBUTES,
||||||| e60bd112d09b68d11ea61678a3150dc5bcb120ee
=======
        targeted_nodes_processors: this.expandQWebBranchGroups.bind(this),
        is_node_fully_selected_predicates: (node, selection, range) => {
            if (this.isQWebBranchGroupSelected(node, range)) {
                return true;
            }
        },
>>>>>>> effe47c1fd247937c6762f781f96ab9a80c8e93e
    };

    setup() {
        this.editable.classList.add("odoo-editor-qweb");
        this.picker = this.dependencies.overlay.createOverlay(QWebPicker, {
            positionOptions: { position: "top-start" },
        });
        this.addDomListener(this.editable, "click", this.onClick);
        this.groupIndex = 0;
    }

    applyColorToFieldNodes(color, mode, coloredNodes) {
        const fieldNodes = new Set(
            this.dependencies.selection
                .getTargetedNodes()
                .map((n) => closestElement(n, PROTECTED_QWEB_SELECTOR))
                .filter(Boolean)
        );
        for (const fieldNode of fieldNodes) {
            this.dependencies.color.colorElement(fieldNode, color, mode);
            [fieldNode, ...descendants(fieldNode)].forEach((n) => coloredNodes.add(n));
        }
    }

<<<<<<< 9e3f5ee3ea8d789b9e2e291418deeb71cfbbcb70
||||||| e60bd112d09b68d11ea61678a3150dc5bcb120ee
    applyFormatToFieldNodes(formatName, formattedNodes, { formatProps, applyStyle } = {}) {
        const fieldNodes = new Set(
            this.dependencies.selection
                .getTargetedNodes()
                .map((n) => closestElement(n, PROTECTED_QWEB_SELECTOR))
                // `t` elements are replaced by their content at QWeb
                // compilation: style them through a wrapper instead.
                .filter((n) => n && n.nodeName !== "T")
        );
        const formatSpec = formatsSpecs[formatName];
        for (const fieldNode of fieldNodes) {
            if (applyStyle) {
                formatSpec.addStyle(fieldNode, formatProps);
            } else {
                formatSpec.removeStyle(fieldNode);
            }
            [fieldNode, ...descendants(fieldNode)].forEach((n) => formattedNodes.add(n));
        }
    }

=======
    applyFormatToFieldNodes(formatName, formattedNodes, { formatProps, applyStyle } = {}) {
        const fieldNodes = new Set(
            this.dependencies.selection
                .getTargetedNodes()
                .map((n) => closestElement(n, PROTECTED_QWEB_SELECTOR))
                // `t` elements are replaced by their content at QWeb
                // compilation: style them through a wrapper instead.
                .filter((n) => n && n.nodeName !== "T")
        );
        const formatSpec = formatsSpecs[formatName];
        for (const fieldNode of fieldNodes) {
            if (applyStyle) {
                formatSpec.addStyle(fieldNode, formatProps);
            } else {
                formatSpec.removeStyle(fieldNode);
            }
            [fieldNode, ...descendants(fieldNode)].forEach((n) => formattedNodes.add(n));
        }
    }

    /**
     * Returns all the branches (`t-if`, `t-elif`, `t-else`) of the conditional
     * group `node` belongs to, or an empty array if `node` is not a branch.
     *
     * @param {Node} node
     * @returns {HTMLElement[]}
     */
    getQWebBranchGroup(node) {
        const isBranch = (node, ...attrs) =>
            node && isElement(node) && attrs.some((attr) => node.hasAttribute(attr));
        if (!isBranch(node, "t-if", "t-elif", "t-else")) {
            return [];
        }
        // go back to the first `t-if`
        while (
            !node.hasAttribute("t-if") &&
            isBranch(node.previousElementSibling, "t-if", "t-elif")
        ) {
            node = node.previousElementSibling;
        }
        // add all the related conditional nodes.
        const group = [node];
        while (
            !node.hasAttribute("t-else") &&
            isBranch(node.nextElementSibling, "t-elif", "t-else")
        ) {
            node = node.nextElementSibling;
            group.push(node);
        }
        return group;
    }

    expandQWebBranchGroups(nodes) {
        const result = new Set();
        for (const node of nodes) {
            const group = this.getQWebBranchGroup(node);
            if (group.length) {
                group.forEach((n) => result.add(n));
            } else {
                result.add(node);
            }
        }
        return [...result];
    }

    isQWebBranchGroupSelected(node, range) {
        return this.getQWebBranchGroup(node).some((branch) => {
            const index = childNodeIndex(branch);
            return (
                range.isPointInRange(branch.parentNode, index) &&
                range.isPointInRange(branch.parentNode, index + 1)
            );
        });
    }

>>>>>>> effe47c1fd247937c6762f781f96ab9a80c8e93e
    isValidTargetForDomListener(ev) {
        if (
            ev.type === "click" &&
            ev.target &&
            closestElement(ev.target, PROTECTED_QWEB_SELECTOR)
        ) {
            // Allow clicking on a protected QWEB node to open the custom toolbar.
            return true;
        }
        return super.isValidTargetForDomListener(ev);
    }

    /**
     * @param { SelectionData } selectionData
     */
    onSelectionChange() {
        if (this.picker.isOpen) {
            this.picker.close();
        }
    }

    normalize(root) {
        this.normalizeInline(root);

        for (const element of selectElements(root, PROTECTED_QWEB_SELECTOR)) {
            this.dependencies.protectedNode.setProtectingNode(element, true);
        }
        this.applyGroupQwebBranching(root);
        return root;
    }

    checkAllInline(el) {
        return [...el.children].every((child) => {
            if (child.tagName === "T") {
                return this.checkAllInline(child);
            } else {
                return (
                    child.nodeType !== Node.ELEMENT_NODE ||
                    this.window.getComputedStyle(child).display === "inline"
                );
            }
        });
    }

    normalizeInline(root) {
        const targets = [...root.querySelectorAll("t")];
        if (root.matches("t")) {
            targets.unshift(root);
        }
        for (const el of targets.filter((el) => this.checkAllInline(el))) {
            el.setAttribute("data-oe-t-inline", "true");
        }
    }

    getNodeGroups(node) {
        const branchNode = node.closest("[data-oe-t-group]");
        if (!branchNode) {
            return [];
        }
        const groupId = branchNode.getAttribute("data-oe-t-group");
        const group = [];
        for (const node of branchNode.parentElement.querySelectorAll(
            `[data-oe-t-group='${groupId}']`
        )) {
            let label = "";
            if (node.hasAttribute("t-if")) {
                label = `if: ${node.getAttribute("t-if")}`;
            } else if (node.hasAttribute("t-elif")) {
                label = `elif: ${node.getAttribute("t-elif")}`;
            } else if (node.hasAttribute("t-else")) {
                label = "else";
            }
            group.push({
                groupId,
                node,
                label,
                isActive: node.getAttribute("data-oe-t-group-active") === "true",
            });
        }
        return this.getNodeGroups(branchNode.parentElement).concat([group]);
    }

    onClick(ev) {
        if (this.picker.isOpen) {
            this.picker.close();
        }
        if (ev.detail > 1) {
            const qwebNode = closestElement(ev.target, PROTECTED_QWEB_SELECTOR);
            if (qwebNode && this.editable.contains(qwebNode)) {
                // select the whole qweb node
                const [anchorNode, anchorOffset] = leftPos(qwebNode);
                const [focusNode, focusOffset] = rightPos(qwebNode);
                this.dependencies.selection.setSelection({
                    anchorNode,
                    anchorOffset,
                    focusNode,
                    focusOffset,
                });
            }
        }
        const targetNode = ev.target;
        if (targetNode.closest("[data-oe-t-group], [t-out], [t-field]")) {
            this.selectNode(targetNode);
        }
    }

    selectNode(node) {
        const editableSelection = this.dependencies.selection.getSelectionData().editableSelection;
        if (!editableSelection.isCollapsed) {
            return;
        }
        this.selectedNode = node;
        const attr = ["t-out", "t-field"].find((a) => node.hasAttribute(a));
        this.picker.open({
            target: node,
            props: {
                groups: this.getNodeGroups(node),
                select: this.select.bind(this),
                ...(attr && {
                    expression: `${attr}: ${node.getAttribute(attr)}`,
                }),
            },
        });
    }

    applyGroupQwebBranching(root) {
        const tNodes = selectElements(root, "[t-if], [t-elif], [t-else]");
        const groupsEncounter = new Set();
        for (const node of tNodes) {
            const prevNode = node.previousElementSibling;

            let groupId;
            if (prevNode && !node.hasAttribute("t-if")) {
                // Make the first t-if selectable, if prevNode is not a t-if,
                // it's already data-oe-t-selectable.
                prevNode.setAttribute("data-oe-t-selectable", "true");
                groupId = parseInt(prevNode.getAttribute("data-oe-t-group"));
                node.setAttribute("data-oe-t-selectable", "true");
            } else {
                groupId = this.groupIndex++;
            }
            groupsEncounter.add(groupId);
            node.setAttribute("data-oe-t-group", groupId);
        }
        for (const groupId of groupsEncounter) {
            const isOneElementActive = root.querySelector(
                `[data-oe-t-group='${groupId}'][data-oe-t-group-active]`
            );
            // If there is no element in groupId activated, activate the first
            // one.
            if (!isOneElementActive) {
                const firstElementToActivate =
                    root.getAttribute("data-oe-t-group") === groupId.toString()
                        ? root
                        : root.querySelector(`[data-oe-t-group='${groupId}']`);
                firstElementToActivate.setAttribute("data-oe-t-group-active", "true");
            }
        }
    }

    select(node) {
        const groupId = node.getAttribute("data-oe-t-group");
        const activeElement = node.parentElement.querySelector(
            `[data-oe-t-group='${groupId}'][data-oe-t-group-active]`
        );
        if (activeElement === node) {
            return;
        }
        activeElement.removeAttribute("data-oe-t-group-active");
        node.setAttribute("data-oe-t-group-active", "true");
        this.selectedNode = node;
        this.picker.close();
        this.selectNode(node);
        // Force Chrome to clear the selection.
        // Without this, Chrome's optimization may skip the 'selectionchange' event
        // if the new node is structurally identical to the previous one
        const selection = this.document.getSelection();
        selection.removeAllRanges();
    }

    clearDataAttributes(root) {
        for (const node of root.querySelectorAll(dataAttributesSelector)) {
            QWEB_DATA_ATTRIBUTES.forEach((attr) => node.removeAttribute(attr));
        }
        return root;
    }
}
