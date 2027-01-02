import { proxy } from "@odoo/owl";
import { Plugin, shared } from "@html_editor/plugin";
import { isEmptyTextNode, isVisible, isZWS } from "@html_editor/utils/dom_info";
import { composeToolbarButton, getShortcutTooltip, Toolbar } from "./toolbar";
import { hasTouch, isMacOS, isIOS } from "@web/core/browser/feature_detection";
import { registry } from "@web/core/registry";
import { ToolbarMobile } from "./mobile_toolbar";
import { debounce } from "@web/core/utils/timing";
import { omit, pick } from "@web/core/utils/objects";
import { withSequence } from "@html_editor/utils/resource";
import { _t } from "@web/core/l10n/translation";
import { memoize } from "@web/core/utils/functions";
import { closestElement } from "@html_editor/utils/dom_traversal";
import { utils } from "@web/core/ui/ui_utils";
import { removeStyle } from "@html_editor/utils/dom";

/** @typedef { import("@html_editor/core/selection_plugin").EditorSelection } EditorSelection */
/** @typedef {import("@html_editor/core/selection_plugin").SelectionData} SelectionData */
/** @typedef { import("@html_editor/core/user_command_plugin").UserCommand } UserCommand */
/** @typedef { import("@web/core/l10n/translation.js")._t} _t */
/** @typedef { ReturnType<_t> } TranslatedString */
/** @typedef { (selection: EditorSelection, nodes: Node[]) => TranslatedString } TranslatedStringGetter */

/**
 * @typedef {Object} ToolbarGroup
 * @property {string} id
 * @property {TranslatedString} [description] Name of the group, used as its
 *   accessible name when it displays several buttons
 * @property {string[]} [namespaces]
 *
 *
 * @typedef {ToolbarCommandItem | ToolbarComponentItem} ToolbarItem
 *
 * @typedef {Object} ToolbarCommandItem
 * Regular button: derives from a user command specified by commandId.
 * The properties maked with * can be omitted if they are present in the user command.
 * The ones marked with ?* are both optional and derivable from the user command.
 * @property {string} id
 * @property {string} groupId Id of a toolbar group
 * @property {string} commandId
 * @property {string[]} [namespaces]
 * @property {Object} [commandParams] Passed to the command's `run` function
 * @property {TranslatedString | TranslatedStringGetter} [description] * - becomes the button's title (and tooltip content)
 * @property {string} [icon] *
 * @property {string} [iconClass] *
 * @property {string} [text] Can be used with (or instead of) `icon`
 * @property {(selection: EditorSelection) => boolean} [isAvailable] ? *
 * @property {(selection: EditorSelection, nodes: Node[]) => boolean} [isActive]
 *   Only define it for toggle buttons: its presence sets `aria-pressed` on the button.
 * @property {(selection: EditorSelection, nodes: Node[]) => boolean} [isDisabled]
 * @property {boolean} [opensUi] The button opens some UI (dialog, popover...) that takes the focus
 *
 * @typedef {Object} ToolbarComponentItem
 * Adds a custom component to the toolbar.
 * @property {string} id
 * @property {string} groupId
 * @property {string[]} [namespaces]
 * @property {TranslatedString | TranslatedStringGetter} [description]
 * @property {Function} Component
 * @property {Object} props
 * @property {(selection: EditorSelection) => boolean} [isAvailable]
 *
 * ToolbarItem.id maps to the button's `name` attribute
 * ToolbarItem.description maps to the button's `title` attribute (tooltip content)
 */

/**
 * Types after conversion to renderable toolbar buttons:
 *
 * @typedef {Object} ToolbarCommandButton
 * @property {string} id
 * @property {string} groupId
 * @property {TranslatedStringGetter} description
 * @property {string} [hotkey]
 * @property {Function} run
 * @property {string} [icon]
 * @property {string} [iconClass]
 * @property {string} [text]
 * @property {(selection: EditorSelection) => boolean} isAvailable
 * @property {(selection: EditorSelection, nodes: Node[]) => boolean} [isActive]
 * @property {(selection: EditorSelection, nodes: Node[]) => boolean} [isDisabled]
 * @property {boolean} [opensUi]
 *
 * @typedef {Object} ToolbarComponentButton
 * Adds a custom component to the toolbar (processed version with required fields).
 * @property {string} id
 * @property {string} groupId
 * @property {string[]} [namespaces]
 * @property {TranslatedStringGetter} description
 * @property {Function} Component
 * @property {Object} props
 * @property {(selection: EditorSelection) => boolean} isAvailable
 *
 * @typedef {ToolbarCommandButton | ToolbarComponentButton} ToolbarButton
 */

/** Delay in ms for toolbar open after keyup, double click or triple click. */
export const DELAY_TOOLBAR_OPEN = 300;
/** Number of buttons below which toolbar will open directly in its expanded form */
const MIN_SIZE_FOR_COMPACT = 7;
/** Special namespace that prevents the toolbar from opening */
export const DISABLED_NAMESPACE = "disabled";
/** Toolbar namespaces that allow expanding to the full toolbar */

/**
 * @typedef {ToolbarGroup[]} toolbar_groups
 */

/**
 * @typedef {string[]} expandable_toolbar_namespaces_providers
 */

/**
 * @see UserCommand
 * @typedef {(ToolbarCommandItem | ToolbarComponentItem)[]} toolbar_items
 *
 * A ToolbarCommandItem must derive from a user command (see UserCommand)
 * specified by commandId. Properties defined in a toolbar item override those
 * from a user command.
 *
 * Example:
 *
 *     resources = {
 *         // see UserCommand
 *         user_commands: [
 *             {
 *                 id: myCommand,
 *                 run: myCommandFunction,
 *                 description: _t("My Command"),
 *                 icon: "bug_report",
 *                 iconClass: "oi-filled",
 *             },
 *         ],
 *         // see ToolbarGroup
 *         toolbar_groups: [
 *             { id: "myGroup" },
 *         ],
 *         toolbar_items: [
 *             // See ToolbarCommandItem
 *             {
 *                 id: "myButton",
 *                 groupId: "myGroup",
 *                 commandId: "myCommand",
 *                 description: _t("My Toolbar Command Button"), // overrides the user command's `description`
 *                 // `icon` is inferred from the user command
 *             },
 *             // See ToolbarComponentItem
 *             {
 *                 id: "myComponentButton",
 *                 groupId: "myGroup",
 *                 description: _t("My Toolbar Component Button"),
 *                 Component: MyComponent,
 *                 props: { myProp: "myValue" },
 *             },
 *         ],
 *     };
 */

export class ToolbarPlugin extends Plugin {
    static id = "toolbar";
    static dependencies = ["overlay", "properties", "selection", "userCommand", "history"];
    static shared = shared(["getToolbarInfo", "getIsToolbarOpen"]);
    /** @type {import("plugins").EditorResources} */
    resources = {
        on_selectionchange_handlers: this.handleSelectionChange.bind(this),
        on_selection_leave_handlers: () => this.closeToolbar(null, { force: true }),
        on_selection_enter_handlers: () => this.updateToolbar(),
        on_committed_to_history_handlers: () => this.updateToolbar(),
        on_format_requested_handlers: () => this.updateToolbar(),
        on_collapsed_formats_removed_handlers: () => this.updateToolbar(),
        user_commands: {
            id: "expandToolbar",
            run: () => {
                this.isToolbarExpanded = true;
                this.updateToolbar();
            },
        },
        toolbar_groups: [
            withSequence(100, { id: "expand_toolbar", description: _t("More options") }),
            withSequence(30, { id: "layout", description: _t("Layout") }),
        ],
        toolbar_items: {
            id: "expand_toolbar",
            groupId: "expand_toolbar",
            commandId: "expandToolbar",
            description: _t("Expand toolbar"),
            icon: "more_vert",
        },
        expandable_toolbar_namespaces_providers: "compact",
    };

    /**
     * Determine the toolbar namespace for the current selection: a namespace
     * declared by the `toolbar` property (when every visible targeted node has
     * the same one), else the default "compact" when the toolbar should be
     * visible.
     *
     * @param {Node[]} targetedNodes
     * @param {EditorSelection} selection
     * @returns {string | undefined}
     */
    computeNamespace(targetedNodes, selection) {
        const visibleNodes = targetedNodes.filter(isVisible);
        const parents = new Set(visibleNodes.map((node) => node.parentNode));
        const contentNodes = visibleNodes.filter((node) => !parents.has(node));
        if (contentNodes.length) {
            const getNamespace = (node) => this.dependencies.properties.get(node, "toolbar");
            const namespace = getNamespace(contentNodes[0]);
            if (
                namespace !== undefined &&
                contentNodes.every((node) => getNamespace(node) === namespace)
            ) {
                return namespace;
            }
        }
        return this.isToolbarVisible(targetedNodes, selection) ? "compact" : undefined;
    }

    setup() {
        const groupIds = new Set();
        for (const group of this.getResource("toolbar_groups")) {
            if (groupIds.has(group.id)) {
                throw new Error(`Duplicate toolbar group id: ${group.id}`);
            }
            groupIds.add(group.id);
        }
        this.expandableNamespaces = this.getResource("expandable_toolbar_namespaces_providers");
        this.buttonGroups = this.getButtonGroups();
        this.buttonsByNamespace = { DISABLED_NAMESPACE: [] };

        // For IOS devices, they usually shows a native toolbar on top of the selection so
        // we show the editor toolbar at the bottom to avoid they overlap.
        this.isMobileToolbar = (utils.isSmall() && hasTouch() && window.visualViewport) || isIOS();

        if (this.isMobileToolbar) {
            this.overlay = new MobileToolbarOverlay(this.editable);
        } else {
            this.overlay = this.dependencies.overlay.createOverlay(
                Toolbar,
                {
                    positionOptions: {
                        position: "top-start",
                    },
                    closeOnPointerdown: false,
                },
                {
                    // Ends up below the other overlays when they collide, so that the
                    // toolbar dropdowns don't cover them.
                    stackOrder: 100,
                }
            );
        }
        this.state = proxy({ buttonGroups: [], namespace: undefined });

        this.onSelectionChangeActive = true;
        // Re-enable selection tracking only after the debounced update finishes,
        // so async selectionchange events don't open the toolbar early.
        this.debouncedUpdateToolbar = debounce(() => {
            this._updateToolbar();
            this.onSelectionChangeActive = true;
        }, DELAY_TOOLBAR_OPEN);

        if (this.isMobileToolbar) {
            this.addDomListener(this.editable, "pointerup", () => {
                // Collapse toolbar to compact mode when tapping outside of it
                this.isToolbarExpanded = false;
            });
        } else {
            // Mouse interaction behavior:
            // Close toolbar on mousedown and prevent it from opening until mouseup.
            this.addDomListener(this.editable, "mousedown", (ev) => {
                this.closeToolbar(this.dependencies.selection.getSelectionData());
                this.debouncedUpdateToolbar.cancel();
                this.onSelectionChangeActive = false;
            });
            this.addGlobalDomListener("mouseup", (ev) => {
                if (ev.detail >= 2) {
                    // Delayed open, waiting for a possible triple click.
                    this.triggerDebouncedUpdateToolbar();
                } else {
                    // Fast open, just wait for a possible selection change due
                    // to mouseup.
                    setTimeout(() => {
                        this.updateToolbar();
                        this.onSelectionChangeActive = true;
                    });
                }
            });

            // Keyboard interaction behavior:
            // Close toolbar on keydown Arrows and prevent it from opening until
            // keyup. Opening is debounced to avoid open/close between
            // sequential keystrokes.
            // On macOS, keyup is not triggered when Cmd is held down (e.g. Cmd+Shift+Arrow),
            // so we use selectionchange as a fallback to re-enable the toolbar.
            this.addDomListener(this.editable, "keydown", (ev) => {
                // reason for "key?":
                // On Chrome, if there is a password saved for a login page,
                // a mouse click trigger a keydown event without any key
                if (ev.key?.startsWith("Arrow")) {
                    this.closeToolbar(this.dependencies.selection.getSelectionData());
                    this.onSelectionChangeActive = false;
                    if (isMacOS() && ev.metaKey) {
                        this.pendingArrowKey = true;
                    }
                }
            });
            this.addDomListener(this.editable, "keyup", (ev) => {
                if (ev.key?.startsWith("Arrow")) {
                    this.pendingArrowKey = false;
                    this.triggerDebouncedUpdateToolbar();
                }
            });
            if (isMacOS()) {
                this.addDomListener(this.document, "selectionchange", () => {
                    if (this.pendingArrowKey && !this.isMouseDown) {
                        this.pendingArrowKey = false;
                        this.triggerDebouncedUpdateToolbar();
                    }
                });
                this.addDomListener(this.editable, "mousedown", () => (this.isMouseDown = true));
                this.addDomListener(this.document, "mouseup", () => (this.isMouseDown = false));
            }
        }
        this.isToolbarExpanded = false;
        this.toolbarProps = {
            class: "shadow rounded my-2",
            getSelection: () => this.dependencies.selection.getSelectionData(),
            focusEditable: () => this.dependencies.selection.focusEditable(),
            state: this.state,
        };
    }

    destroy() {
        this.debouncedUpdateToolbar.cancel();
        this.updateToolbar.cancel();
        this.overlay.close();
        super.destroy();
    }

    /**
     * Schedules a debounced toolbar update.
     */
    triggerDebouncedUpdateToolbar() {
        this.debouncedUpdateToolbar();
    }

    /**
     * @returns {ToolbarButton[]}
     */
    getButtons() {
        /** @type {ToolbarItem[]} */
        const toolbarItems = this.getResource("toolbar_items");
        const shortcuts = this.getResource("shortcuts");

        /** @type {(item: ToolbarCommandItem) => ToolbarCommandButton} */
        const commandItemToButton = (item) => {
            const command = this.dependencies.userCommand.getCommand(item.commandId);
            return composeToolbarButton(command, item, shortcuts);
        };
        /** @type {(item: ToolbarComponentItem) => ToolbarComponentButton} */
        const componentItemToButton = (item) => ({
            isAvailable: (selection) => {
                const command = item.commandId
                    ? this.dependencies.userCommand.getCommand(item.commandId)
                    : null;
                return command?.isAvailable ? command.isAvailable(selection) : true;
            },
            ...item,
            description:
                item.description instanceof Function ? item.description : () => item.description,
        });

        return toolbarItems.map((item) =>
            "Component" in item ? componentItemToButton(item) : commandItemToButton(item)
        );
    }

    getButtonGroups() {
        const buttons = this.getButtons();
        /** @type {ToolbarGroup[]} */
        const groups = this.getResource("toolbar_groups");

        return groups.map((group) => {
            const groupNamespaces =
                group.id === "expand_toolbar" ? this.expandableNamespaces : group.namespaces;
            return {
                ...omit(group, "namespaces"),
                buttons: buttons
                    .filter((button) => button.groupId === group.id)
                    .map((button) => ({
                        ...button,
                        namespaces: button.namespaces || groupNamespaces || ["expanded"],
                    })),
            };
        });
    }

    /**
     * @returns ToolbarButton[]
     */
    getButtonsForNamespace(namespace) {
        if (this.buttonsByNamespace[namespace]) {
            return this.buttonsByNamespace[namespace];
        }
        const button = this.buttonGroups.flatMap((group) =>
            group.buttons.filter((btn) => btn.namespaces.includes(namespace))
        );
        this.buttonsByNamespace[namespace] = button;
        return button;
    }

    getToolbarInfo() {
        return {
            buttonGroups: this.buttonGroups,
        };
    }

    getIsToolbarOpen() {
        return this.overlay.isOpen;
    }

    handleSelectionChange(selectionData) {
        if (this.onSelectionChangeActive) {
            this.updateToolbar(selectionData);
        }
    }

    /**
     * Different handlers might call updateToolbar (e.g. commit added and
     * selection change) in the same tick. To avoid unnecessary updates, we
     * batch the calls.
     */
    updateToolbar = debounce(this._updateToolbar, 0, { trailing: true });
    _updateToolbar(selectionData = this.dependencies.selection.getSelectionData()) {
        // A debounced/deferred update can still fire after the plugin has been
        // destroyed (e.g. the "mouseup" handler re-arms `updateToolbar` through a
        // raw setTimeout that isn't cancelled by `destroy`). At that point the
        // editable's document is detached and `defaultView` is null, which would
        // crash in `getFilteredTargetedNodes`. Bail out early in that case.
        if (this.isDestroyed || !this.document.isConnected) {
            return;
        }
        // Ignore toolbar updates while a preview is active. The toolbar will be
        // updated once the preview is committed or reverted.
        if (this.dependencies.history.getIsPreviewing()) {
            return;
        }
        // Prevent toolbar to open if the selection is not in the editable area,
        // or if the selection is protected or protecting.
        if (
            !(
                selectionData.documentSelectionIsInEditable &&
                this.dependencies.selection.editableDocumentHasFocus()
            ) ||
            selectionData.documentSelectionIsProtected ||
            selectionData.documentSelectionIsProtecting
        ) {
            this.closeToolbar();
            return;
        }
        // Prevent toolbar to open if the selection is only non-editable nodes.
        const targetedNodes = this.dependencies.selection.getTargetedNodes();
        if (targetedNodes.every((node) => !this.dependencies.selection.isNodeEditable(node))) {
            this.closeToolbar();
            return;
        }
        // Determine the namespace to use
        const filteredtargetedNodes = this.getFilteredTargetedNodes(targetedNodes);
        let currentNamespace = this.computeNamespace(
            filteredtargetedNodes,
            selectionData.editableSelection
        );

        if (currentNamespace === DISABLED_NAMESPACE) {
            this.closeToolbar();
            return;
        }

        if (this.expandableNamespaces.includes(currentNamespace) && this.isToolbarExpanded) {
            currentNamespace = "expanded";
        }

        if (currentNamespace) {
            this.state.namespace = currentNamespace;
            // Do not reposition the toolbar if it's already open.
            if (!this.overlay.isOpen) {
                this.overlay.open({ props: this.toolbarProps });
            }
            this.updateButtonsStates(selectionData.editableSelection, filteredtargetedNodes);
        } else {
            this.closeToolbar();
        }
    }

    getFilteredTargetedNodes(targetedNodes) {
        return targetedNodes
            .filter(
                (node) =>
                    this.dependencies.selection.isNodeEditable(node) &&
                    (node.nodeType !== Node.TEXT_NODE || (!isEmptyTextNode(node) && !isZWS(node)))
            )
            .filter((node) => {
                const element = closestElement(node);
                const style = this.document.defaultView.getComputedStyle(element);
                return style.display !== "none" && style.visibility !== "hidden";
            });
    }

    isToolbarVisible(targetedNodes, editableSelection) {
        if (this.isMobileToolbar) {
            return true;
        }

        const isCollapsed = editableSelection.isCollapsed;
        if (isCollapsed) {
            return false;
        }
        // Only allow the toolbar to open if the selection contains visible selected characters.
        const selectionText = editableSelection.toString();
        const textCleaned = selectionText.replace(/(\r\n|\n|\r|\u200B|\uFEFF)/gm, "");
        if (textCleaned.length) {
            return true;
        }
        // Even without textContent we display the toolbar if the selection contains a <br>
        return targetedNodes.some(
            (node) => node.nodeType === Node.ELEMENT_NODE && node.tagName === "BR"
        );
    }

    /**
     * @param {SelectionData} selectionData
     */
    closeToolbar(selectionData = null, { force = false } = {}) {
        if (!this.overlay.isOpen) {
            return;
        }
        // TODO: refactor candidate : Remove data-prevent-closing-overlay
        const anchor = selectionData?.documentSelectionIsInEditable
            ? selectionData.editableSelection?.anchorNode
            : document.getSelection()?.anchorNode;
        const shouldPreventClosing =
            !force &&
            anchor?.closest?.("[data-prevent-closing-overlay]")?.dataset?.preventClosingOverlay ===
                "true";
        if (!shouldPreventClosing) {
            this.overlay.close();
            this.isToolbarExpanded = false;
            this.state.namespace = null;
        }
    }

    /**
     * @param {EditorSelection} selection
     * @param {Node[]} targetedNodes
     */
    updateButtonsStates(selection, targetedNodes) {
        const availableButtons = this.getAvailableButtonsSet(selection);
        this.state.buttonGroups = this.buttonGroups
            .map((group) => ({
                id: group.id,
                description: group.description,
                buttons: group.buttons
                    .filter((button) => availableButtons.has(button))
                    .map((button) => {
                        const description = button.description(selection, targetedNodes);
                        const isDisabled = !!button.isDisabled?.(selection, targetedNodes);
                        return {
                            id: button.id,
                            // A disabled button can't be used, so its shortcut is not shown.
                            description: isDisabled
                                ? description
                                : getShortcutTooltip(description, button.hotkey),
                            isDisabled,
                            ...(button.Component
                                ? pick(button, "Component", "props")
                                : {
                                      ...pick(
                                          button,
                                          "run",
                                          "icon",
                                          "iconClass",
                                          "text",
                                          "opensUi"
                                      ),
                                      // Buttons without `isActive` are not toggle buttons:
                                      // keep it undefined so that no `aria-pressed` is set.
                                      isActive: button.isActive
                                          ? !!button.isActive(selection, targetedNodes)
                                          : undefined,
                                  }),
                        };
                    }),
            }))
            // Filter out groups left empty
            .filter((group) => group.buttons.length > 0);
    }

    /**
     * Get the set of available buttons for the current namespace and selection.
     *
     * @param {EditorSelection} selection
     * @returns {Set<ToolbarButton>}
     */
    getAvailableButtonsSet(selection) {
        if (this.state.namespace === "compact") {
            return this.getAvailableButtonsCompact(selection);
        }
        const isAvailable = (button) => button.isAvailable(selection);
        return new Set(this.getButtonsForNamespace(this.state.namespace).filter(isAvailable));
    }

    /**
     * We only display the toolbar in its compact form if the expanded form is
     * larger than a threshold, and larger than the compact version itself.
     * Otherwise, we display the expanded toolbar directly.
     *
     * @param {EditorSelection} selection
     * @returns {Set<ToolbarButton>}
     */
    getAvailableButtonsCompact(selection) {
        const isAvailable = memoize((button) => button.isAvailable(selection));
        const compact = this.getButtonsForNamespace("compact").filter(isAvailable);
        const expanded = this.getButtonsForNamespace("expanded").filter(isAvailable);
        const shouldDisplayCompactToolbar =
            // Expanded version is big enough
            expanded.length >= MIN_SIZE_FOR_COMPACT &&
            // Expanded version is bigger than the compact version
            expanded.length > compact.length;
        if (shouldDisplayCompactToolbar) {
            return new Set(compact);
        }
        this.state.namespace = "expanded";
        return new Set(expanded);
    }
}

class MobileToolbarOverlay {
    constructor(editable) {
        this.isOpen = false;
        this.overlayId = `mobile_toolbar_${Math.random().toString(16).slice(2)}`;
        this.editable = editable;
    }

    open({ props }) {
        props.class = "shadow";
        props.editable = this.editable;
        if (!this.isOpen) {
            const modal = this.editable.closest(".o_modal_full");
            if (modal) {
                // Same height of the toolbar
                modal.style.paddingBottom = "40px";
            }
            registry.category("main_components").add(this.overlayId, {
                Component: ToolbarMobile,
                props,
            });
            this.isOpen = true;
        }
    }

    close() {
        const modal = this.editable.closest(".o_modal_full");
        if (modal) {
            removeStyle(modal, "padding-bottom");
        }
        registry.category("main_components").remove(this.overlayId, "MobileToolbar");
        this.isOpen = false;
    }
}
