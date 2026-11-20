import { HighlightThemeRowPlugin } from "@html_builder/sidebar/highlight_theme_row_plugin";
import {
    Component,
    onMounted,
    onPatched,
    onWillDestroy,
    onWillUnmount,
    providePlugins,
    proxy,
    signal,
    t,
    useEffect,
    usePlugin,
    useProps,
} from "@odoo/owl";
import { useTransition } from "@web/core/transition";
import { uniqueId } from "@web/core/utils/functions";
import {
    basicContainerBuilderComponentProps,
    findPlugin,
    OptionsContainerPlugin,
    OptionsRowPlugin,
    useApplyVisibility,
    useBuilderComponent,
    useVisibilityObserver,
} from "../utils";
import { BuilderComponent } from "./builder_component";

const EXPAND_ANIMATION_DELAY = 150;
const HIGHLIGHT_DURATION = 2000;

export class BuilderRow extends Component {
    static template = "html_builder.BuilderRow";
    static components = { BuilderComponent };

    props = useProps({
        ...basicContainerBuilderComponentProps,
        label: t.string().optional(),
        tooltip: t.string().optional(),
        slots: t.object().optional(),
        level: t.number().optional(),
        expand: t.boolean().optional(false),
        initialExpandAnim: t.boolean().optional(),
        highlightId: t.string().optional(),
        extraLabelClass: t.string().optional(),
        observeCollapseContent: t.boolean().optional(false),
        disabled: t.boolean().optional(),
        fullRowToggler: t.boolean().optional(false),
    });

    rootRef = signal.ref();
    contentRef = signal.ref();
    collapseRef = signal.ref();
    collapseContentRef = signal.ref();

    setup() {
        useBuilderComponent(this.props);
        const container = findPlugin(OptionsContainerPlugin)?.container;
        if (container) {
            const row = {
                getLabel: () => this.props.label,
                getElement: this.rootRef,
                controls: new Set(),
            };
            container.rows.add(row);
            onWillDestroy(() => container.rows.delete(row));
            providePlugins([OptionsRowPlugin], { row });
        }
        const expand =
            this.props.expand ||
            (container && this.env.editor.shared.builderOptions.getOptionsDisplay().showAll);
        useVisibilityObserver(this.contentRef, useApplyVisibility(this.rootRef));

        if (this.props.highlightId) {
            this.targetRowId = usePlugin(HighlightThemeRowPlugin).targetRowId;
        }

        const highlight = !!this.props.highlightId && this.targetRowId() === this.props.highlightId;
        const expandAnim =
            this.props.initialExpandAnim || (highlight && !!this.props.slots.collapse);

        this.state = proxy({ expanded: expand });

        if (this.props.slots.collapse) {
            useVisibilityObserver(this.collapseContentRef, useApplyVisibility(this.collapseRef));

            this.collapseContentId = uniqueId("builder_collapse_content_");
        }

        let isMounted = false;
        let expandTimeout;

        onMounted(() => {
            if (expandAnim && !expand) {
                expandTimeout = setTimeout(() => {
                    this.toggleCollapseContent();
                    if (highlight) {
                        this.highlightRow();
                    }
                }, EXPAND_ANIMATION_DELAY);
            } else if (highlight) {
                this.highlightRow();
            }
        });
        onWillUnmount(() => clearTimeout(expandTimeout));

        this.transition = useTransition({
            initialVisibility: expand,
            leaveDuration: 350,
            name: "o_hb_collapse_content",
        });

        useEffect(() => {
            const expanded = this.state.expanded;
            const contentEl = this.collapseContentRef();
            if (!contentEl) {
                return;
            }
            const isFirstMount = !isMounted;
            isMounted = true;

            const setHeightAuto = () => {
                contentEl.style.height = "auto";
            };

            // Skip transition on first mount if expand=true.
            if (isFirstMount && expand) {
                setHeightAuto();
                return;
            }

            if (expanded) {
                contentEl.classList.remove("d-none");
                contentEl.style.height = "0px";
                void contentEl.offsetHeight; // force reflow
                contentEl.style.height = contentEl.scrollHeight + "px";
                contentEl.addEventListener("transitionend", setHeightAuto, { once: true });
                return () => contentEl.removeEventListener("transitionend", setHeightAuto);
            }
            // Collapse from current height to 0
            contentEl.style.height = contentEl.scrollHeight + "px";
            void contentEl.offsetHeight; // force reflow
            contentEl.style.height = "0px";
        });

        onMounted(() => refreshSublevelLines(this.rootRef()));
        onPatched(() => refreshSublevelLines(this.rootRef()));
    }

    getLevelClass() {
        return this.props.level ? `o_hb_row_sublevel o_hb_row_sublevel_${this.props.level}` : "";
    }

    onRowContentClick() {
        if (this.props.fullRowToggler) {
            this.toggleCollapseContent();
        }
    }

    toggleCollapseContent() {
        this.state.expanded = !this.state.expanded;
        this.transition.shouldMount = this.state.expanded;
    }

    highlightRow() {
        const rootEl = this.rootRef();
        rootEl.scrollIntoView({ behavior: "smooth", block: "center" });
        rootEl.classList.add("o_hb_row_highlight");
        // The highlight animation runs on the option containers, not on this
        // row, so the class is removed here instead of using an "animationend"
        // event listener.
        setTimeout(() => rootEl.classList.remove("o_hb_row_highlight"), HIGHLIGHT_DURATION);
        this.targetRowId.set(null);
    }

    get displayCollapseContent() {
        return this.transition.shouldMount || this.props.observeCollapseContent;
    }

    get collapseContentClass() {
        const isNotVisible = this.props.observeCollapseContent && !this.transition.shouldMount;
        return `${this.transition.className} ${isNotVisible ? "d-none" : ""}`;
    }
}

function refreshSublevelLines(rowEl) {
    const optionsContainerEl = rowEl?.closest(".o_hb_options_container");
    if (!optionsContainerEl) {
        return;
    }
    alignSublevelLines(optionsContainerEl);
}

// Recompute the vertical connector line for nested rows:
// - Clear any previous offset on all rows.
// - Skip hidden rows to avoid zero-size measurements.
// - When a row comes back to a shallower level after deeper rows, stretch its
//   line up to the last visible sibling of the same level.
function alignSublevelLines(optionsContainerEl) {
    const rowEls = [...optionsContainerEl.querySelectorAll(".o_hb_row")];
    if (!rowEls.length) {
        return;
    }
    const visibleRowEls = [];
    for (const rowEl of rowEls) {
        const labelEl = rowEl.querySelector(":scope > .o_hb_row_label");
        if (labelEl) {
            labelEl.style.removeProperty("--o-hb-row-sublevel-top");
        }
        if (getComputedStyle(rowEl).display !== "none") {
            visibleRowEls.push(rowEl);
        }
    }
    for (let index = 0; index < visibleRowEls.length; index++) {
        const rowEl = visibleRowEls[index];
        const level = getRowLevel(rowEl);
        if (!level) {
            continue;
        }
        const previousRowEl = visibleRowEls[index - 1];
        if (!previousRowEl || getRowLevel(previousRowEl) <= level) {
            continue;
        }
        for (let previousIndex = index - 1; previousIndex >= 0; previousIndex--) {
            if (getRowLevel(visibleRowEls[previousIndex]) === level) {
                // Stretch the line up to the previous sibling of the same level.
                applyLineOffset(rowEl, visibleRowEls[previousIndex]);
                break;
            }
        }
    }
}

function applyLineOffset(rowEl, previousRowEl) {
    const labelEl = rowEl.querySelector(":scope > .o_hb_row_label");
    const previousLabelEl = previousRowEl.querySelector(":scope > .o_hb_row_label");
    if (!labelEl || !previousLabelEl) {
        return;
    }
    const offset =
        previousLabelEl.getBoundingClientRect().bottom - labelEl.getBoundingClientRect().top;
    if (offset < 0) {
        labelEl.style.setProperty("--o-hb-row-sublevel-top", `${offset}px`);
    }
}

function getRowLevel(rowEl) {
    const sublevelClass = [...rowEl.classList].find((className) =>
        className.startsWith("o_hb_row_sublevel_")
    );
    if (!sublevelClass) {
        return 0;
    }
    return parseInt(sublevelClass.replace("o_hb_row_sublevel_", ""), 10) || 0;
}

export { refreshSublevelLines };
