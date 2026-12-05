import { getSectionRecords } from "@account/components/section_and_note_fields_backend/section_and_note_fields_backend";
import { SaleOrderFormStaticList } from "@sale/views/sale_order_form_view/sale_order_static_list";
import { x2ManyCommands } from "@web/core/orm_plugin";
import { patch } from "@web/core/utils/patch";

patch(SaleOrderFormStaticList.prototype, {
    _buildRecord(config, data, options) {
        options.adjustOptionalSection = this.adjustOptionalSection.bind(this);
        return super._buildRecord(config, data, options);
    },

    /**
     * Apply, in a single batch, the changes implied by setting the optional state of a
     * (sub)section, except the change of the (sub)section itself:
     * - its subsections are no longer optional, nor hide their prices or composition if it becomes
     *   optional;
     * - its product lines get a quantity of 0 when they become optional, or of 1 when they are no
     *   longer optional with a quantity of 0, along with the values of their onchange.
     *
     * @param {Record} sectionRecord
     * @param {boolean} isOptional - the new optional state of the (sub)section
     */
    async adjustOptionalSection(sectionRecord, isOptional) {
        const commands = [];
        const lineChanges = [];
        let isSubsectionOptional = false;
        for (const line of getSectionRecords(this, sectionRecord)) {
            if (line === sectionRecord) {
                continue;
            }
            if (this.isSubsection(line)) {
                isSubsectionOptional = line.data.is_optional;
                const changes = {
                    ...(isOptional && { collapse_composition: false, collapse_prices: false }),
                    ...(line.data.is_optional && { is_optional: false }),
                };
                if (Object.keys(changes).length) {
                    commands.push(x2ManyCommands.update(line.resId || line._virtualId, changes));
                }
            } else if (
                !line.data.display_type &&
                this.shouldPropagateQuantity(line, sectionRecord)
            ) {
                // The lines of an optional subsection are already optional
                if (isOptional && !isSubsectionOptional && line.data.product_uom_qty) {
                    lineChanges.push({ line, changes: { product_uom_qty: 0 } });
                } else if (!isOptional && !line.data.product_uom_qty) {
                    lineChanges.push({ line, changes: { product_uom_qty: 1 } });
                }
            }
        }
        if (lineChanges.length) {
            commands.push(...(await this._getOnchangeBatchCommands(lineChanges)));
        }
        if (commands.length) {
            await this._applyCommands(commands);
        }
    },
});
