import { Plugin } from "@mail/convert_inline/plugin";
import { registry } from "@web/core/registry";
import { withSequence } from "@html_editor/utils/resource";
import { isTableCell } from "@html_editor/utils/dom_info";
import {
    ALLOWED_CSS_DISPLAY_VALUES,
    BLOCKED_CSS_POSITION_VALUES,
    BLOCKED_PSEUDO_CLASSES,
    DIMENSIONS,
    INDIRECT_CSS_PROPERTY_VALUES,
} from "@mail/convert_inline/core/utils";
import { StyleInfo } from "@mail/convert_inline/core/style_models";

// TODO EGGMAIL: investigate if some more node should bypass the invisible rule
const ALLOWED_IF_INVISIBLE_ELEMENT = new Set(["BR", "T"]);
const { DESKTOP, MOBILE } = DIMENSIONS;

export class FilterContentPlugin extends Plugin {
    static id = "filterContent";
    static dependencies = [
        "border",
        "math",
        "measurementSnapshot",
        "responsiveBlock",
        "rules",
        "spacing",
        "style",
        "referenceNode",
    ];
    static shared = ["provideTextAndFontStyleRules"];
    resources = {
        attribute_rules_processors: this.provideAttributeRules.bind(this),
        element_layout_analysis_processors: [
            withSequence(1, this.analyzeParentMergeability.bind(this)),
        ],
        style_rules_processors: this.provideStyleRules.bind(this),
        is_blocked_rule_selector_predicates: this.blockUserContextSelectors.bind(this),
        should_discard_reference_node_predicates: [
            this.isInvisible.bind(this),
            this.isPositionAbsolute.bind(this),
        ],
        reference_node_tag_name_processors: this.defineEffectiveTagName.bind(this),
        fix_raw_style_values_handlers: [
            // Before a handler replaces the property (e.g. border-inline)
            withSequence(1, this.fixTranslucentColor.bind(this)),
            this.fixTextDecorationLine.bind(this),
        ],
    };

    analyzeParentMergeability(defaultEmailNodeArguments, { referenceNode, parentEmailNode }) {
        const { analysis } = defaultEmailNodeArguments;
        const node = referenceNode;
        let parentNode;
        if (
            !parentEmailNode ||
            parentEmailNode.referenceNodes.length === 0 ||
            !this.isBlock(node) ||
            // TODO EGGMAIL: arbitrary choice to take the lastReferenceNode to motivate
            !this.isBlock((parentNode = parentEmailNode.lastReferenceNode)) ||
            // TODO EGGMAIL: make a mergeable nodes names resource
            (parentNode.nodeName !== "DIV" && parentNode.nodeName !== "SECTION")
        ) {
            analysis.buildDirectives.canParentMerge = false;
            return defaultEmailNodeArguments;
        }
        const mobileParentBlock = this.getLayoutBlock(parentNode, MOBILE);
        const mobileBlock = this.getLayoutBlock(node, MOBILE);
        const desktopParentBlock = this.getLayoutBlock(parentNode, DESKTOP);
        const desktopBlock = this.getLayoutBlock(node, DESKTOP);
        if (
            !this.areRectEqual(mobileParentBlock.rect, mobileBlock.rect) ||
            !this.areRectEqual(desktopParentBlock.rect, desktopBlock.rect)
        ) {
            analysis.buildDirectives.canParentMerge = false;
        }
        return defaultEmailNodeArguments;
    }

    defineEffectiveTagName(tagName) {
        // TODO EGGMAIL: apply a stricter conversion:
        // keep an allowed block tagNames list (eg, table, tr, td, ...)
        // and convert anything that is not in that table into "DIV"
        if (tagName === "SECTION") {
            return "DIV";
        }
        return tagName;
    }

    blockUserContextSelectors(complexSelector) {
        if (
            complexSelector.simpleSelectorList.some(
                (simpleSelector) =>
                    simpleSelector.prefix === "::" || // Block pseudo-element
                    (simpleSelector.prefix === ":" && // Block user-context-related pseudo-class
                        BLOCKED_PSEUDO_CLASSES.has(simpleSelector.content))
            )
        ) {
            return true;
        }
    }

    /**
     * Remove irrelevant attributes from the sent email to minimize size
     */
    provideAttributeRules(rules) {
        // TODO EGGMAIL: exception for mail-quote data-attributes, and maybe classes
        // use a fix rule in this case (when adding support for the chatter and display in Odoo)
        rules.block(/data-.+/);
        rules.block("class");
        // Inline style must be computed by a strategy Plugin using StyleInfo
        rules.block("style");
        rules.block(/.*/, {
            // TODO EGGMAIL: should we allow attributes not starting with `t-` for qweb `t` elements?
            when: ({ attributeName, referenceNode }) =>
                referenceNode.nodeName === "T" && !attributeName.startsWith("t-"),
        });
        rules.block("srcset");
    }

    provideStyleRules(rules) {
        this.provideMiscStyleRules(rules);
        this.provideTextAndFontStyleRules(rules);
        this.provideLinkStyleRules(rules);
        this.provideBackgroundStyleRules(rules);
        this.provideLayoutStyleRules(rules);
        this.provideTableStyleRules(rules);
    }

    provideMiscStyleRules(rules) {
        rules.block(/.*/, {
            // Block all style for `t` elements
            // TODO EGGMAIL: should we wrap the `T` element to a `DIV` or a `SPAN`?
            // should we move the style there?
            when: ({ referenceNode }) =>
                referenceNode.nodeName === "T" || referenceNode.nodeName === "BR",
        });
        rules.block(/.*/, {
            // TODO EGGMAIL: controversial rule, but cases where removing an
            // indirect css property value cause a style issue should be
            // enforced with a "fix" rule which will compute a resolved style
            // value. This can not be done in a generic way as some computed
            // values are not what is actually required in the email (eg width:
            // 100% being computed as width 737.21px).
            when: ({ propertyValue }) => INDIRECT_CSS_PROPERTY_VALUES.has(propertyValue),
        });
        rules.allow("overflow");
        rules.allow("opacity");
        rules.allow("direction");
    }

    provideTextAndFontStyleRules(rules) {
        rules.allow(/^font(-.*)?$/);
        // TODO EGGMAIL: text-decoration is safe but limited (underline mostly) -> to sanitize
        // TODO EGGMAIL: text-align values should be fixed to not include "start" or "end" (converted with rtl to left or right)
        rules.allow(/^text-(align|decoration|transform|indent)$/);
        rules.allow("line-height");
        rules.allow("letter-spacing");
        rules.allow("word-spacing");
        rules.allow("white-space");
        rules.allow("color");
    }

    provideLinkStyleRules(rules) {
        const isLink = ({ referenceNode }) => referenceNode.nodeName === "A";
        rules.require("text-decoration", {
            // TODO EGGMAIL: attempt to limit mail client styles forcing an underline
            // evaluate through testing if more drastic measures have to be put in place.
            when: isLink,
            how: () => ({ propertyValue: "none", propertyPriority: "important" }),
        });
        rules.fix("font-family", {
            when: isLink,
            how: () => ({ propertyPriority: "important" }),
        });
    }

    provideBackgroundStyleRules(rules) {
        // TODO EGGMAIL: not restrictive enough, it has to be allowed for background color specifically
        rules.allow("background");
        rules.allow("background-color");
    }

    provideLayoutStyleRules(rules) {
        rules.allow("display", {
            when: ({ propertyValue }) => ALLOWED_CSS_DISPLAY_VALUES.has(propertyValue),
        });
        rules.fix("display", {
            when: ({ propertyValue }) => propertyValue === "inline-flex",
            how: () => ({ propertyValue: "inline-block" }),
        });
        rules.allow("vertical-align");
        rules.fix("vertical-align", {
            when: ({ propertyValue }) => INDIRECT_CSS_PROPERTY_VALUES.has(propertyValue),
            how: ({ referenceNode }) => ({
                propertyValue: this.getStylePropertyValue(referenceNode, "vertical-align"),
            }),
        });
    }

    provideTableStyleRules(rules) {
        const isTable = ({ referenceNode }) => referenceNode.nodeName === "TABLE";
        rules.allow("table-layout", { when: isTable });
        rules.allow("empty-cells", { when: isTable });
        rules.allow("width", { when: isTable });
        rules.require("max-width", {
            when: [isTable, ({ propertyValue }) => propertyValue !== "100%"],
            how: () => ({ propertyValue: "100%" }),
        });
        rules.allow("height", { when: ({ referenceNode }) => referenceNode.nodeName === "TR" });
        rules.allow("width", {
            when: ({ referenceNode }) => isTableCell(referenceNode),
        });
        rules.allow("background-color", {
            when: ({ referenceNode }) => referenceNode.nodeName === "TH",
        });
        rules.require("line-height", {
            when: ({ referenceNode }) => isTableCell(referenceNode),
            how: () => ({ propertyValue: "1.2" }), // typical "normal" value
        });
    }

    fixTextDecorationLine({ propertyName, propertyInfo, styleInfo }) {
        if (propertyName !== "text-decoration-line") {
            return false;
        }
        if (propertyInfo.value !== "underline") {
            return false;
        }
        // text-decoration-line has very low support => fallback to text-decoration
        const indexByPropertyName = styleInfo.getIndexByPropertyName();
        const index = indexByPropertyName.get(propertyName);
        styleInfo.delete(propertyName);
        const fixedStyleInfo = new StyleInfo();
        fixedStyleInfo.set("text-decoration", propertyInfo);
        styleInfo.merge(fixedStyleInfo, { index });
        return true;
    }

    fixTranslucentColor({ element, propertyName, propertyInfo, styleInfo }) {
        if (!/^(color|background(-color)?|border(-.*)?)$/.test(propertyName)) {
            return false;
        }
        if (/gradient\(|url\(/.test(propertyInfo.value)) {
            return false;
        }
        // A background is seen over the parent, a text or a border over the element
        const backdrop = propertyName.startsWith("background") ? element.parentElement : element;
        // A client that ignores a transparent border color draws the border
        const isBorder = propertyName.startsWith("border");
        const colors = isBorder ? /rgba\([^)]*\)|\btransparent\b/g : /rgba\([^)]*\)/g;
        propertyInfo.value = propertyInfo.value.replace(colors, (color) => {
            const rgba = color === "transparent" ? "rgba(0, 0, 0, 0)" : color;
            const opaque = this.getOpaqueColor(rgba, backdrop, isBorder);
            // Keep the value as written if there is nothing to blend it with
            return opaque === rgba ? color : opaque;
        });
        if (propertyName.startsWith("background") && !styleInfo.has("color")) {
            // The inherited text color was blended over another background
            const color = this.getStylePropertyValue(element, "color");
            if (color.startsWith("rgba")) {
                styleInfo.setProperty("color", this.getOpaqueColor(color, element));
            }
        }
        return true;
    }

    isInvisible(referenceNode) {
        // TODO EGGMAIL: allow invisible elements with QWEB attributes?
        // allow "invisible" img with QWEB src attribute
        if (!referenceNode) {
            return true;
        }
        let { rect } = this.getLayoutBlock(referenceNode) ?? {};
        if (!rect) {
            rect = this.getBoundingClientRect(referenceNode);
        }
        const isBlock = this.isBlock(referenceNode);
        if (
            !ALLOWED_IF_INVISIBLE_ELEMENT.has(referenceNode.nodeName) &&
            !referenceNode.matches?.(
                `:scope:has(${[...ALLOWED_IF_INVISIBLE_ELEMENT].join(",")})`
            ) &&
            rect &&
            rect[isBlock ? "height" : "width"] === 0 &&
            (referenceNode.nodeType !== Node.ELEMENT_NODE || !this.hasVisibleBorder(referenceNode))
        ) {
            return true;
        }
    }

    isPositionAbsolute(referenceNode) {
        if (referenceNode.nodeType !== Node.ELEMENT_NODE) {
            return;
        }
        if (
            BLOCKED_CSS_POSITION_VALUES.has(this.getStylePropertyValue(referenceNode, "position"))
        ) {
            return true;
        }
    }
}

registry
    .category("mail-html-conversion-main-plugins")
    .add(FilterContentPlugin.id, FilterContentPlugin);
