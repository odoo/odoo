import { Component, onMounted, onWillUnmount, proxy, signal, t, useProps } from "@odoo/owl";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { BuilderComponent } from "./builder_component";
import { BuilderRow } from "./builder_row";

import { basicContainerBuilderComponentProps, useBuilderComponent } from "../utils";

export class BuilderSlidingPanel extends Component {
    static template = "html_builder.BuilderSlidingPanel";
    static components = { BuilderComponent, BuilderRow };

    props = useProps({
        ...basicContainerBuilderComponentProps,
        label: t.string(),
        extraClasses: t.string().optional(""),
        icon: t.string().optional(),
        fullHeight: t.boolean().optional(false),
        darkBackground: t.boolean().optional(false),
        openByDefault: t.boolean().optional(false),
        onClose: t.function().optional(),
    });

    slidingPanelRef = signal.ref();
    openButtonRef = signal.ref();

    setup() {
        useBuilderComponent(this.props);
        const { showAll } = this.env.editor.shared.builderOptions.getOptionsDisplay();
        this.state = proxy({
            optionContainerName: "",
            contentRendered: this.props.openByDefault || showAll,
        });
        onMounted(() => {
            const slidingPanelEl = this.slidingPanelRef();
            const optionsContainerEl = slidingPanelEl.closest("div.o_hb_options_container");
            this.state.optionContainerName = optionsContainerEl.dataset.containerTitle;
            optionsContainerEl.parentElement.append(slidingPanelEl);

            if (this.props.openByDefault) {
                this.showSlidingPanel();
            }
        });
        useHotkey("escape", this.hideSlidingPanel.bind(this), {
            isAvailable: () => !this.slidingPanelRef().classList.contains("d-none"),
        });
        onWillUnmount(() => {
            clearTimeout(this.updateDisplayTimeout);
            this.slidingPanelRef().remove();
        });
    }

    updateDisplay(className) {
        const slidingPanelEl = this.slidingPanelRef();
        if (!slidingPanelEl) {
            return;
        }
        slidingPanelEl.classList.remove(
            "d-none",
            "d-block",
            "o_hb_panel_slide_in",
            "o_hb_panel_slide_out"
        );
        slidingPanelEl.classList.add(className);
    }

    showSlidingPanel() {
        this.state.contentRendered = true;
        this.updateDisplay("o_hb_panel_slide_in");
        this.updateDisplayTimeout = setTimeout(() => this.updateDisplay("d-block"), 200);
    }

    hideSlidingPanel() {
        this.updateDisplay("o_hb_panel_slide_out");
        // We set a timeout slightly shorter than 200 because some flicker may
        // happen otherwise.
        this.updateDisplayTimeout = setTimeout(() => {
            this.updateDisplay("d-none");
            this.openButtonRef().focus();
            this.props.onClose?.();
        }, 180);
    }

    onBackdropClick(ev) {
        if (!this.props.fullHeight && ev.target === ev.currentTarget) {
            this.hideSlidingPanel();
        }
    }
}
