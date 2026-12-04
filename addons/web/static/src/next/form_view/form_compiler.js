import { xml } from "@odoo/owl";
import { append, createElement, createTextNode, getTag } from "@web/core/utils/xml";
import { buildSpecification, parseFieldNode } from "../views/field_nodes";

/**
 * @typedef {import("../fields/field").FieldNode} FieldNode
 * @typedef {import("../rel_model/view_models").Specification} Specification
 * @typedef {import("../rel_model/view_models").RelatedModels} RelatedModels
 *
 * @typedef {{
 *  template: string;
 *  buttonBoxTemplate: string | null;
 *  fieldNodes: Record<string, FieldNode>;
 *  specification: Specification;
 * }} FormArchInfo
 */

/** @type {Record<string, string>} compiled template => name of the Owl template */
const templates = Object.create(null);

/**
 * Compiles a form arch into an Owl template for the form renderer, and
 * describes the fields it displays.
 *
 * In the template, `this` is the renderer: `this.props.record` is the record,
 * `this.props.archInfo.fieldNodes` the field nodes, and `this.evaluate(expr)`
 * evaluates a modifier (`invisible`, `readonly`) on the record.
 *
 * The button box is compiled into a template of its own: it goes in the
 * control panel.
 *
 * @param {Element} arch
 * @param {{ resModel: string; relatedModels: RelatedModels }} params
 * @returns {FormArchInfo}
 */
export function compileFormArch(arch, { resModel, relatedModels }) {
    const compiler = new FormCompiler(resModel, relatedModels);
    const template = toTemplate(compiler.compileForm(arch));
    const fieldNodes = compiler.fieldNodes;
    return {
        template,
        buttonBoxTemplate: compiler.buttonBox && toTemplate(compiler.buttonBox),
        fieldNodes,
        specification: buildSpecification(Object.values(fieldNodes)),
    };
}

/**
 * @param {Element} el
 * @returns {string} the name of the Owl template of the compiled element
 */
function toTemplate(el) {
    const compiled = el.outerHTML;
    // `xml` creates a new Owl template on each call: the same arch reuses it
    return (templates[compiled] ||= xml`${compiled}`);
}

/**
 * @param {string} str
 * @returns {string} a JS expression that evaluates to `str`
 */
function toStringExpression(str) {
    return JSON.stringify(str);
}

class FormCompiler {
    /** @type {Record<string, FieldNode>} */
    fieldNodes = {};
    /** @type {Record<string, number>} number of nodes of each field */
    fieldCounts = {};
    pageId = 0;
    /** @type {Element | null} the compiled button box, if any */
    buttonBox = null;

    /**
     * @param {string} resModel
     * @param {RelatedModels} relatedModels
     */
    constructor(resModel, relatedModels) {
        this.resModel = resModel;
        this.relatedModels = relatedModels;
    }

    /**
     * @param {Element} el
     * @returns {Element}
     */
    compileForm(el) {
        const children = [...el.childNodes];
        const sheetIndex = children.findIndex((child) => getTag(child, true) === "sheet");
        const form = createElement("div", {
            class:
                sheetIndex === -1
                    ? "o_form_renderer o_form_editable d-block o_form_nosheet"
                    : "o_form_renderer o_form_editable d-flex d-print-block flex-column",
        });
        if (sheetIndex === -1) {
            append(form, this.compileChildren(el));
            return form;
        }
        // what comes before the sheet goes in its background, above the sheet
        const sheet = this.compileSheet(children[sheetIndex]);
        sheet.prepend(...this.compileNodes(children.slice(0, sheetIndex)));
        append(form, sheet);
        append(form, this.compileNodes(children.slice(sheetIndex + 1)));
        return form;
    }

    /**
     * @param {Element} el
     * @returns {Node[]}
     */
    compileChildren(el) {
        return this.compileNodes([...el.childNodes]);
    }

    /**
     * @param {Node[]} nodes
     * @returns {Node[]}
     */
    compileNodes(nodes) {
        return nodes.map((node) => this.compileNode(node)).filter(Boolean);
    }

    /**
     * @param {Node} node
     * @returns {Node | null}
     */
    compileNode(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            return createTextNode(node.textContent);
        }
        if (node.nodeType !== Node.ELEMENT_NODE) {
            return null;
        }
        const el = /** @type {Element} */ (node);
        return this.applyInvisible(el, this.compileElement(el));
    }

    /**
     * @param {Element} el
     * @returns {Element | null}
     */
    compileElement(el) {
        switch (getTag(el, true)) {
            case "div":
                return el.getAttribute("name") === "button_box" && el.children.length
                    ? this.compileButtonBox(el)
                    : this.compileGenericNode(el);
            case "field":
                return this.compileField(el);
            case "group":
                return this.compileGroup(el);
            case "notebook":
                return this.compileNotebook(el);
            case "sheet":
                return this.compileSheet(el);
            default:
                return this.compileGenericNode(el);
        }
    }

    /**
     * Hides the compiled node of an element with an `invisible` modifier.
     *
     * @param {Element} el
     * @param {Element | null} compiled
     * @returns {Element | null}
     */
    applyInvisible(el, compiled) {
        const invisible = el.getAttribute("invisible");
        if (!compiled || !invisible || isFalse(invisible)) {
            return compiled;
        }
        if (isTrue(invisible)) {
            return null;
        }
        const wrapper = createElement("t", {
            "t-if": `!this.evaluate(${toStringExpression(invisible)})`,
        });
        return append(wrapper, compiled);
    }

    /**
     * Any other node is kept as it is, with its attributes. Tags are case
     * insensitive.
     *
     * @param {Element} el
     * @returns {Element}
     */
    compileGenericNode(el) {
        const compiled = createElement(el.nodeName.toLowerCase());
        for (const { name, value } of el.attributes) {
            compiled.setAttribute(name, value);
        }
        return append(compiled, this.compileChildren(el));
    }

    /**
     * @param {Element} el
     * @returns {Element}
     */
    compileField(el) {
        return this.createField(this.registerField(el), el);
    }

    /**
     * Describes a field node of the form, and gives it an id that is unique in
     * the arch: the one of its input, for its label.
     *
     * @param {Element} el
     * @returns {FieldNode}
     */
    registerField(el) {
        const node = parseFieldNode(el, this.resModel, this.relatedModels);
        node.id = `${node.name}_${(this.fieldCounts[node.name] ||= 0)}`;
        this.fieldCounts[node.name]++;
        this.fieldNodes[node.id] = node;
        return node;
    }

    /**
     * @param {FieldNode} node
     * @param {Element} el the field node of the arch
     * @returns {Element}
     */
    createField(node, el) {
        const field = createElement("Field", {
            id: toStringExpression(node.id),
            record: "this.props.record",
            node: `this.props.archInfo.fieldNodes[${toStringExpression(node.id)}]`,
            onChange: "this.props.onChange",
        });
        const readonly = el.getAttribute("readonly");
        if (readonly) {
            field.setAttribute("readonly", `this.evaluate(${toStringExpression(readonly)})`);
        }
        return field;
    }

    /**
     * A group of groups is an outer group: its groups are side by side. Any
     * other group is an inner group, with a label in front of each field.
     *
     * @param {Element} el
     * @returns {Element}
     */
    compileGroup(el) {
        const isOuterGroup = [...el.children].some((child) => getTag(child, true) === "group");
        return isOuterGroup ? this.compileOuterGroup(el) : this.compileInnerGroup(el);
    }

    /**
     * @param {Element} el
     * @returns {Element}
     */
    compileOuterGroup(el) {
        const group = this.createContainer(el, "o_group row align-items-start");
        const maxCols = parseInt(el.getAttribute("col") || "2", 10);
        const colClass = `col-lg-${Math.max(1, Math.round(12 / maxCols))}`;
        for (const child of el.children) {
            const compiled = this.compileElement(child);
            if (compiled) {
                compiled.classList.add(colClass);
                append(group, this.applyInvisible(child, compiled));
            }
        }
        return group;
    }

    /**
     * @param {Element} el
     * @returns {Element}
     */
    compileInnerGroup(el) {
        const group = this.createContainer(el, "o_inner_group grid");
        for (const child of el.children) {
            const isLabeledField =
                getTag(child, true) === "field" &&
                !["1", "True"].includes(child.getAttribute("nolabel"));
            if (!isLabeledField) {
                const compiled = this.compileElement(child);
                if (compiled) {
                    const cell = createElement("div", { class: "o_cell o_cell_custom" });
                    append(group, this.applyInvisible(child, append(cell, compiled)));
                }
                continue;
            }
            const node = this.registerField(child);
            const field = this.createField(node, child);
            const labelCell = createElement(
                "div",
                { class: "o_cell o_wrap_label text-break text-900" },
                [
                    createElement("label", { class: "o_form_label", for: node.id }, [
                        createTextNode(node.string),
                    ]),
                ]
            );
            if (node.type === "boolean") {
                // the checkbox stays next to its label, also on small screens
                const inputCell = createElement("div", {
                    class: "o_cell o_no_box o_wrap_input ms-auto ms-md-0",
                });
                const wrapper = createElement("div", {
                    class: "o_wrap_field_inline d-flex d-sm-contents",
                });
                append(wrapper, [labelCell, append(inputCell, field)]);
                append(group, this.applyInvisible(child, wrapper));
            } else {
                const inputCell = createElement("div", { class: "o_cell o_wrap_input text-break" });
                // the label and the input are hidden together
                const cells = append(createElement("t"), [labelCell, append(inputCell, field)]);
                append(group, this.applyInvisible(child, cells));
            }
        }
        return group;
    }

    /**
     * The button box is compiled apart, see `compileFormArch`: each child is a
     * slot of the `ButtonBox`, that shows what fits and puts the rest in a
     * dropdown.
     *
     * @param {Element} el
     * @returns {null}
     */
    compileButtonBox(el) {
        const buttonBox = createElement("ButtonBox");
        let slotId = 0;
        for (const child of el.children) {
            const invisible = child.getAttribute("invisible");
            if (isTrue(invisible)) {
                continue;
            }
            const slot = createElement("t", {
                "t-set-slot": `slot_${slotId++}`,
                isVisible:
                    invisible && !isFalse(invisible)
                        ? `!this.evaluate(${toStringExpression(invisible)})`
                        : "true",
            });
            const compiled = this.compileElement(child);
            if (getTag(child, true) === "button") {
                compiled.classList.add(
                    "oe_stat_button",
                    "btn",
                    "btn-outline-secondary",
                    "flex-grow-1",
                    "flex-lg-grow-0"
                );
            }
            append(buttonBox, append(slot, compiled));
        }
        this.buttonBox = this.applyInvisible(el, buttonBox);
        return null;
    }

    /**
     * @param {Element} el
     * @returns {Element}
     */
    compileNotebook(el) {
        const notebook = createElement("Notebook");
        if (el.hasAttribute("class")) {
            notebook.setAttribute("className", toStringExpression(el.getAttribute("class")));
        }
        for (const page of el.children) {
            if (getTag(page, true) !== "page") {
                continue;
            }
            const name = page.getAttribute("name") || "";
            const slot = createElement("t", {
                "t-set-slot": `page_${this.pageId++}`,
                title: toStringExpression(page.getAttribute("string") || name),
                name: toStringExpression(name),
                isVisible: "true",
            });
            if (page.hasAttribute("class")) {
                slot.setAttribute("className", toStringExpression(page.getAttribute("class")));
            }
            append(notebook, append(slot, this.compileChildren(page)));
        }
        return notebook;
    }

    /**
     * @param {Element} el
     * @returns {Element}
     */
    compileSheet(el) {
        const sheet = this.createContainer(el, "o_form_sheet position-relative");
        append(sheet, this.compileChildren(el));
        return createElement("div", { class: "o_form_sheet_bg" }, [sheet]);
    }

    /**
     * A `div` with the given classes, and the class and style of the node.
     *
     * @param {Element} el
     * @param {string} className
     * @returns {Element}
     */
    createContainer(el, className) {
        const div = createElement("div", { class: className });
        if (el.hasAttribute("class")) {
            div.setAttribute("class", `${className} ${el.getAttribute("class")}`);
        }
        if (el.hasAttribute("style")) {
            div.setAttribute("style", el.getAttribute("style"));
        }
        return div;
    }
}

/**
 * @param {string | null} value a modifier
 */
function isTrue(value) {
    return value === "1" || value === "True";
}

/**
 * @param {string | null} value a modifier
 */
function isFalse(value) {
    return value === "0" || value === "False";
}
