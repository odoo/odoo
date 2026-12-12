import {
    getSectionRecords,
    DISPLAY_TYPES,
} from "@account/components/section_and_note_fields_backend/section_and_note_fields_backend";
import { SectionLineRecord } from "@sale/js/section_line_record/section_line_record";
import { x2ManyCommands } from "@web/core/orm_plugin";
import { StaticList } from "@web/model/relational_model/static_list";
import { getFieldsSpec } from "@web/model/relational_model/utils";

export class SaleOrderFormStaticList extends StaticList {
    _buildRecord(config, data, options) {
        if (this.resModel === "sale.order.line") {
            options.adjustSectionQuantities = this.adjustSectionQuantities.bind(this);
            return new SectionLineRecord(this.model, config, data, options);
        }
        return super._buildRecord(config, data, options);
    }

    isSection(record) {
        return [DISPLAY_TYPES.SECTION, DISPLAY_TYPES.SUBSECTION].includes(record.data.display_type);
    }

    isNote(record) {
        return record.data.display_type === DISPLAY_TYPES.NOTE;
    }

    isSubsection(record) {
        return record.data.display_type === DISPLAY_TYPES.SUBSECTION;
    }

    isComboItem(record) {
        return !!record.data.combo_item_id;
    }

    async adjustSectionQuantities(record, ratio, changes) {
        if (ratio === 1) {
            return false;
        }

        const sectionLines = getSectionRecords(this, record, this.isSubsection(record)).filter(
            (line) => this.shouldPropagateQuantity(line, record)
        );

        if (!sectionLines.length) {
            return false;
        }

        const lineChanges = sectionLines.map((line) => {
            const qtyField = this.isSection(line) ? "section_qty" : "product_uom_qty";
            return { line, changes: { [qtyField]: line.data[qtyField] * ratio } };
        });
        await this._applyCommands(await this._getOnchangeBatchCommands(lineChanges));
        return true;
    }

    /**
     * Run the onchange of several lines in a single server call, and return the commands applying
     * the given changes on the lines along with their resulting onchange values.
     *
     * Each line is sent to `sale.order.line.onchange_batch` with its current changes, the values of
     * its order and the given changes, which are marked as modified to trigger their onchange,
     * e.g. the prices of a line following a change of its quantity. Onchange warnings are
     * displayed.
     *
     * Nothing is applied on the lines: the caller applies the returned commands, possibly in a
     * single `_applyCommands` with its other changes, so that the list is only rendered once.
     *
     * @param {{ line: Record, changes: Object }[]} lineChanges - the changes of each line, e.g.
     *  `[{ line, changes: { product_uom_qty: 0 } }]`
     * @returns {Promise<Array>} x2many update commands: those of the given changes, followed by
     *  those of the onchange values of the lines
     */
    async _getOnchangeBatchCommands(lineChanges) {
        const commands = [];
        const orderValues = {
            ...this._parent._getChanges(),
            ...(!this._parent.isNew && { id: this._parent.resId }),
        };
        const recordsList = [];
        for (const { line, changes } of lineChanges) {
            commands.push(x2ManyCommands.update(line.resId || line._virtualId, changes));
            recordsList.push({
                id: line.resId || false,
                values: { ...line._getChanges(), order_id: orderValues, ...changes },
                field_names: Object.keys(changes),
                virtual_id: line._virtualId,
            });
        }

        const fieldsSpec = getFieldsSpec(this.activeFields, this.fields, this.evalContext, {
            withInvisible: true,
        });
        const responses = await this.model.orm.call("sale.order.line", "onchange_batch", [
            recordsList,
            fieldsSpec,
        ]);

        debugger;

        for (const { id, virtual_id, result } of responses) {
            if (result.warning) {
                this.model._displayOnchangeWarning(result.warning);
            }
            if (result.value) {
                commands.push(x2ManyCommands.update(id || virtual_id, result.value));
            }
        }
        return commands;
    }

    shouldPropagateQuantity(line, sectionRecord) {
        return !this.isNote(line) && !this.isComboItem(line) && line !== sectionRecord;
    }
}
