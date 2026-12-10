import { Component, computed, useProps, t } from "@odoo/owl";
import { DashboardBlock } from "./components/dashboard_block";
import { PlanBox } from "./components/plan_box"

export class PlanSection extends Component {
    static template = "mysubscription.PlanSection";
    static components = { PlanBox, DashboardBlock };

    props = useProps({
        hasSubscription: t.boolean(),
        enterpriseCode: t.string().optional(),
    });

    setup() {
        this.hrefCommunityPlan = "https://www.odoo.com/page/editions";
    }

    hrefEnterprisePlan = computed(() => {
        return this.props.hasSubscription
            ? "https://accounts.odoo.com/my/home"
            : "https://www.odoo.com/pricing";
    });

    enterprisePlanButtons = computed(() => this.getEnterprisePlanButtons());

    /**
     * Overridden in mysubscription_enterprise to manage the subscription.
     */
    getEnterprisePlanButtons() {
        return [{
            text: "Switch",
            class: "btn-primary",
            href: this.hrefEnterprisePlan(),
        }];
    }

    communityPlanProps = computed(() => {
        return {
            id: "community",
            title: "Odoo Community",
            price: "Free",
            hasSubscription: this.props.hasSubscription,
            buttons: [{
                text: "Compare",
                class: "btn-secondary",
                href: this.hrefCommunityPlan,
            }],
            content: {
                subtitle: "Open Source Apps",
                addons: [],
            },
            onClickPlan: () =>  window.open(this.hrefCommunityPlan, "_blank"),
        };
    });

    enterprisePlanProps = computed(() => {
        return {
            id: "enterprise",
            title: "Odoo Enterprise",
            hasSubscription: this.props.hasSubscription,
            buttons: this.enterprisePlanButtons(),
            content: {
                subtitle: "Open Source Apps +",
                addons: [
                    { category: "Finance", apps: "Accounting, Documents" },
                    { category: "Services", apps: "Field Service" },
                    { category: "Logistic", apps: "Barcode, Shop Floor, PLM, Quality" },
                    { category: "HR", apps: "Referrals, Appraisals" },
                    { category: "Marketing", apps: "Automation, Social" },
                    { category: "Productivity", apps: "AI, Sign, ESG, Timesheets" },
                    { category: "Studio" },
                ],
            },
            onClickPlan: () =>  window.open(this.hrefEnterprisePlan(), "_blank"),
        };
    });
}
