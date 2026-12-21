import { Component, signal, t, useListener, useProps } from "@odoo/owl";
import { Field } from "../fields/field";

/**
 * Records of a store as a table: one row per record, one column per field
 * node. The cells are readonly, except the ones of the row in edition of an
 * editable list: a click on a row edits it, a click outside the rows stops.
 *
 * It is the renderer of the list view, and the list of x2many fields.
 */
export class ListRenderer extends Component {
    static template = "web.next.ListRenderer";
    static components = { Field };

    props = useProps({
        /** records of a store */
        records: t.array(),
        /** @type {any} field nodes, see `FieldNode` */
        columns: t.array(),
        /** called with a record when its row is clicked */
        openRecord: t.function().optional(),
        editable: t.boolean().optional(false),
        /** adds a record, and returns it: "Add a line" */
        onAdd: t.function().optional(),
    });

    rootRef = signal.ref();
    /** the record of the row in edition */
    editedRecord = signal(null);

    setup() {
        // capture: before the click is handled, so that the added row stays
        // in edition
        useListener(window, "click", (ev) => this.onGlobalClick(ev), { capture: true });
    }

    /**
     * @param {any} record
     */
    onRowClick(record) {
        if (this.props.editable) {
            this.editedRecord.set(record);
        } else {
            this.props.openRecord?.(record);
        }
    }

    async add() {
        this.editedRecord.set(await this.props.onAdd());
    }

    /**
     * @param {MouseEvent} ev
     */
    onGlobalClick(ev) {
        const target = /** @type {HTMLElement} */ (ev.target);
        if (!this.rootRef()?.contains(target) || !target.closest(".o_data_row")) {
            this.editedRecord.set(null);
        }
    }
}
