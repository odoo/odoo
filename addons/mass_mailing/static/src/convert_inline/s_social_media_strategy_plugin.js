import { withSequence } from "@html_editor/utils/resource";
import { registry } from "@web/core/registry";
import { Plugin } from "@mail/convert_inline/plugin";
import { DEFAULT_SPACING_SEQUENCE } from "@mail/convert_inline/main/spacing_plugin";

// Header social links are centered in mobile in the editor (see theme_default.scss).
const MOBILE_CENTERED_SELECTOR = ".o_mail_header_social";

export class SocialMediaStrategyPlugin extends Plugin {
    static id = "socialMediaStrategy";
    resources = {
        reference_node_facts_processors: this.addMobileTextAlignFacts.bind(this),
        style_rules_processors: this.provideTextAlignRules.bind(this),
        context_style_table_context_style_rules_processors: this.provideTextAlignRules.bind(this),
        // After spacing, which may wrap the content in a padding node.
        refine_layout_processors: withSequence(
            DEFAULT_SPACING_SEQUENCE + 1,
            this.applyMobileTextAlign.bind(this)
        ),
    };

    isMobileCentered(referenceNode) {
        return Boolean(referenceNode?.matches?.(MOBILE_CENTERED_SELECTOR));
    }

    addMobileTextAlignFacts(facts, { referenceNode }) {
        if (this.isMobileCentered(referenceNode)) {
            facts.mobileTextAlign = "center";
        }
        return facts;
    }

    applyMobileTextAlign(layout, { emailNode }) {
        const { mobileTextAlign } = emailNode.analysis.facts;
        if (!mobileTextAlign) {
            return layout;
        }
        const classNames = `o-ci-m-text-align-${mobileTextAlign}`;
        if (emailNode.paddingNode) {
            // The padding cell wraps the content and carries its own text-align.
            emailNode.paddingNode.layout.setAttributes({ classNames }, "cell");
        } else {
            layout.setAttributes({ classNames });
        }
        return layout;
    }

    provideTextAlignRules(rules) {
        // An inline !important (from `.text-end`) would win over the mobile class.
        rules.fix("text-align", {
            when: ({ referenceNode, propertyPriority }) =>
                propertyPriority === "important" && this.isMobileCentered(referenceNode),
            how: () => ({ propertyPriority: "" }),
        });
    }
}

registry
    .category("mass-mailing-html-conversion-plugins")
    .add(SocialMediaStrategyPlugin.id, SocialMediaStrategyPlugin);
