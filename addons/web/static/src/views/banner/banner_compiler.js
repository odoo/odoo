import { append, createElement } from "@web/core/utils/xml";
import { CardCompiler } from "@web/views/card/card_compiler";
import { ViewCompiler } from "@web/views/view_compiler";

export class BannerCompiler extends ViewCompiler {
    setup() {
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
}
BannerCompiler.OWL_DIRECTIVE_WHITELIST = CardCompiler.OWL_DIRECTIVE_WHITELIST;
