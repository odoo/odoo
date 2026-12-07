import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { patch } from "@web/core/utils/patch";
import { ListRenderer } from "@web/views/list/list_renderer";

// Columns to focus on the copied line, in order of preference.
const FOCUS_COLUMNS = ["debit", "credit", "quantity", "price_unit"];

patch(ListRenderer.prototype, {
    /**
     * Ctrl+D duplicates a line:
     * - in the Invoice Lines tab of an invoice/bill (invoice_line_ids);
     * - in the Journal Items tab of a manual journal entry only (line_ids). On an
     *   invoice, the Journal Items lines are derived from the invoice lines and
     *   must not be duplicated there.
     */
    get canDuplicateMoveLine() {
        const list = this.props.list;
        if (list.resModel !== "account.move.line" || this.props.readonly) {
            return false;
        }
        const field = this.props.nestedKeyOptionalFieldsData?.field;
        const moveType = list.evalContext.parent?.move_type;
        return field === "invoice_line_ids" || (field === "line_ids" && moveType === "entry");
    },

    isDuplicableMoveLine(record) {
        return this.canDuplicateMoveLine && record?.data.display_type === "product";
    },

    /**
     * Lists without a handle field (Journal Items of an entry) are not
     * resequenced by the framework, and their lines usually all share sequence
     * 100, so the saved order (sequence, id) may differ from the order on
     * screen. Give the lines distinct sequences with a gap, so that the copy
     * can be put right after the original.
     */
    async spaceOutSequences(list) {
        let previous = -Infinity;
        for (const record of list.records) {
            const sequence = Math.max(record.data.sequence, previous + 2);
            if (sequence !== record.data.sequence) {
                await record.update({ sequence });
            }
            previous = sequence;
        }
    },

    async duplicateMoveLine(record) {
        const list = this.props.list;
        if (!(await list.leaveEditMode())) {
            return;
        }
        // Leaving edit mode drops a new line that is still empty.
        const index = list.records.indexOf(record);
        if (index === -1) {
            return;
        }
        // Invisible fields are not copied unless forced (e.g. sequence is hidden).
        const copyFields = ["product_id", "analytic_distribution", "tax_ids", "sequence"];
        let lineToEdit;
        if (list.handleField) {
            await list.duplicateRecords([record], { targetIndex: index + 1, copyFields });
            lineToEdit = list.records[index + 1];
        } else {
            await this.spaceOutSequences(list);
            const before = new Set(list.records);
            await list.duplicateRecords([record], { copyFields });
            const copy = list.records.find((r) => !before.has(r));
            if (!copy) {
                return;
            }
            // The copy has the same sequence as the original and sits right
            // next to it. Whichever is lower on screen gets sequence + 1 and is
            // the one edited, so that what is on screen matches what is saved.
            const [upper, lower] =
                list.records.indexOf(copy) < list.records.indexOf(record)
                    ? [copy, record]
                    : [record, copy];
            await lower.update({ sequence: upper.data.sequence + 1 });
            lineToEdit = lower;
        }
        const column = this.columns.find((col) => FOCUS_COLUMNS.includes(col.name));
        if (column) {
            this.cellToFocus = { column, forward: true, record: lineToEdit };
        }
        await list.enterEditMode(lineToEdit);
    },

    onCellKeydown(ev, group = null, record = null) {
        if (getActiveHotkey(ev) === "control+d" && this.isDuplicableMoveLine(record)) {
            // Also prevents the browser "bookmark" shortcut.
            ev.preventDefault();
            ev.stopPropagation();
            this.duplicateMoveLine(record);
            return;
        }
        return super.onCellKeydown(...arguments);
    },
});
