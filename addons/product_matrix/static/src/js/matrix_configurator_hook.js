import { useService } from "@web/core/utils/hooks";
import { ProductMatrixDialog } from "./product_matrix_dialog";

export function useMatrixConfigurator() {
    const dialog = useService("dialog");

    const openDialog = (
        rootRecord, jsonInfo, productTemplate, editedCellAttributes, defaultSequence
    ) => {
        const infos = JSON.parse(jsonInfo);
        dialog.add(ProductMatrixDialog, {
            header: infos.header,
            rows: infos.matrix,
            dialogTitle: productTemplate.display_name,
            editedCellAttributes: editedCellAttributes.toString(),
            product_template_id: productTemplate.id,
            record: rootRecord,
            defaultSequence,
        });
    };

    /**
     * @param {Object} record The line used to open the matrix.
     * @param {boolean} edit Whether an existing line is being edited.
     * @param {number[]} [ptavIds] When not editing, the combination of the cell to focus
     *     (e.g. the variant found by barcode).
     */
    const open = async (record, edit, ptavIds = []) => {
        const rootRecord = record.model.root;

        const defaultSequence = record.data.sequence;

        // fetch matrix information from server;
        await rootRecord.update({
            grid_product_tmpl_id: record.data.product_template_id,
        });

        const updatedLineAttributes = edit ? [] : [...ptavIds];
        if (edit) {
            // provide attributes of edited line to automatically focus on matching cell in the matrix
            for (const ptnvav of record.data.product_no_variant_attribute_value_ids.records) {
                updatedLineAttributes.push(ptnvav.resId);
            }
            for (const ptav of record.data.product_template_attribute_value_ids.records) {
                updatedLineAttributes.push(ptav.resId);
            }
            updatedLineAttributes.sort((a, b) => a - b);
        }

        openDialog(
            rootRecord,
            rootRecord.data.grid,
            record.data.product_template_id,
            updatedLineAttributes,
            defaultSequence,
        );

        if (!edit) {
            // remove new line used to open the matrix
            rootRecord.data.order_line.delete(record);
        }
    };

    return { open };
}
