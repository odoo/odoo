import { useOperation } from "@html_builder/core/operation_plugin";
import { useDomState } from "@html_builder/core/utils";
import { Component, useProps, t } from "@odoo/owl";

export class CardSliderItemHeaderMiddleButtons extends Component {
    static template = "website.CardSliderItemHeaderMiddleButtons";
    props = useProps({
        addItem: t.function(),
        removeItem: t.function(),
        slide: t.function(),
    });

    setup() {
        this.callOperation = useOperation();
        this.state = useDomState((cardEl) => {
            const itemsNumber = cardEl.closest(".s_card_slider_inner").children.length;
            return {
                hasMultiItems: itemsNumber > 1,
            };
        });
    }

    slide(direction) {
        if (this.state.hasMultiItems) {
            // Only the selection changes (no DOM mutation), so there is no
            // history step to commit: queue it after the pending operations.
            this.env.editor.shared.operation.next(() =>
                this.props.slide(this.env.getEditingElement(), direction)
            );
        }
    }

    addSlide() {
        this.callOperation(async () => {
            await this.props.addItem(this.env.getEditingElement());
        });
    }

    removeSlide() {
        if (this.state.hasMultiItems) {
            this.callOperation(() => this.props.removeItem(this.env.getEditingElement()));
        }
    }
}
