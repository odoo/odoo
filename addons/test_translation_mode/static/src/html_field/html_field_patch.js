import { markup, onMounted, onPatched } from "@odoo/owl";
import { getFirstElementOfNode } from "@web/core/dropdown/dropdown";
import { patch } from "@web/core/utils/patch";
import { MARKER_PATTERN } from "../core/markers";
import { translateMode } from "../core/mode";
import { FIELD_MARKERS_ATTRIBUTE } from "../scan/scan";
import { whenModuleLoaded } from "../core/module_utils";

/**
 * The markers at the start of a value. They mark the terms that the value is as a whole,
 * e.g. the body of an email template.
 */
const LEADING_MARKERS_RE = new RegExp(`^(?:${MARKER_PATTERN})+`, "u");

/**
 * @param {string | object | false} value a string or markup, or false when empty
 * @returns {[string, string]} the markers at the start of the value, and the rest
 */
function splitLeadingMarkers(value) {
    const text = value ? String(value) : "";
    const markers = LEADING_MARKERS_RE.exec(text)?.[0] || "";
    return [markers, text.slice(markers.length)];
}

/**
 * HTML fields translated as a whole (e.g. the body of email templates) are marked at the start of
 * their value. In the editor, that marker would be an empty line of its own,
 * the only part of the field holding the term (and it could be saved with the field).
 * It is moved to an attribute of the field element instead, so the whole field holds the term.
 *
 * HtmlField is patched because it offers no way to change the value shown,
 * and this module doesn't depend on html_editor (see whenModuleLoaded).
 */
whenModuleLoaded("@html_editor/fields/html_field", ({ HtmlField }) => {
    patch(HtmlField.prototype, {
        setup() {
            super.setup(...arguments);
            if (translateMode.active) {
                const expose = () => this._exposeFieldMarkers();
                onMounted(expose);
                onPatched(expose);
            }
        },

        /** The value shown in the editor, without its leading markers. */
        get value() {
            const value = super.value;
            if (!translateMode.active) {
                return value;
            }
            const [markers, rest] = splitLeadingMarkers(value);
            if (!markers) {
                return value;
            }
            // rest is the value, already markup, without the invisible markers at its start.
            return typeof value === "string" ? rest : markup(rest);
        },

        /** Put the leading markers of the value on the field element. */
        _exposeFieldMarkers() {
            // HtmlField keeps no ref to its root element, so it is found as in Dropdown.
            const el = getFirstElementOfNode(this.__owl__.bdom);
            const fieldEl = el?.closest(".o_field_widget") || el;
            if (!fieldEl) {
                return;
            }
            const [markers] = splitLeadingMarkers(this.props.record.data[this.props.name]);
            if (markers) {
                fieldEl.setAttribute(FIELD_MARKERS_ATTRIBUTE, markers);
            } else {
                fieldEl.removeAttribute(FIELD_MARKERS_ATTRIBUTE);
            }
        },
    });
});
