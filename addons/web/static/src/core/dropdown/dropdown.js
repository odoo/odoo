import {
    Component,
    immediateEffect,
    onMounted,
    onWillDestroy,
    signal,
    t,
    untrack,
    useEffect,
    useProps,
    xml,
} from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { useDropdownGroup } from "@web/core/dropdown/_behaviours/dropdown_group_hook";
import { useDropdownNesting } from "@web/core/dropdown/_behaviours/dropdown_nesting";
import { DropdownPopover } from "@web/core/dropdown/_behaviours/dropdown_popover";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { useNavigation } from "@web/core/navigation/navigation";
import { usePopover } from "@web/core/popover/popover_hook";
import { mergeClasses } from "@web/core/utils/classname";
import { uniqueId } from "@web/core/utils/functions";
import { useService } from "@web/core/utils/hooks";
import { deepMerge } from "@web/core/utils/objects";
import { useLayoutEffect } from "@web/owl2/utils";

export function getFirstElementOfNode(node) {
    if (!node) {
        return null;
    }
    if (node.el) {
        return node.el.nodeType === Node.ELEMENT_NODE ? node.el : null;
    }
    if (node.bdom || node.child) {
        return getFirstElementOfNode(node.bdom || node.child);
    }
    if (node.children) {
        for (const child of node.children) {
            const el = getFirstElementOfNode(child);
            if (el) {
                return el;
            }
        }
    }
    return null;
}

/**
 * The Dropdown component allows to define a menu that will
 * show itself when a target is toggled.
 *
 * Items are defined using DropdownItems. Dropdowns are
 * also allowed as items to be able to create nested
 * dropdown menus.
 */
export const dropdownProps = {
    menuClass: t.any().optional(""),
    position: t.string().optional(),
    slots: t.object({
        default: t.any().optional(),
        content: t.any().optional(),
    }),

    items: t
        .array(
            t.object({
                label: t.string(),
                onSelected: t.function(),
                class: t.any().optional(),
            })
        )
        .optional(),

    disabled: t.boolean().optional(false),
    closeParents: t.boolean().optional(true),
    holdOnHover: t.boolean().optional(false),
    focusToggleOnClosed: t.boolean().optional(true),

    beforeOpen: t.function().optional(),
    onOpened: t.function().optional(),
    onStateChanged: t.function().optional(),

    /** Manual state handling, @see useDropdownState */
    state: t
        .object({
            isOpen: t.boolean(),
            close: t.function(),
            open: t.function(),
        })
        .optional(),
    manual: t.boolean().optional(),

    /** When true, do not add optional styling css classes on the target*/
    noClasses: t.boolean().optional(false),

    /**
     * Override the internal navigation hook options
     * @type {import("@web/core/navigation/navigation").NavigationOptions}
     */
    navigationOptions: t.object().optional({}),
    bottomSheet: t.boolean().optional(true),
};

export class Dropdown extends Component {
    static template = xml`<t t-call-slot="default"/>`;

    props = useProps(dropdownProps);

    // The menu element lives in the popover/bottom sheet, which fills this ref.
    // It is either owned by the parent (`menuRef` prop) or local.
    menuRef = useProps.static(
        "menuRef",
        t.signal(t.ref()).optional(() => signal.ref())
    );

    setup() {
        this.state = this.props.state || useDropdownState();
        this.menuId = uniqueId("o-dropdown-menu-");
        this.nesting = useDropdownNesting(this.state, {
            shouldCloseParents: () => this.props.closeParents,
        });
        this.group = useDropdownGroup(this.state);

        this.navigation = useNavigation(this.menuRef, {
            shouldRegisterHotkeys: false,
            isNavigationAvailable: () =>
                this.state.isOpen && this.activeEl === this.uiService.activeElement,
            getItems: () => {
                if (this.state.isOpen && this.menuRef()) {
                    return this.menuRef().querySelectorAll(
                        ":scope .o-navigable, :scope .o-dropdown"
                    );
                } else {
                    return [];
                }
            },
            // Using deepMerge allows to keep entries of both option.hotkeys
            ...deepMerge(this.nesting.navigationOptions, this.props.navigationOptions),
        });

        this.uiService = useService("ui");

        const options = this.getPopoverOptions();
        this.popover = usePopover(DropdownPopover, options);

        this.isMounted = false;
        onMounted(() => {
            this.isMounted = true;
            this.onStateChanged(this.state);
        });
        onWillDestroy(
            immediateEffect(() => {
                if (!this.isMounted) {
                    this.state.isOpen; // subscribe to signal
                    return;
                }
                this.onStateChanged(this.state);
            })
        );
        onWillDestroy(() => {
            this.isMounted = false;
        });

        useLayoutEffect(
            (target) => this.setTargetElement(target),
            () => [this.target]
        );
        useEffect(() => {
            if (this.props.disabled) {
                this.closePopover();
            }
        });
    }

    getPopoverOptions() {
        const getPosition = () => this.position;
        const options = {
            animation: false,
            arrow: false,
            closeOnClickAway: (target) => this.popoverCloseOnClickAway(target),
            closeOnEscape: false, // Handled via navigation and prevents closing root of nested dropdown
            holdOnHover: this.props.holdOnHover,
            onClose: () => this.state.close(),
            onPositioned: (el, solution) => this.onPositioned(el, solution),
            popoverClass: mergeClasses(
                "o-dropdown--menu dropdown-menu mx-0",
                { "o-dropdown--menu-submenu": this.hasParent },
                this.props.menuClass
            ),
            role: this.menuRole,
            get position() {
                return getPosition();
            },
            ref: this.menuRef,
            shrink: true,
            setActiveElement: false,
            withScope: true,
        };
        if (this.isBottomSheet) {
            Object.assign(options, {
                useBottomSheet: true,
                class: mergeClasses("o-dropdown--menu dropdown-menu show", this.props.menuClass),
            });
        }
        return options;
    }

    get isBottomSheet() {
        return hasTouch() && this.props.bottomSheet;
    }

    /** @type {string} */
    get position() {
        return this.props.position || (this.hasParent ? "right-start" : "bottom-start");
    }

    get hasParent() {
        return this.nesting.hasParent;
    }

    /** @type {string|undefined} */
    get menuRole() {
        return "menu";
    }

    /**
     * Id of the element the toggler controls while the menu is open.
     * @type {string}
     */
    get controlledId() {
        return this.menuRef().id;
    }

    /** @type {HTMLElement|null} */
    get target() {
        if (!this.isMounted) {
            return null;
        }
        const target = getFirstElementOfNode(this.__owl__.bdom);
        if (!target) {
            throw new Error(
                "Could not find a valid dropdown toggler, prefer a single html element and put any dynamic content inside of it."
            );
        }
        return target;
    }

    handleClick(event) {
        if (this.props.disabled) {
            return;
        }

        event.stopPropagation();
        if (this.state.isOpen && !this.hasParent) {
            this.state.close();
        } else {
            this.state.open();
        }
    }

    handleKeydown(event) {
        if (["ArrowDown", "ArrowUp"].includes(event.key) && !this.state.isOpen && !this.hasParent) {
            if (this.props.disabled) {
                return;
            }

            event.stopPropagation();
            this.state.open();
        }
    }

    handleMouseEnter() {
        if (this.props.disabled) {
            return;
        }

        if (this.hasParent || this.group.isOpen) {
            this.target.focus();
            this.state.open();
        }
    }

    onStateChanged(state) {
        if (state.isOpen) {
            this.openPopover();
        } else {
            this.closePopover();
        }
    }

    popoverCloseOnClickAway(target) {
        const rootNode = target.getRootNode();
        if (rootNode instanceof ShadowRoot) {
            target = rootNode.host;
        }
        if (!this.activeEl?.isConnected) {
            return true;
        }
        if (target.ownerDocument !== this.activeEl?.ownerDocument) {
            return true;
        }
        const targetActiveEl = this.uiService.getActiveElementOf(target);
        return targetActiveEl === this.activeEl || targetActiveEl?.contains(this.activeEl);
    }

    setTargetElement(target) {
        if (!target) {
            return;
        }

        target.ariaExpanded = false;
        if (!target.hasAttribute("aria-haspopup")) {
            target.ariaHasPopup = "menu";
        }
        const optionalClasses = [];
        const requiredClasses = [];
        optionalClasses.push("o-dropdown");

        if (this.hasParent) {
            requiredClasses.push("o-dropdown--has-parent");
        }

        const tagName = target.tagName.toLowerCase();
        if (!["input", "textarea", "table", "thead", "tbody", "tr", "th", "td"].includes(tagName)) {
            optionalClasses.push("dropdown-toggle");
            if (this.hasParent) {
                optionalClasses.push("o-dropdown-item", "dropdown-item");
                requiredClasses.push("o-navigable");

                if (!target.classList.contains("o-dropdown--no-caret")) {
                    requiredClasses.push("o-dropdown-caret");
                }
            }
        }

        target.classList.add(...requiredClasses);
        if (!this.props.noClasses) {
            target.classList.add(...optionalClasses);
        }

        this.defaultDirection = this.position.split("-")[0];
        this.setTargetDirectionClass(this.defaultDirection);

        const clickHandler = (ev) => this.handleClick(ev);
        const mouseEnterHandler = (ev) => this.handleMouseEnter(ev);
        const keydownHandler = (ev) => this.handleKeydown(ev);

        if (!this.props.manual) {
            target.addEventListener("click", clickHandler);
            target.addEventListener("mouseenter", mouseEnterHandler);
            target.addEventListener("keydown", keydownHandler);

            return () => {
                target.removeEventListener("click", clickHandler);
                target.removeEventListener("mouseenter", mouseEnterHandler);
                target.removeEventListener("keydown", keydownHandler);
            };
        }
    }

    onPositioned(el, { direction }) {
        this.setTargetDirectionClass(direction);
    }

    setTargetDirectionClass(direction) {
        if (!this.target || this.props.noClasses) {
            return;
        }
        const directionClasses = {
            bottom: "dropdown",
            top: "dropup",
            left: "dropstart",
            right: "dropend",
        };
        this.target.classList.remove(...Object.values(directionClasses));
        this.target.classList.add(directionClasses[direction]);
    }

    openPopover() {
        if (untrack(this.popover.isOpen) || !this.isMounted) {
            return;
        }
        if (!this.target || !this.target.isConnected) {
            this.state.close();
            return;
        }

        const props = {
            beforeOpen: () => this.props.beforeOpen?.(),
            onOpened: () => this.onOpened(),
            onClosed: () => this.onClosed(),
            items: this.props.items,
            slots: this.props.slots,
            nesting: this.nesting.current,
        };
        this.popover.open(this.target, props);
    }

    closePopover() {
        this.popover.close();
        if (this.props.focusToggleOnClosed && !this.isBottomSheet && !this.group.isInGroup) {
            this._focusedElBeforeOpen?.focus();
            this._focusedElBeforeOpen = undefined;
        }
    }

    onOpened() {
        this._focusedElBeforeOpen = document.activeElement;
        this.activeEl = this.uiService.activeElement;
        this.navigation.registerHotkeys();
        this.navigation.update();
        this.props.onOpened?.();
        this.props.onStateChanged?.(true);

        if (this.target) {
            this.target.ariaExpanded = true;
            this.target.classList.add("show");
        }

        const menuEl = this.menuRef();
        if (menuEl) {
            menuEl.id ||= this.menuId;
            this.target?.setAttribute("aria-controls", this.controlledId);
            this.observer = new MutationObserver(() => this.navigation.update());
            this.observer.observe(menuEl, {
                childList: true,
                subtree: true,
            });
        }
    }

    onClosed() {
        this.navigation.unregisterHotkeys();
        this.navigation.update();
        this.props.onStateChanged?.(false);
        delete this.activeEl;

        if (this.target) {
            this.target.ariaExpanded = false;
            this.target.removeAttribute("aria-controls");
            this.target.classList.remove("show");
            this.setTargetDirectionClass(this.defaultDirection);
        }

        if (this.observer) {
            this.observer.disconnect();
            this.observer = null;
        }
    }
}
