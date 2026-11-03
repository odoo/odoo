import { _t } from "@web/core/l10n/translation";
import { Component, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { TextInputPopup } from "@point_of_sale/app/components/popups/text_input_popup/text_input_popup";
import { useService } from "@web/core/utils/hooks";
import { hasTouch } from "@web/core/browser/feature_detection";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";

export class NoteButton extends Component {
    static template = "point_of_sale.NoteButton";
    props = useProps({
        icon: t.string().optional(),
        iconClass: t.string().optional(""),
        label: t.string(),
        class: t.string().optional(),
    });

    setup() {
        this.pos = usePos();
        this.ui = useService("ui");
        this.dialog = useService("dialog");
    }

    async onClick() {
        const selectedOrderline = this.pos.getOrder().getSelectedOrderline();
        const selectedNote = this.currentNote || "";
        const payload = await this.openTextInput(selectedNote);
        if (payload === undefined) {
            // Discarded: keep the current note untouched
            return;
        }
        if (selectedOrderline) {
            this.setChanges(selectedOrderline, payload);
        } else {
            const order = this.pos.getOrder();
            order.general_customer_note = payload;
        }
    }

    // Update line changes and set them
    async setChanges(selectedOrderline, payload) {
        const savedQuantity = selectedOrderline.prep_line_ids.reduce((totalQty, prepLine) => {
            totalQty += prepLine.quantity;
            return totalQty;
        }, 0);

        const qtyToAdd = selectedOrderline.qty - savedQuantity;
        if (savedQuantity > 0 && qtyToAdd > 0) {
            await this.pos.addLineToCurrentOrder({
                product_tmpl_id: selectedOrderline.product_id.product_tmpl_id,
                qty: qtyToAdd,
                [this.type === "internal" ? "note" : "customer_note"]: payload,
            });
            selectedOrderline.qty = savedQuantity;
            for (const line of selectedOrderline.combo_line_ids) {
                line.setQuantity(line.uiState.oldQty);
            }
        } else {
            this.setOrderlineNote(payload);
        }
    }

    async openTextInput(selectedNote) {
        const selectedLine = this.pos.getOrder().getSelectedOrderline();
        let buttons = [];
        if (this.type === "internal" || !selectedLine) {
            buttons = this.pos.models["pos.note"].readAll().map((note) => ({
                label: note.name,
                class: note.color ? `o_colorlist_item_color_${note.color}` : "",
            }));
        }

        const titlePrefix = selectedLine
            ? selectedLine.product_id.name + _t(": Add ")
            : _t("Add a ");
        return await makeAwaitable(this.dialog, TextInputPopup, {
            title: titlePrefix + this.props.label,
            buttons,
            rows: 4,
            startingValue: selectedNote,
            // avoid opening the virtual keyboard on tablets, it hides the note buttons
            autofocus: !hasTouch(),
            allowEmpty: true,
        });
    }

    get orderNote() {
        const order = this.pos.getOrder();
        return this.type === "internal"
            ? order.internal_note || ""
            : order.general_customer_note || "";
    }

    get orderlineNote() {
        const orderline = this.pos.getOrder().getSelectedOrderline();
        return this.type === "internal" ? orderline.getNote() : orderline.getCustomerNote();
    }

    get currentNote() {
        return this.pos.getOrder().getSelectedOrderline() ? this.orderlineNote : this.orderNote;
    }
    get type() {
        return "customer";
    }
    setOrderlineNote(value) {
        return this.pos.getOrder().getSelectedOrderline().setCustomerNote(value);
    }
}
export class InternalNoteButton extends NoteButton {
    static template = "point_of_sale.NoteButton";

    // Useful to handle name and color together for internal notes
    reframeNotes(payload) {
        const notesArray = [];
        for (const noteName of payload.split("\n")) {
            if (noteName.trim()) {
                const defaultNote = this.pos.models["pos.note"].find(
                    (note) => note.name === noteName
                );
                notesArray.push({
                    text: noteName,
                    colorIndex: defaultNote ? defaultNote.color : 0,
                });
            }
        }
        return JSON.stringify(notesArray);
    }

    get type() {
        return "internal";
    }

    async onClick() {
        const selectedOrderline = this.pos.getOrder().getSelectedOrderline();
        const selectedNote = JSON.parse(this.currentNote || null);
        const payload = await this.openTextInput(selectedNote?.map((n) => n.text).join("\n"));
        if (payload === undefined) {
            // Discarded: keep the current note untouched
            return;
        }
        const coloredNotes = payload ? this.reframeNotes(payload) : "";
        if (selectedOrderline) {
            this.setChanges(selectedOrderline, coloredNotes);
        } else {
            this.pos.getOrder().setInternalNote(coloredNotes);
        }
    }
    setOrderlineNote(value) {
        return this.pos.getOrder().getSelectedOrderline().setNote(value);
    }
}
