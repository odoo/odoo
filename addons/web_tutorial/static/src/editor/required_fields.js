import { queryAll } from "@odoo/hoot-dom";
import { getFormRecord } from "@web_tutorial/displayed_views";

const { DateTime } = luxon;

/** The value filling a required field left empty, by type of field (not the relational ones) */
const FILLING_VALUES = {
    char: () => "test",
    date: () => DateTime.local().startOf("day"),
    datetime: () => DateTime.local(),
    float: () => 1,
    html: () => "test",
    integer: () => 1,
    monetary: () => 1,
    selection: (field) => field.selection[0]?.[0] ?? false,
    text: () => "test",
};

/**
 * Fills the required fields left empty of the form shown in the root, for
 * the steps replayed in the editor to save it (e.g. a button, or adding a
 * line saving the record first), but the field of the step
 * @param {ParentNode} root the document, or the dialog on top of the others
 * @param {import("@web_tutorial/tutorial/tutorial_step").TutorialStep} step
 */
export async function fillRequiredFields(root, step) {
    const record = getFormRecord(root);
    if (!record) {
        return;
    }
    const changes = {};
    const fieldEls = queryAll(".o_field_widget.o_required_modifier[name]:not(.o_field_x2many *)", {
        root,
        visible: true,
    });
    for (const el of fieldEls) {
        const name = el.getAttribute("name");
        const field = record.fields[name];
        const getValue = field && FILLING_VALUES[field.type];
        const isOfStep = step.type === "field" && step.name === name;
        if (getValue && !isOfStep && [false, null, undefined, ""].includes(record.data[name])) {
            changes[name] = getValue(field);
        }
    }
    if (Object.keys(changes).length) {
        await record.update(changes);
    }
}
