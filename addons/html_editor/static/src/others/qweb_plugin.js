import { Plugin } from "@html_editor/plugin";
import { closestElement, selectElements } from "@html_editor/utils/dom_traversal";
import { leftPos, rightPos } from "@html_editor/utils/position";
import { QWebPicker } from "./qweb_picker";
import { isElement, isTextNode, PROTECTED_QWEB_SELECTOR } from "@html_editor/utils/dom_info";
import { withSequence } from "@html_editor/utils/resource";
import { normalizeCursorPosition } from "@html_editor/utils/selection";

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
        ].some((attr) => node.getAttribute(attr)));

export class QWebPlugin extends Plugin {
    static id = "qweb";
    static dependencies = ["overlay", "protectedNode", "selection"];
    resources = {
        /** Handlers */
        selectionchange_handlers: this.onSelectionChange.bind(this),
        beforeinput_handlers: withSequence(1, (ev) => {
            if (ev.inputType?.startsWith("insert")) {
                this.normalizeQWebBranchSelection();
            }
        }),
        before_paste_handlers: withSequence(1, this.normalizeQWebBranchSelection.bind(this)),
        clean_handlers: this.clearDataAttributes.bind(this),
        clean_for_save_handlers: ({ root }) => {
            this.clearDataAttributes(root);
            for (const element of root.querySelectorAll(PROTECTED_QWEB_SELECTOR)) {
                element.removeAttribute("contenteditable");
                delete element.dataset.oeProtected;
            }
        },
        normalize_handlers: this.normalize.bind(this),

        savable_mutation_record_predicates: this.isMutationRecordSavable.bind(this),
        unremovable_node_predicates: (node) =>
            node.getAttribute?.("t-set") || node.getAttribute?.("t-call"),
        unsplittable_node_predicates: isUnsplittableQWebElement,
        targeted_nodes_processors: this.expandQWebBranchGroups.bind(this),
    };

    setup() {
        this.editable.classList.add("odoo-editor-qweb");
        this.picker = this.dependencies.overlay.createOverlay(QWebPicker, {
            positionOptions: { position: "top-start" },
        });
        this.addDomListener(this.editable, "click", this.onClick);
        this.groupIndex = 0;
    }
    isMutationRecordSavable(mutationRecord) {
        if (mutationRecord.type === "attributes") {
            if (
                [
                    "data-oe-t-group",
                    "data-oe-t-inline",
                    "data-oe-t-selectable",
                    "data-oe-t-group-active",
                ].includes(mutationRecord.attributeName)
            ) {
                return false;
            }
        }
        return true;
    }

    expandQWebBranchGroups(nodes) {
        const isBranch = (node, ...attrs) =>
            node && isElement(node) && attrs.some((attr) => node.hasAttribute(attr));
        const result = new Set();
        for (let node of nodes) {
            if (!isBranch(node, "t-if", "t-elif", "t-else")) {
                result.add(node);
                continue;
            }
            // go back to the first `t-if`
            while (
                !node.hasAttribute("t-if") &&
                isBranch(node.previousElementSibling, "t-if", "t-elif")
            ) {
                node = node.previousElementSibling;
            }
            // add all the related conditional nodes.
            result.add(node);
            while (
                !node.hasAttribute("t-else") &&
                isBranch(node.nextElementSibling, "t-elif", "t-else")
            ) {
                node = node.nextElementSibling;
                result.add(node);
            }
        }
        return [...result];
    }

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

    normalizeQWebBranchSelection() {
        const { anchorNode, anchorOffset, isCollapsed } =
            this.dependencies.selection.getEditableSelection();
        if (!isCollapsed || (isTextNode(anchorNode) && anchorNode.textContent.trim())) {
            return;
        }
        const skipWs = (node, prop) => {
            while (node && isTextNode(node) && !node.textContent.trim()) {
                node = node[prop];
            }
            return node;
        };
        const isText = isTextNode(anchorNode);
        const prev = skipWs(
            isText ? anchorNode.previousSibling : anchorNode.childNodes[anchorOffset - 1],
            "previousSibling"
        );
        const next = skipWs(
            isText ? anchorNode.nextSibling : anchorNode.childNodes[anchorOffset],
            "nextSibling"
        );
        if (!prev?.matches?.("[t-if], [t-elif]") || !next?.matches?.("[t-elif], [t-else]")) {
            return;
        }
        const branches = this.expandQWebBranchGroups([prev]);
        const isAfterActive =
            branches.findIndex((el) => el.dataset.oeTGroupActive === "true") <=
            branches.indexOf(prev);
        const [node, offset] = isAfterActive ? rightPos(branches.at(-1)) : leftPos(branches[0]);
        this.dependencies.selection.setSelection(
            { anchorNode: node, anchorOffset: offset },
            { normalize: false }
        );
    }

    normalize(root) {
        this.normalizeInline(root);

        for (const element of selectElements(root, PROTECTED_QWEB_SELECTOR)) {
            this.dependencies.protectedNode.setProtectingNode(element, true);
        }
        this.applyGroupQwebBranching(root);
    }

    checkAllInline(el) {
        return [...el.children].every((child) => {
            if (child.tagName === "T") {
                return this.checkAllInline(child);
            } else {
                return (
                    child.nodeType !== Node.ELEMENT_NODE ||
                    this.document.defaultView.getComputedStyle(child).display === "inline"
                );
            }
        });
    }

    normalizeInline(root) {
        for (const el of selectElements(root, "t")) {
            if (this.checkAllInline(el)) {
                el.setAttribute("data-oe-t-inline", "true");
            }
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
            const selectionData = this.dependencies.selection.getSelectionData();
            const selection = selectionData.documentSelection;
            const qwebNode =
                selection &&
                selection.anchorNode &&
                closestElement(selection.anchorNode, PROTECTED_QWEB_SELECTOR);
            if (qwebNode && this.editable.contains(qwebNode)) {
                // select the whole qweb node
                const [anchorNode, anchorOffset] = normalizeCursorPosition(
                    ...leftPos(qwebNode),
                    "left"
                );
                const [focusNode, focusOffset] = normalizeCursorPosition(...rightPos(qwebNode));
                this.dependencies.selection.setSelection(
                    {
                        anchorNode,
                        anchorOffset,
                        focusNode,
                        focusOffset,
                    },
                    { normalize: false }
                );
            }
        }
        const targetNode = ev.target;
        if (targetNode.closest("[data-oe-t-group]")) {
            this.selectNode(targetNode);
        }
    }

    selectNode(node) {
        const editableSelection = this.dependencies.selection.getSelectionData().editableSelection;
        if (!editableSelection.isCollapsed) {
            return;
        }
        this.selectedNode = node;
        this.picker.open({
            target: node,
            props: {
                groups: this.getNodeGroups(node),
                select: this.select.bind(this),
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
                const firstElementToActivate = selectElements(
                    root,
                    `[data-oe-t-group='${groupId}']`
                ).next().value;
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
    }

    clearDataAttributes(root) {
        for (const node of root.querySelectorAll(
            "[data-oe-t-group], [data-oe-t-inline], [data-oe-t-selectable], [data-oe-t-group-active]"
        )) {
            node.removeAttribute("data-oe-t-group-active");
            node.removeAttribute("data-oe-t-group");
            node.removeAttribute("data-oe-t-inline");
            node.removeAttribute("data-oe-t-selectable");
        }
    }
}
