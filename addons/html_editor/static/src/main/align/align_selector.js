import { Component, computed, proxy, signal, t, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { PreviewableDropdownItem } from "@html_editor/main/toolbar/previewable_dropdown_item";
import { getToolbarAriaLabel, toolbarButtonProps } from "@html_editor/main/toolbar/toolbar";
import {
    useDropdownAutoVisibility,
    useHorizontalToolbarDropdown,
    useToolbarDropdownPreview,
    useKeyboardFocusTooltip,
    useToolbarDropdownFocus,
} from "@html_editor/toolbar_dropdown_hook";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";

export class AlignSelector extends Component {
    static template = "html_editor.AlignSelector";
    props = useProps({
        getItems: t.function(),
        getDisplay: t.function(),
        focusEditable: t.function(),
        previewableOperation: t.object(),
        ...toolbarButtonProps,
    });
    static components = { Dropdown, PreviewableDropdownItem };

    alignSelector = signal.ref();

    setup() {
        this.items = this.props.getItems();
        this.state = proxy(this.props.getDisplay());
        this.menuRef = signal.ref();
        this.navigationOptions = useHorizontalToolbarDropdown(this.menuRef);
        this.dropdown = useDropdownState();
        useToolbarDropdownFocus(this.dropdown, this.alignSelector, this.menuRef);
        useDropdownAutoVisibility(this.env.overlayState, this.menuRef);
        this.preview = useToolbarDropdownPreview({
            dropdown: this.dropdown,
            menuRef: this.menuRef,
            previewableOperation: this.props.previewableOperation,
        });
        useKeyboardFocusTooltip(this.menuRef);
    }

    ariaLabel = computed(() => {
        const currentItem = this.items.find((item) => item.icon === this.state.displayName);
        return getToolbarAriaLabel(this.props.title, currentItem?.description);
    });

    onSelected(item) {
        this.preview.commit(item);
        this.props.focusEditable();
    }
}
