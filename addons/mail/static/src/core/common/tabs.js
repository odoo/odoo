import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { propStatic, useChildRefs, usePropsPlus, useScrollState } from "@mail/utils/common/hooks";
import {
    Component,
    onMounted,
    onPatched,
    onWillUnmount,
    Portal,
    signal,
    t,
    useEffect,
    useOnChange,
    useProps,
} from "@odoo/owl";

export class Tabs extends Component {
    static template = "mail.Tabs";

    setup() {
        this.props = usePropsPlus({
            direction: t.selection(["h", "v"]).optional("v"),
            initialTabId: t.or([t.string(), t.number()]).optional(),
            /** Root element, either owned by the parent (`ref` prop) or local. */
            ref: propStatic(t.signal(t.ref()).optional(() => signal.ref())),
        });
        this.activeHeaderId = signal(this.props.initialTabId);
        this.headerRefs = useChildRefs();
        this.navRef = signal();
        this.scrollState = useScrollState(this.navRef);
        useAncestors({
            inTabs: {
                navRef: this.navRef,
                headerRefs: this.headerRefs,
                isActive: (id) => this.activeHeaderId() === id,
                setActiveTab: (id) => this.activeHeaderId.set(id),
            },
        });
        useEffect(() => {
            if (!this.headerRefs.has(this.activeHeaderId()) && this.headerRefs.size) {
                this.activeHeaderId.set(this.headerRefs.keys().next().value);
            }
        });
        // Center the initial tab once, as it can be beyond the visible headers. Centered rather
        // than at the nearest edge: the scroll buttons appear afterwards and shrink the headers,
        // which would hide a tab at the edge. Only the headers scroll, not their ancestors.
        let initialTabScrolled = this.props.initialTabId === undefined;
        useEffect(() => {
            if (initialTabScrolled) {
                return;
            }
            const headerEl = this.headerRefs.get(this.props.initialTabId)?.();
            const navEl = this.navRef();
            if (headerEl && navEl) {
                initialTabScrolled = true;
                const header = headerEl.getBoundingClientRect();
                const nav = navEl.getBoundingClientRect();
                if (this.props.direction === "v") {
                    navEl.scrollTop += header.top - nav.top - (nav.height - header.height) / 2;
                } else {
                    navEl.scrollLeft += header.left - nav.left - (nav.width - header.width) / 2;
                }
            }
        });
    }

    /**
     * Scrolls the tab navigation container by one full viewport (page/panel).
     *
     * @param {number} direction The direction to scroll (1 for forward, -1 for backward).
     */
    async scroll(direction) {
        const navEl = this.navRef();
        if (this.props.direction === "v") {
            navEl?.scrollBy({ top: navEl?.clientHeight * direction, behavior: "smooth" });
        } else {
            navEl?.scrollBy({ left: navEl?.clientWidth * direction, behavior: "smooth" });
        }
    }
}

/**
 * One tab inside the `Tabs` component. The `header` slot is rendered in the tabs' navbar
 * while the content is displayed in place when this tab is the active one.
 */
export class Tab extends Component {
    static template = "mail.Tab";
    static components = { Portal };

    setup() {
        super.setup(...arguments);
        this.ancestors = useAncestors();
        this.props = useProps({
            id: t.or([t.string(), t.number()]),
            title: t.string().optional(),
            onBecameVisible: t.function([]).optional(),
        });
        this.rootRef = signal();
        // tied to mount/unmount rather than setup/destroy, see `UseForwardRefsToParent`
        let registeredId;
        const unregisterHeader = () => {
            if (registeredId !== undefined) {
                this.ancestors.inTabs.headerRefs.delete(registeredId);
                registeredId = undefined;
            }
        };
        const registerHeader = () => {
            if (registeredId === this.props.id) {
                return;
            }
            unregisterHeader();
            registeredId = this.props.id;
            this.ancestors.inTabs.headerRefs.set(registeredId, this.rootRef);
        };
        onMounted(registerHeader);
        onPatched(registerHeader);
        onWillUnmount(unregisterHeader);
        useOnChange(
            () => [this.isActive],
            (active) => {
                if (active) {
                    this.props.onBecameVisible?.();
                }
            }
        );
    }

    onClick() {
        this.ancestors.inTabs.setActiveTab(this.props.id);
    }

    get isActive() {
        return this.ancestors.inTabs.isActive(this.props.id);
    }
}
