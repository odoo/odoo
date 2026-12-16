import { Component, onMounted, onPatched, useProps, signal, t } from "@odoo/owl";
import { useHorizontalScrollShadow } from "@pos_self_order/app/hooks/use_horizontal_scroll_shadow";
import { useDraggableScroll } from "@pos_self_order/app/hooks/use_draggable_scroll";
import { scrollItemIntoViewX } from "../../utils/scroll";

export class Stepper extends Component {
    static template = "pos_self_order.stepper";
    props = useProps({
        steps: t.array(),
        selectedStep: t.object().optional(),
        onStepClicked: t.function(),
    });

    containerRef = signal.ref();
    scrollContainerRef = signal.ref();

    setup() {
        useHorizontalScrollShadow(this.scrollContainerRef, this.containerRef);
        useDraggableScroll(this.scrollContainerRef);

        onMounted(() => {
            this.ensureStepVisible();
        });

        onPatched(() => {
            this.ensureStepVisible();
        });
    }

    ensureStepVisible() {
        if (!this.scrollContainerRef() || !this.props.selectedStep) {
            return;
        }
        const scrollEl = this.scrollContainerRef();
        scrollItemIntoViewX(scrollEl, `[data-stepper="${this.props.selectedStep.id}"]`, {
            edgePadding: 20,
            minRightGap: scrollEl.offsetWidth / 3,
        });
    }
}
