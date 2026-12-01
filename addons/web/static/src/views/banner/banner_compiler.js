import { append, createElement } from "@web/core/utils/xml";
import { CardCompiler } from "@web/views/card/card_compiler";
import { ViewCompiler } from "@web/views/view_compiler";
import { exprToBoolean } from "@web/core/utils/strings";

export class BannerCompiler extends ViewCompiler {
    setup() {
        this.compilers.unshift({
            selector: "button[filters],button[t-att-filters]",
            fn: this.compileFilterButton,
        });
        this.compilers.push({
            selector: "banner",
            fn: this.compileBanner,
            doNotCopyAttributes: true,
        });
    }

    compileBanner(el, params) {
        const compiled = createElement("t");
        for (const child of el.childNodes) {
            append(compiled, this.compileNode(child, params));
        }
        return compiled;
    }

    compileFilterButton(el, params) {
        const filters = el.hasAttribute("t-att-filters")
            ? el.getAttribute("t-att-filters")
            : JSON.stringify(el.getAttribute("filters"));
        const options = [`filters: ${filters}`];
        for (const attr of ["clear", "exclusive"]) {
            if (el.hasAttribute(attr)) {
                const value = el.getAttribute(attr);
                const option = attr === "clear" ? exprToBoolean(value, true) : value;
                options.push(`${attr}: ${JSON.stringify(option)}`);
            }
        }
        const compiled = this.compileGenericNode(el, params);
        for (const attr of ["filters", "t-att-filters", "clear", "exclusive"]) {
            compiled.removeAttribute(attr);
        }
        const active = `{{ __comp__.isActive(${filters}) ? "active" : "" }}`;
        compiled.setAttribute(
            "t-attf-class",
            `${compiled.getAttribute("t-attf-class") ?? ""} ${active}`.trim()
        );
        compiled.setAttribute(
            "t-on-click",
            `() => __comp__.onFilterClick({${options.join(", ")}})`
        );
        const hasFilters = `__comp__.hasFilters(${filters})`;
        const tIf = compiled.getAttribute("t-if");
        compiled.setAttribute("t-if", tIf ? `(${tIf}) and ${hasFilters}` : hasFilters);
        return compiled;
    }
}
BannerCompiler.OWL_DIRECTIVE_WHITELIST = CardCompiler.OWL_DIRECTIVE_WHITELIST;
