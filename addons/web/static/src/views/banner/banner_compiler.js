import { append, createElement } from "@web/core/utils/xml";
import { CardCompiler } from "@web/views/card/card_compiler";
import { ViewCompiler } from "@web/views/view_compiler";
import { exprToBoolean } from "@web/core/utils/strings";

export class BannerCompiler extends ViewCompiler {
    setup() {
        this.compilers.unshift(
            { selector: "[filters],[t-att-filters]", fn: this.compileFilterElement },
            { selector: "[do_action]", fn: this.compileDoActionElement },
            { selector: "[toggle]", fn: this.compileToggleElement }
        );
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

    compileFilterElement(el, params) {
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
        return compiled;
    }

    compileDoActionElement(el, params) {
        const compiled = this.compileGenericNode(el, params);
        compiled.removeAttribute("do_action");
        compiled.setAttribute(
            "t-custom-click",
            `(ev, newWindow) => __comp__.onDoAction(${el.getAttribute("do_action")}, newWindow)`
        );
        return compiled;
    }

    compileToggleElement(el, params) {
        const compiled = this.compileGenericNode(el, params);
        compiled.removeAttribute("toggle");
        compiled.setAttribute(
            "t-on-click",
            `() => __comp__.onToggle(${JSON.stringify(el.getAttribute("toggle"))})`
        );
        return compiled;
    }

    compileWidget(el) {
        const widget = createElement("BannerWidget", {
            widgetInfo: `__comp__.bannerArchInfo.widgetNodes['${el.getAttribute("widget_id")}']`,
        });
        if (el.hasAttribute("props")) {
            widget.setAttribute("dynamicProps", el.getAttribute("props"));
        }
        return widget;
    }
}
BannerCompiler.OWL_DIRECTIVE_WHITELIST = CardCompiler.OWL_DIRECTIVE_WHITELIST;
