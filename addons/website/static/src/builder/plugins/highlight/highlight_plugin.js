import { Plugin } from "@html_editor/plugin";
import { removeClass, removeStyle } from "@html_editor/utils/dom";
import { isTextNode } from "@html_editor/utils/dom_info";
import { closestElement, descendants } from "@html_editor/utils/dom_traversal";
import { nodeSize } from "@html_editor/utils/position";
import { withSequence } from "@html_editor/utils/resource";
import { usePopupAriaLink } from "@html_editor/toolbar_dropdown_hook";
import { Component, proxy, signal, xml, useProps, t } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { isCSSColor, rgbaToHex } from "@web/core/utils/colors";
import { getCurrentTextHighlight } from "@website/js/highlight_utils";
import { HighlightConfigurator } from "./highlight_configurator";
import { StackingComponent, useStackingComponentState } from "./stacking_component";

export class HighlightPlugin extends Plugin {
    static id = "highlight";
    static dependencies = ["dom", "history", "selection", "split", "format", "edit_interaction"];
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        format_specs: [
            {
                id: "highlight",
                isFormatted: (node) => closestElement(node)?.classList.contains("o_text_highlight"),
                hasStyle: (node) => closestElement(node)?.classList.contains("o_text_highlight"),
                addStyle(node, { highlightId, thicknessToRestore, colorToRestore }) {
                    const styledNode = closestElement(node, ".o_text_highlight");
                    if (styledNode) {
                        this.removeStyle(styledNode);
                        node = styledNode;
                    }
                    node.classList.add("o_text_highlight", `o_text_highlight_${highlightId}`);
                    if (colorToRestore && colorToRestore !== "currentColor") {
                        node.style.setProperty("--text-highlight-color", colorToRestore);
                    }
                    if (thicknessToRestore) {
                        node.style.setProperty("--text-highlight-width", thicknessToRestore);
                    } else {
                        const style = getComputedStyle(node);
                        node.style.setProperty(
                            "--text-highlight-width",
                            Math.round(parseFloat(style.fontSize) * 0.1) + "px"
                        );
                    }
                },
                removeStyle(node) {
                    removeClass(
                        node,
                        ...[...node.classList].filter((cls) => cls.startsWith("o_text_highlight"))
                    );
                    removeStyle(node, "--text-highlight-width");
                    removeStyle(node, "--text-highlight-color");
                },
            },
        ],
        toolbar_groups: [
            withSequence(50, { id: "websiteDecoration", description: _t("Text effects") }),
        ],
        toolbar_items: [
            {
                id: "highlight",
                groupId: "websiteDecoration",
                description: _t("Apply highlight"),
                Component: HighlightToolbarButton,
                props: {
                    highlightConfiguratorProps: {
                        applyHighlight: this.applyHighlight.bind(this),
                        previewHighlight: this.previewHighlight.bind(this),
                        revertHighlight: this.revertHighlight.bind(this),
                        applyHighlightStyle: this.applyHighlightStyle.bind(this),
                        previewHighlightStyle: this.previewHighlightStyle.bind(this),
                        revertHighlightStyle: this.revertHighlightStyle.bind(this),
                        getHighlightState: () => this.highlightState,
                        getUsedCustomColors: this.getUsedCustomColors.bind(this),
                        deleteHighlight: this.deleteSelectedHighlight.bind(this),
                        getMaxFontSize: this.getMaxFontSize.bind(this),
                    },
                    onClick: this.completeHighlightSelection.bind(this),
                    setTransparentSelection: (isTransparent) =>
                        this.editable.classList.toggle("o_transparent_selection", isTransparent),
                },
                isAvailable: this.dependencies.dom.supportsHtmlContent,
            },
        ],
        properties: withSequence(20, {
            predicate: (node) => closestElement(node, ".o_text_highlight"),
            toolbar: "compact",
        }),
        normalize_processors: withSequence(0, (root) => {
            for (const node of root.querySelectorAll(".o_text_highlight")) {
                // Signal to the interaction that there is (maybe) a new element
                node.dispatchEvent(new Event("text_highlight_added", { bubbles: true }));
            }
            return root;
        }),
        is_format_class_predicates: (className) => {
            if (className.startsWith("o_text_highlight")) {
                return true;
            }
        },
        on_selectionchange_handlers: this.updateSelectedHighlight.bind(this),
        on_all_formats_removed_handlers: () => {
            // we rely on the normalize handler to start it again
            this.dependencies.edit_interaction.stopInteraction("website.text_highlight");
        },
        before_format_handlers: () => {
            this.dependencies.edit_interaction.stopInteraction("website.text_highlight");
        },
        on_will_save_handlers: () => {
            this.dependencies.edit_interaction.stopInteraction("website.text_highlight");
        },
    };

    setup() {
        this.previewableApplyHighlight = this.dependencies.history.makePreviewableOperation(
            this._applyHighlight.bind(this)
        );
        this.previewableApplyHighlightStyle = this.dependencies.history.makePreviewableOperation(
            this._applyHighlightStyle.bind(this)
        );
        this.highlightState = proxy({
            highlightId: undefined,
            color: "",
            thickness: undefined,
        });
    }

    getMaxFontSize() {
        const nodes = this.dependencies.selection
            .getTargetedNodes()
            .map((n) => closestElement(n, "*"))
            .filter(Boolean);
        const uniqueNodes = new Set(nodes);
        if (uniqueNodes.size === 0) {
            uniqueNodes.add(this.document.body);
        }
        let max = 0;
        for (const node of uniqueNodes) {
            const size = parseFloat(getComputedStyle(node).fontSize);
            if (size > max) {
                max = size;
            }
        }
        return max;
    }

    updateSelectedHighlight() {
        const nodes = this.getSelectedHighlightNodes();
        const uniqueNodes = new Set(nodes);
        if (uniqueNodes.size === 0) {
            this.highlightState.highlightId = undefined;
            this.highlightState.color = "";
            this.highlightState.thickness = undefined;
            return;
        }

        this.highlightState.highlightId =
            uniqueNodes.size > 1 ? "multiple" : getCurrentTextHighlight(nodes[0]);
        if (this.highlightState.highlightId) {
            // If multiple highlights are selected, either show the common highlight properties
            // or nothing if none
            const style = nodes.map((node) =>
                getComputedStyle(node).getPropertyValue("--text-highlight-color")
            );
            this.highlightState.color = style.every((v) => v === style[0])
                ? style[0]
                : getComputedStyle(this.document.body).getPropertyValue("--hb-cp-o-color-1");
            const thickness = nodes.map((node) =>
                getComputedStyle(node).getPropertyValue("--text-highlight-width")
            );
            this.highlightState.thickness = thickness.every((v) => v === thickness[0])
                ? parseInt(thickness[0])
                : 2;
        }
    }

    _applyHighlight(highlightId) {
        const highlightedNodes = this.getSelectedHighlightNodes();
        let thicknessToRestore = "2px";
        let colorToRestore = "var(--o-color-1)";
        if (highlightedNodes.length > 0) {
            const style = getComputedStyle(highlightedNodes[0]);
            colorToRestore = style.getPropertyValue("--text-highlight-color");
            thicknessToRestore = style.getPropertyValue("--text-highlight-width");
        }

        this.dependencies.format.requestFormat("highlight", {
            formatProps: { highlightId, colorToRestore, thicknessToRestore },
            applyStyle: true,
        });

        this.updateSelectedHighlight();
    }

    applyHighlight(highlightId) {
        this.previewableApplyHighlight.commit(highlightId);
    }
    previewHighlight(highlightId) {
        this.previewableApplyHighlight.preview(highlightId);
    }
    revertHighlight() {
        this.previewableApplyHighlight.revert();
    }

    _applyHighlightStyle(style, value) {
        const highlightedNodes = this.getSelectedHighlightNodes();
        for (const node of new Set(highlightedNodes)) {
            node.style.setProperty(style, value);
        }
        this.updateSelectedHighlight();
    }

    applyHighlightStyle(style, value) {
        this.previewableApplyHighlightStyle.commit(style, value);
    }
    previewHighlightStyle(style, value) {
        this.previewableApplyHighlightStyle.preview(style, value);
    }
    revertHighlightStyle() {
        this.previewableApplyHighlightStyle.revert();
    }
    getUsedCustomColors() {
        const highlights = this.editable.querySelectorAll(".o_text_highlight");
        const usedCustomColors = new Set();
        for (const highlight of highlights) {
            const style = getComputedStyle(highlight);
            const color = style.getPropertyValue("--text-highlight-color");
            if (isCSSColor(color)) {
                usedCustomColors.add(rgbaToHex(color).toLowerCase());
            }
        }
        return usedCustomColors;
    }

    getSelectedHighlightNodes() {
        return this.dependencies.selection
            .getTargetedNodes()
            .map((n) => closestElement(n, ".o_text_highlight"))
            .filter(Boolean);
    }
    /**
     * This method completes the selection by ensuring that the selection
     * always cover all the text nodes within the highlighted elements.
     */
    completeHighlightSelection() {
        const targetedNodes = this.dependencies.selection
            .getTargetedNodes()
            .map(
                (n) =>
                    closestElement(n, ".o_text_highlight") ||
                    n?.querySelector?.(".o_text_highlight")
            );
        let { startContainer, startOffset, endContainer, endOffset, direction } =
            this.dependencies.selection.getEditableSelection();

        if (targetedNodes.length > 0) {
            if (targetedNodes[0]?.matches?.(".o_text_highlight")) {
                const firstTextNode = descendants(targetedNodes[0]).filter(isTextNode)[0];
                startContainer = firstTextNode;
                startOffset = 0;
            }
            if (targetedNodes.at(-1)?.matches?.(".o_text_highlight")) {
                const lastTextNode = descendants(targetedNodes.at(-1)).filter(isTextNode).at(-1);
                endContainer = lastTextNode;
                endOffset = nodeSize(endContainer);
            }
        }
        const [anchorNode, anchorOffset, focusNode, focusOffset] = direction
            ? [startContainer, startOffset, endContainer, endOffset]
            : [endContainer, endOffset, startContainer, startOffset];
        this.dependencies.selection.setSelection({
            anchorNode,
            anchorOffset,
            focusNode,
            focusOffset,
        });
        this.dependencies.selection.focusEditable();
        this.dependencies.selection.stageSelection();
    }

    deleteSelectedHighlight() {
        this.dependencies.format.requestFormat("highlight", { applyStyle: false });
        this.updateSelectedHighlight();
    }
}
registry.category("website-plugins").add(HighlightPlugin.id, HighlightPlugin);
registry.category("translation-plugins").add(HighlightPlugin.id, HighlightPlugin);

class HighlightToolbarButton extends Component {
    props = useProps({
        // from toolbarButtonProps
        isDisabled: t.boolean(),
        highlightConfiguratorProps: t.object(),
        onClick: t.function(),
        setTransparentSelection: t.function(),
        title: t.string(),
        getSelection: t.function(),
    });
    static template = xml`
        <button type="button" t-ref="this.root" t-attf-class="btn btn-light o_hb_select_highlight {{this.highlightState.highlightId ? 'active' : ''}}" t-on-click="this.openHighlightConfigurator" t-att-title="this.props.title" t-att-aria-label="this.props.title"
                aria-haspopup="dialog" t-att-aria-expanded="this.state.isOpen ? 'true' : 'false'"
                t-att-aria-controls="this.state.isOpen ? this.configuratorId : false">
            <i class="oi oi-fw py-1" data-icon="stylus_laser_pointer" role="img" aria-hidden="true"/>
        </button>
    `;
    root = signal.ref();
    configuratorRef = signal.ref();

    setup() {
        this.highlightState = proxy(this.props.highlightConfiguratorProps.getHighlightState());
        this.state = proxy({ isOpen: false });
        this.componentStack = useStackingComponentState();
        this.componentStack.push(HighlightConfigurator, {
            componentStack: this.componentStack,
            ...this.props.highlightConfiguratorProps,
        });
        this.configuratorPopover = usePopover(StackingComponent, {
            onClose: () => {
                this.state.isOpen = false;
                this.props.setTransparentSelection(false);
                while (this.componentStack.stack.length > 1) {
                    this.componentStack.pop();
                }
            },
            ref: this.configuratorRef,
            role: "dialog",
            withScope: true,
        });
        this.configuratorId = usePopupAriaLink(
            this.root,
            this.configuratorRef,
            "o_highlight_configurator_"
        );
    }
    openHighlightConfigurator() {
        this.props.onClick();
        this.props.setTransparentSelection(true);
        this.configuratorPopover.open(this.root(), {
            stackState: this.componentStack,
            style: "max-height: 320px; width: 250px",
            class: "d-flex flex-column p-2",
        });
        this.state.isOpen = true;
    }
}
