import { Component, t, usePlugin } from "@odoo/owl";
import { ListRenderer } from "../list_view/list_renderer";
import { RelModel } from "../rel_model/rel_model";
import { fieldRegistry, useField } from "./field";

/**
 * The records of a one2many or a many2many, as a list: the columns are the
 * fields of the list sub-view of the field node. An editable list edits its
 * records in place, and adds new ones through the `RelModel` of the view.
 */
export class X2ManyField extends Component {
    static template = "web.next.X2ManyField";
    static components = { ListRenderer };

    field = useField(t.array());
    model = usePlugin(RelModel);

    isEditable() {
        return !this.field.readonly && this.field.node.list.editable;
    }
}

fieldRegistry.add("one2many", X2ManyField).add("many2many", X2ManyField);
