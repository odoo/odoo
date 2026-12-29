import { Plugin } from "@mail/convert_inline/plugin";
import { parseCssText, parseSelector } from "@mail/convert_inline/css_parsers";
import { registry } from "@web/core/registry";
import { StyleInfo } from "@mail/convert_inline/core/style_models";
import { DYNAMIC_CSS_EVAL_EXPRESSIONS } from "@mail/convert_inline/core/utils";

// Grouping rules which may contain style rules, but are not supported: their
// styles are ignored.
const UNSUPPORTED_GROUPING_RULES = new Set([
    "CSSContainerRule",
    "CSSLayerBlockRule",
    "CSSScopeRule",
    "CSSSupportsRule",
]);

/**
 * Style declarations of a stylesheet rule, with the selector that they apply
 * to.
 * @typedef {Object} StyleEntry
 * @property {string} selector complex selector used to match elements, from
 *           which every complex selector blocked by
 *           `is_blocked_rule_selector_predicates` was removed (including in its
 *           ancestor style rules)
 * @property {Array<number>} specificity specificity of the complex selector as
 *           computed by the browser, considering every complex selector of its
 *           ancestor style rules (blocked or not)
 * @property {CSSStyleDeclaration} style
 * @property {CSSRule} rawRule
 */

/**
 * Resolved selectors of a style rule, used to resolve its nested rules.
 * @typedef {Object} ParentStyleRule
 * @property {string} specificitySelector resolved selector list, with every
 *           complex selector, to compute the specificity of nested rules
 * @property {string} matchSelector resolved selector list, without blocked
 *           complex selectors, to match the elements of nested rules
 * @property {Array<{selector: string, specificity: Array<number>}>} branches
 *           non-blocked complex selectors (match selector and specificity),
 *           to which nested declarations apply
 */

export class StylePlugin extends Plugin {
    static id = "style";
    static dependencies = ["measurementSnapshot", "dimension", "referenceNode"];
    static shared = ["getRawStyleInfo"];
    resources = {
        on_load_reference_content_handlers: this.loadAllFonts.bind(this),
        on_layout_dimensions_updated_handlers: this.onLayoutDimensionsUpdated.bind(this),
        on_parse_layout_with_dimensions_handlers: [
            this.registerCSSRules.bind(this),
            this.cacheRawStyleInfo.bind(this),
        ],
    };

    setup() {
        this.layoutToRuleInfos = new Map();
        this.layoutToStyleInfo = new Map();
    }

    onLayoutDimensionsUpdated(layoutDimensions) {
        this.layoutDimensions = layoutDimensions;
    }

    /**
     * @param {Object} [layoutDimensions]
     * @returns {WeakMap} elementToBlocks for requested layoutDimensions
     */
    getNodeToRuleInfos(layoutDimensions = this.layoutDimensions) {
        if (!this.layoutToRuleInfos.has(layoutDimensions)) {
            this.layoutToRuleInfos.set(layoutDimensions, new WeakMap());
        }
        return this.layoutToRuleInfos.get(layoutDimensions);
    }

    getNodeToStyleInfo(layoutDimensions = this.layoutDimensions) {
        if (!this.layoutToStyleInfo.has(layoutDimensions)) {
            this.layoutToStyleInfo.set(layoutDimensions, new WeakMap());
        }
        return this.layoutToStyleInfo.get(layoutDimensions);
    }

    loadAllFonts() {
        return this.config.referenceDocument.fonts.ready;
    }

    /**
     * @param {StyleEntry} styleEntry
     */
    computeRuleInfo({ selector, specificity, style, rawRule }) {
        const styleInfo = this.convertToStyleInfo(style);
        if (styleInfo.size === 0) {
            return;
        }
        return {
            rawRule,
            selector,
            specificity,
            styleInfo,
        };
    }

    processCSSValues(element, styleInfo) {
        this.computeDynamicValues(element, styleInfo);
        this.fixRawStyleValues(element, styleInfo);
    }

    fixRawStyleValues(element, styleInfo) {
        const styleInfoSnapshot = [...styleInfo];
        for (const [propertyName, propertyInfo] of styleInfoSnapshot) {
            this.trigger("fix_raw_style_values_handlers", {
                element,
                propertyName,
                propertyInfo,
                styleInfo,
            });
        }
    }

    computeDynamicValues(element, styleInfo) {
        let computedStyle;
        for (const [propertyName, propertyInfo] of styleInfo) {
            // TODO EGGMAIL: using the computed value is not equivalent
            // to resolving the calc|var, (e.g. line-height can be defined
            // without units and multiplied by the font-height, but the
            // computed value will be in px). A CSS parser would be
            // needed for full accuracy. Avoid using `calc` as much as
            // possible, as mail clients like outlook may not properly
            // interpret computed values as declared values. In case of bug
            // use MSO-specific style values to force it to use computed
            // values (e.g. mso-line-height-rule:exactly; for line-height).
            if (this.isDynamicCSSValue(propertyInfo.value)) {
                const simpleVarsValue = this.getSimpleVarsValue(
                    propertyInfo.value,
                    element,
                    computedStyle
                );
                if (simpleVarsValue !== undefined) {
                    propertyInfo.value = simpleVarsValue;
                } else {
                    // TODO EGGMAIL: fix failure case
                    // It is possible that the computed value for a specific
                    // propertyName is not defined (shorthand not defined, longhand defined)
                    // e.g. border may have '' as a value, but each longhand for border
                    // might be defined
                    computedStyle ??= this.getComputedStyle(element);
                    propertyInfo.value = computedStyle.getPropertyValue(propertyName);
                }
            }
        }
    }

    isDynamicCSSValue(value) {
        for (const expr of DYNAMIC_CSS_EVAL_EXPRESSIONS) {
            if (value.includes(`${expr}(`)) {
                return true;
            }
        }
        if (value.includes("var(")) {
            return true;
        }
        return false;
    }

    splitSimpleVars(value) {
        const parts = [];
        let cursor = 0;
        const registerValuePart = (index) => {
            parts.push({ value: value.slice(cursor, index) });
        };
        for (const match of value.matchAll(/var\(\s*(--[\w-]+)\s*\)/g)) {
            const index = match.index ?? 0;
            const raw = match[0];
            const simpleVar = match[1];
            if (index > cursor) {
                registerValuePart(index);
            }
            parts.push({ simpleVar, raw });
            cursor = index + raw.length;
        }
        if (cursor < value.length) {
            registerValuePart(value.length);
        }
        return parts;
    }

    /**
     * Recursively try to identify simple var values. Only support simple
     * var() without a default value. Recursively look at variables until a
     * satisfactory value is found. Other complex cases are not handled.
     */
    getSimpleVarsValue(value, element, computedStyle) {
        const valueParts = this.splitSimpleVars(value.trim());
        for (const part of valueParts) {
            if (part.value) {
                continue;
            }
            computedStyle ??= this.getComputedStyle(element);
            const partValue = computedStyle.getPropertyValue(part.simpleVar);
            if (this.isDynamicCSSValue(partValue)) {
                const recursionValue = this.getSimpleVarsValue(partValue, element, computedStyle);
                if (recursionValue === undefined) {
                    return;
                } else {
                    part.value = recursionValue;
                }
            } else {
                part.value = partValue;
            }
        }
        const recombination = valueParts.map((part) => part.value).join("");
        if (!this.isDynamicCSSValue(recombination)) {
            // TODO EGGMAIL: Fix approximation: calc( or var( may be
            // part of a legit value (as a string), and other css functions may
            // be invalid for a given mail client.
            return recombination;
        }
    }

    computeStyleInfo(element) {
        const layoutDimensions = this.layoutDimensions;
        const nodeToStyleInfo = this.getNodeToStyleInfo(layoutDimensions);
        const ruleInfos = this.getNodeToRuleInfos(layoutDimensions).get(element);
        if (!ruleInfos) {
            const styleInfo = this.convertToStyleInfo(element.style);
            this.processCSSValues(element, styleInfo);
            nodeToStyleInfo.set(element, styleInfo);
            return styleInfo;
        }
        ruleInfos.sort((a, b) => {
            for (let i = 0; i < 3; i++) {
                const diff = a.specificity[i] - b.specificity[i];
                if (diff !== 0) {
                    return diff;
                }
            }
            return 0;
        });
        const styleInfo = new StyleInfo();
        // Start sequence at 1 because 0 is reserved for default values
        let sequence = 1;
        for (const ruleInfo of ruleInfos) {
            styleInfo.merge(ruleInfo.styleInfo, { sequence });
            sequence++;
        }
        styleInfo.merge(this.convertToStyleInfo(element.style), { sequence });
        this.processCSSValues(element, styleInfo);
        nodeToStyleInfo.set(element, styleInfo);
        return styleInfo;
    }

    /**
     * @param {HTMLElement} element
     * @param {Object} [layoutDimensions]
     */
    getRawStyleInfo(element, layoutDimensions = this.layoutDimensions) {
        const nodeToStyleInfo = this.getNodeToStyleInfo(layoutDimensions);
        let styleInfo;
        if (nodeToStyleInfo.has(element)) {
            styleInfo = nodeToStyleInfo.get(element);
        } else if (layoutDimensions !== this.layoutDimensions) {
            console.warn(
                `Cache miss: called "getRawStyleInfo" with mismatched layoutDimensions on element.
                To avoid additional expensive layout computations, pre-fetch the value during "on_parse_layout_with_dimensions_handlers"`,
                element
            );
            this.callWithDimensions(() => {
                styleInfo = this.computeStyleInfo(element);
            }, layoutDimensions);
        } else {
            styleInfo = this.computeStyleInfo(element);
        }
        // Return a copy of the rawStyleInfo, so that the caller can write
        // on it
        return StyleInfo.from(styleInfo);
    }

    /**
     * @param {CSSStyleDeclaration} style
     * @returns {StyleInfo}
     */
    convertToStyleInfo(style) {
        const styleInfo = new StyleInfo();
        const propertyNames = parseCssText(style.cssText).map((property) => property.name);
        for (const propertyName of propertyNames) {
            const value = style.getPropertyValue(propertyName);
            if (value) {
                styleInfo.setProperty(propertyName, value, style.getPropertyPriority(propertyName));
            }
        }
        return styleInfo;
    }

    /**
     * @param {StyleEntry} styleEntry
     */
    registerCSSRule(styleEntry) {
        if (!styleEntry.style?.length) {
            // e.g. style rule only used as a parent for nested rules
            return;
        }
        let nodes;
        try {
            nodes = this.config.referenceDocument.querySelectorAll(styleEntry.selector);
        } catch (e) {
            console.warn(
                `Invalid selector parsing "${styleEntry.selector}", rule ignored:`,
                styleEntry.rawRule,
                e
            );
            return;
        }
        if (!nodes.length) {
            return;
        }
        const ruleInfo = this.computeRuleInfo(styleEntry);
        if (!ruleInfo) {
            return;
        }
        const nodeToRuleInfos = this.getNodeToRuleInfos();
        for (const node of nodes) {
            if (nodeToRuleInfos.has(node)) {
                const ruleInfos = nodeToRuleInfos.get(node);
                ruleInfos.push(ruleInfo);
            } else {
                nodeToRuleInfos.set(node, [ruleInfo]);
            }
        }
    }

    /**
     * Collect the style entries of a rule and its descendants, in source
     * order.
     *
     * TODO EGGMAIL: should other type of rules be supported?
     * Disclaimer, only supports STYLE (and nested STYLE), NESTED-DECLARATIONS,
     * MEDIA, IMPORT rules. A warning is logged for unsupported grouping rules
     * (@see UNSUPPORTED_GROUPING_RULES), since their styles are lost.
     * @param {CSSRule} rule
     * @param {Object} context
     * @param {Set<CSSStyleSheet>} context.processedSheets
     * @param {Array<StyleEntry>} context.styleEntries collected entries
     * @param {ParentStyleRule} [context.parentRule] closest ancestor style rule
     */
    processRule(rule, context) {
        const win = this.config.referenceDocument.defaultView;
        if (rule.constructor.name === "CSSStyleRule") {
            this.processStyleRule(rule, context);
        } else if (rule.constructor.name === "CSSNestedDeclarations") {
            for (const { selector, specificity } of context.parentRule?.branches || []) {
                context.styleEntries.push({
                    selector,
                    specificity,
                    style: rule.style,
                    rawRule: rule,
                });
            }
        } else if (rule.constructor.name === "CSSMediaRule" && rule.conditionText) {
            if (win.matchMedia(rule.conditionText).matches) {
                for (const childRule of rule.cssRules) {
                    this.processRule(childRule, context);
                }
            }
        } else if (
            rule.constructor.name === "CSSImportRule" &&
            rule.styleSheet &&
            !context.processedSheets.has(rule.styleSheet)
        ) {
            context.processedSheets.add(rule.styleSheet);
            try {
                for (const childRule of rule.styleSheet.cssRules) {
                    this.processRule(childRule, { ...context, parentRule: undefined });
                }
            } catch (e) {
                console.warn("Can't read the css rules of: " + rule.styleSheet.href, e);
            }
        } else if (UNSUPPORTED_GROUPING_RULES.has(rule.constructor.name)) {
            console.warn(
                `Unsupported ${rule.constructor.name} ignored, its styles will not be converted:`,
                rule
            );
        }
    }

    /**
     * Special handling in @see processRule to collect the style entries from
     * a style rule and its descendants.
     *
     * Three types of selectors are being computed:
     * 1)
     * - specificitySelector: the rule selector combined with the resolved
     *   parentRule specificitySelector. It is used to keep an accurate
     *   specificity computation no matter which parts of the selector were
     *   filtered out for matching elements.
     * 2)
     *   Each complex selector (comma-separated) in the rule is combined
     *   with the resolved parentRule matchSelector, evaluated, and if not
     *   blocked, a styleEntry is added with the specificity extracted
     *   from specificitySelector:
     * - styleEntry selector: it is used to find elements which will receive the
     *   style for that entry.
     * 3)
     * - matchSelector: aggregation of all non-blocked complex selectors from
     *   the rule, combined with the resolved parentRule matchSelector. It is
     *   used to compute a nested rule styleEntry selector.
     *
     * @param {CSSStyleRule} rule
     * @param {Object} context @see processRule
     */
    processStyleRule(rule, context) {
        const { parentRule, styleEntries } = context;
        const specificitySelectorList = parseSelector(
            rule.selectorText,
            parentRule?.specificitySelector
        );
        const matchSelectorList = parentRule
            ? parseSelector(rule.selectorText, parentRule.matchSelector)
            : specificitySelectorList;
        const branches = [];
        for (let i = 0; i < matchSelectorList.length; i++) {
            const complexSelector = matchSelectorList[i];
            if (this.checkPredicates("is_blocked_rule_selector_predicates", complexSelector)) {
                continue;
            }
            branches.push({
                selector: complexSelector.selector,
                specificity: specificitySelectorList[i].specificity,
            });
        }
        if (!branches.length) {
            return;
        }
        for (const { selector, specificity } of branches) {
            styleEntries.push({
                selector,
                specificity,
                style: rule.style,
                rawRule: rule,
            });
        }
        if (!rule.cssRules?.length) {
            return;
        }
        const childContext = {
            ...context,
            parentRule: {
                specificitySelector: specificitySelectorList.selector,
                matchSelector: branches.map(({ selector }) => selector).join(","),
                branches,
            },
        };
        for (const childRule of rule.cssRules) {
            this.processRule(childRule, childContext);
        }
    }

    registerCSSRules() {
        if (this.layoutToRuleInfos.has(this.layoutDimensions)) {
            return;
        }
        const doc = this.config.referenceDocument;
        const processedSheets = new Set();
        const styleEntries = [];
        for (const sheet of [...doc.styleSheets, ...doc.adoptedStyleSheets]) {
            if (processedSheets.has(sheet)) {
                continue;
            }
            processedSheets.add(sheet);

            let rules;
            try {
                rules = sheet.cssRules;
            } catch (e) {
                console.warn("Can't read the css rules of: " + sheet.href, e);
                continue;
            }
            for (const rule of rules || []) {
                this.processRule(rule, { processedSheets, styleEntries });
            }
        }
        for (const styleEntry of styleEntries) {
            this.registerCSSRule(styleEntry);
        }
    }

    cacheRawStyleInfo() {
        const treeWalker = this.createReferenceTreeWalker({
            filter: (node) =>
                node.nodeType === Node.ELEMENT_NODE
                    ? NodeFilter.FILTER_ACCEPT
                    : NodeFilter.FILTER_REJECT,
        });
        let element = treeWalker.root;
        do {
            this.getRawStyleInfo(element);
        } while ((element = treeWalker.nextNode()));
    }
}

registry.category("mail-html-conversion-core-plugins").add(StylePlugin.id, StylePlugin);
