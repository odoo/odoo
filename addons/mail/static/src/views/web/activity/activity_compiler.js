import { createElement, extractAttributes } from "@web/core/utils/xml";
import { toAttributeExpression, ViewCompiler } from "@web/views/view_compiler";
import { toStringExpression } from "@web/views/utils";

export class ActivityCompiler extends ViewCompiler {
    /**
     * @override
     */
    compileField(el, params) {
        let compiled;
        if (el.hasAttribute("widget")) {
            compiled = super.compileField(el, params);
        } else {
            // fields without a specified widget are rendered as simple spans in activity records
            compiled = createElement("div", {
                "t-out": `record["${el.getAttribute("name")}"].value`,
            });
        }
        const classNames = [];
        const { bold, display, muted } = extractAttributes(el, ["bold", "display", "muted"]);
        if (display === "right") {
            classNames.push("float-end");
        }
        if (display === "full") {
            classNames.push("d-block", "text-truncate");
        } else {
            classNames.push("d-inline-block");
        }
        if (bold) {
            classNames.push("fw-bold");
        }
        if (muted) {
            classNames.push("text-muted");
        }
        if (classNames.length > 0) {
            const clsFormatted = el.hasAttribute("widget")
                ? toStringExpression(classNames.join(" "))
                : classNames.join(" ");
            compiled.setAttribute("class", clsFormatted);
        }

        const attrsParts = [];
        for (const { name, value } of el.attributes) {
            const [attr, expr] = toAttributeExpression(name, value);
            if (!attr.startsWith("t-")) {
                attrsParts.push(`'${attr}':"" + ${expr}`);
            } else if (!attr.startsWith("t-att")) {
                compiled.setAttribute(name, value);
                attrsParts.push(`'${name}':${value}`);
            } else if (el.hasAttribute("widget")) {
                throw new Error("t-att on <field> nodes is not supported");
            }
        }
        if (el.hasAttribute("widget")) {
            compiled.setAttribute("attrs", `{${attrsParts.join(",")}}`);
        }

        return compiled;
    }
}

ActivityCompiler.OWL_DIRECTIVE_WHITELIST = [
    ...ViewCompiler.OWL_DIRECTIVE_WHITELIST,
    "t-name",
    "t-esc",
    "t-out",
    "t-set",
    "t-value",
    "t-if",
    "t-else",
    "t-elif",
    "t-foreach",
    "t-as",
    "t-key",
    "t-att.*",
    "t-call",
    "t-translation",
];
