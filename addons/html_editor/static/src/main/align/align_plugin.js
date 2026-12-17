import { proxy } from "@odoo/owl";
import { Plugin } from "@html_editor/plugin";
import { closestBlock } from "@html_editor/utils/blocks";
import { isVisibleTextNode } from "@html_editor/utils/dom_info";
import { _t } from "@web/core/l10n/translation";
import { AlignSelector } from "./align_selector";
import { weakMemoize } from "@html_editor/utils/functions";
import { READ, withSequence } from "@html_editor/utils/resource";
import { removeStyle } from "@html_editor/utils/dom";

const alignmentItems = [
    // In RTL, left and right icons are reverted to represent start and end.
    { icon: "left", mode: "start", description: _t("Left align") },
    { icon: "center", mode: "center", description: _t("Center align") },
    { icon: "right", mode: "end", description: _t("Right align") },
    { icon: "justify", mode: "justify", description: _t("Justify") },
];

export class AlignPlugin extends Plugin {
    static id = "align";
    static dependencies = ["dom", "history", "selection"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "alignStart",
                run: () => this.setAlignment("start"),
                isAvailable: this.canSetAlignment.bind(this),
            },
            {
                id: "alignCenter",
                run: () => this.setAlignment("center"),
                isAvailable: this.canSetAlignment.bind(this),
            },
            {
                id: "alignEnd",
                run: () => this.setAlignment("end"),
                isAvailable: this.canSetAlignment.bind(this),
            },
            {
                id: "justify",
                run: () => this.setAlignment("justify"),
                isAvailable: this.canSetAlignment.bind(this),
            },
        ],
        toolbar_items: [
            {
                id: "alignment",
                groupId: "layout",
                description: _t("Align text"),
                Component: AlignSelector,
                props: {
                    getItems: () => alignmentItems,
                    getDisplay: () => this.alignment,
                    focusEditable: () => this.dependencies.selection.focusEditable(),
                    previewableOperation: this.dependencies.history.makePreviewableOperation((item) =>
                        this.setAlignment(item.mode)
                    ),
                },
                isAvailable: this.canSetAlignment.bind(this),
            },
        ],

        /** Handlers */
        on_selectionchange_handlers: withSequence(READ, this.updateAlignmentParams.bind(this)),
        on_history_commit_undone_handlers: this.updateAlignmentParams.bind(this),
        on_history_commit_redone_handlers: this.updateAlignmentParams.bind(this),
        on_savepoint_restored_handlers: this.updateAlignmentParams.bind(this),
        on_all_formats_removed_handlers: this.removeTextAlignment.bind(this),

        /** Predicates */
        can_remove_format_predicates: (editableTargetedNodes) => {
            const formattedBlocks = [
                ...new Set(
                    editableTargetedNodes
                        .map(closestBlock)
                        .filter((block) => block && block.style.textAlign)
                ),
            ];
            if (
                formattedBlocks.length &&
                formattedBlocks.every((block) =>
                    this.dependencies.selection.areNodeContentsFullySelected(block)
                )
            ) {
                return true;
            }
        },
    };

    setup() {
        this.alignment = proxy({ displayName: "" });
        this.canSetAlignmentMemoized = weakMemoize(
            (selection) =>
                this.dependencies.dom.supportsHtmlContent(selection) &&
                this.getBlocksToAlign().length > 0
        );
    }

    get alignmentIconMode() {
        const userDirection = getComputedStyle(document.body).direction;
        const sel = this.dependencies.selection.getSelectionData().deepEditableSelection;
        const block = closestBlock(sel?.anchorNode);
        let { direction, textAlign } = getComputedStyle(block);
        if (direction === "rtl") {
            // Handle compatibility:
            // in RTL "left" is equivalent to "end"
            // and "right" is equivalent to "start"
            if (textAlign === "left") {
                textAlign = "end";
            } else if (textAlign === "right") {
                textAlign = "start";
            }
        }
        if (textAlign === "end") {
            // The icon name suffix for "end" is "right", both in LTR and RTL
            // but when having the other user language, it is "left"
            if (userDirection !== direction) {
                return "left";
            }
            return "right";
        }
        // Return only one of the four supported icon name suffixes, defaulting
        // to "left" which is also used for "start" in both LTR and RTL
        let result = ["center", "right", "justify"].includes(textAlign) ? textAlign : "left";
        if (userDirection !== direction) {
            if (result === "right") {
                result = "left";
            } else if (result === "left") {
                result = "right";
            }
        }
        return result;
    }

    getBlocksToAlign() {
        return this.dependencies.selection
            .getTargetedNodes()
            .filter((node) => isVisibleTextNode(node) || node.nodeName === "BR")
            .map((node) => closestBlock(node))
            .filter((block) => block.isContentEditable);
    }

    setAlignment(mode = "") {
        const userDirection = getComputedStyle(document.body).direction;
        const visitedBlocks = new Set();
        let isAlignmentUpdated = false;

        for (const block of this.getBlocksToAlign()) {
            if (!visitedBlocks.has(block)) {
                const { textAlign, direction } = getComputedStyle(block);
                let modeForBlock = mode;
                if (direction !== userDirection) {
                    if (mode === "start") {
                        modeForBlock = "end";
                    } else if (mode === "end") {
                        modeForBlock = "start";
                    }
                }
                if (textAlign !== modeForBlock) {
                    if (modeForBlock) {
                        block.style.setProperty("text-align", modeForBlock);
                        // If a class overrides the inline style (e.g. with !important),
                        // apply !important so the selected alignment takes effect.
                        if (getComputedStyle(block).textAlign !== modeForBlock) {
                            block.style.setProperty("text-align", modeForBlock, "important");
                        }
                    } else {
                        removeStyle(block, "text-align");
                    }
                    isAlignmentUpdated = true;
                }
                visitedBlocks.add(block);
            }
        }
        if (mode && isAlignmentUpdated) {
            this.dependencies.history.commit();
        }
        this.updateAlignmentParams();
    }

    canSetAlignment(selection) {
        return this.canSetAlignmentMemoized(selection);
    }

    updateAlignmentParams() {
        // The toolbar button shows the current value, not the previewed one:
        // it is updated once the preview is committed or reverted.
        if (this.dependencies.history.getIsPreviewing()) {
            return;
        }
        this.alignment.displayName = this.alignmentIconMode;
    }

    removeTextAlignment() {
        const blocksToAlign = this.getBlocksToAlign();
        const areAllBlocksFullySelected = blocksToAlign.every(
            this.dependencies.selection.areNodeContentsFullySelected
        );

        if (areAllBlocksFullySelected) {
            this.setAlignment();
        }
    }
}
