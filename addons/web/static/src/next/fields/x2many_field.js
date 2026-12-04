import { Component, t } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { ListRenderer } from "../list_view/list_renderer";
import { createRecord } from "../rel_model/rel_model";
import { buildSpecification } from "../views/field_nodes";
import { fieldRegistry, useField } from "./field";

/**
 * The records of a one2many or a many2many, as a list: the columns are the
 * fields of the list sub-view of the field node. An editable list edits its
 * records in place, and adds new ones.
 */
export class X2ManyField extends Component {
    static template = "web.next.X2ManyField";
    static components = { ListRenderer };

    field = useField(t.array());
    orm = useService("orm");

    isEditable() {
        return !this.field.readonly && this.field.node.list.editable;
    }

    /**
     * Adds a new record, with its default values, at the end of the list.
     */
    async addRecord() {
        const { record, node } = this.field;
        const newRecord = await createRecord(
            this.orm,
            record.store,
            node.relation,
            buildSpecification(node.list.columns)
        );
        this.field.value.set([...this.field.value(), newRecord]);
        return newRecord;
    }
}

fieldRegistry.add("one2many", X2ManyField).add("many2many", X2ManyField);
