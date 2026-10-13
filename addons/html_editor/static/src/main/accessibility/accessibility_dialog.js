import { Component, onMounted, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

export class AccessibilityDialog extends Component {
    static template = "html_editor.AccessibilityDialog";
    static components = { Dialog };
    modalRef = signal.ref();
    props = useProps({
        shortcuts: t.array(t.object()),
        shorthands: t.array(t.object()),
        close: t.function(),
    });

    setup() {
        onMounted(() => {
            const modalEl = this.modalRef();
            modalEl.setAttribute("aria-labelledby", "o_accessibility_dialog_title");
            modalEl.setAttribute("aria-modal", "true");
        });
    }
}
