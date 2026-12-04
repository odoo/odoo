import { Component, t, useProps, xml } from "@odoo/owl";
import { Notebook } from "@web/core/notebook/notebook";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { ButtonBox } from "@web/views/form/button_box/button_box";
import { Field } from "../fields/field";

/**
 * Displays a record with the template compiled from the arch, see
 * `compileFormArch`: the whole form, or only its button box.
 */
export class FormRenderer extends Component {
    static template = xml`<t t-call="{{ this.props.template or this.props.archInfo.template }}"/>`;
    static components = { ButtonBox, Field, Notebook };

    props = useProps({
        /** a record of the store */
        record: t.object(),
        /** @type {any} see `FormArchInfo` */
        archInfo: t.object(),
        /** a template of the arch info, instead of the one of the form */
        template: t.string().optional(),
        /** applies the onchange of a field: `(record, fieldName) => ...` */
        onChange: t.function().optional(),
    });

    /**
     * @param {string} expr a modifier of the arch
     * @returns {boolean}
     */
    evaluate(expr) {
        return evaluateBooleanExpr(expr, this.evalContext());
    }

    /**
     * The values of the fields of the arch, as python expressions see them:
     * a relation is the id of its record, or the ids of its records.
     */
    evalContext() {
        const { record, archInfo } = this.props;
        /** @type {Record<string, any>} */
        const context = { id: typeof record.id === "number" ? record.id : false };
        for (const { name, type } of Object.values(archInfo.fieldNodes)) {
            const value = record[name]();
            if (type === "many2one") {
                context[name] = value ? value.id : false;
            } else if (type === "one2many" || type === "many2many") {
                context[name] = value.map((rec) => rec.id);
            } else {
                context[name] = value;
            }
        }
        return context;
    }
}
