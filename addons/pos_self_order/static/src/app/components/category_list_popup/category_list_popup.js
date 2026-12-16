import { Component, useProps, signal, t, useListener } from "@odoo/owl";
import { useScrollShadow } from "@pos_self_order/app/hooks/use_scroll_shadow";

export class CategoryListPopup extends Component {
    static template = "pos_self_order.CategoryListPopup";
    props = useProps({
        close: t.function(),
        categories: t.object(),
        onCategorySelected: t.function(),
    });

    scrollContainerRef = signal.ref();

    setup() {
        this.scrollShadow = useScrollShadow(this.scrollContainerRef);
        useListener(window, "click", this.props.close);
    }

    selectCategory(cat) {
        this.props.close();
        this.props.onCategorySelected(cat);
    }
}
