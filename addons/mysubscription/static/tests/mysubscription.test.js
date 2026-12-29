import { expect, queryAllTexts, test } from "@odoo/hoot";
import {
    contains,
    defineMenus,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";

import { MySubscriptionDashboard } from "@mysubscription/dashboard";
import { MySubscriptionNavBar } from "@mysubscription/components/navbar";

/**
 * @param {Object} [options]
 * @param {string} [options.enterpriseCode]
 * @param {boolean} [options.hasSubscription]
 * @param {boolean} [options.showDatabaseAction]
 */
function mockDashboardData({
    enterpriseCode = "123-456-789",
    hasSubscription = false,
    showDatabaseAction = true
} = {}) {
    // Required by DatabaseSection's onWillStart.
    patchWithCleanup(user, { hasGroup: () => Promise.resolve(false) });
    onRpc("/web/database/list", () => ["test_db"]);
    onRpc("mysubscription.mysubscription", "get_iap_data", () => []);
    onRpc("mysubscription.mysubscription", "get_dashboard_data", () => ({
        enterprise_code: enterpriseCode,
        base_url: "http://localhost:8069",
        has_subscription: hasSubscription,
        show_database_action: showDatabaseAction,
    }));
}

test("active subscription: Enterprise plan is current, with the Switch button and the on-premise upgrade link", async () => {
    mockDashboardData({ enterpriseCode: "123-456-789", hasSubscription: true });
    await mountWithCleanup(MySubscriptionDashboard);

    expect(".card:eq(0)").not.toHaveClass("border-primary", { message: "Community plan is not current" });
    expect(".card:eq(1)").toHaveClass("border-primary", { message: "Enterprise plan is current" });
    expect(".card:eq(1) a:contains('Switch')").toHaveCount(1);
    expect(".card:eq(1) button:contains('Subscription')").toHaveCount(0);
    expect("a:contains('Upgrade')").toHaveAttribute("href", "https://upgrade.odoo.com/#onpremise");
});

test("no subscription: Community plan is current and the upgrade link targets the pricing page", async () => {
    mockDashboardData({ enterpriseCode: "", hasSubscription: false });
    await mountWithCleanup(MySubscriptionDashboard);

    expect(".card:eq(0)").toHaveClass("border-primary", { message: "Community plan is current" });
    expect(".card:eq(1)").not.toHaveClass("border-primary", { message: "Enterprise plan is not current" });
    expect(".card:eq(1) a:contains('Switch')").toHaveCount(1);
    expect("a:contains('Upgrade')").toHaveAttribute("href", "https://www.odoo.com/pricing");
});

test("show the database section when show_database_action is true", async () => {
    mockDashboardData({ enterpriseCode: "123-456-789", hasSubscription: true, showDatabaseAction: true });
    await mountWithCleanup(MySubscriptionDashboard);

    expect(".o_mysub_title").toHaveCount(2);
    expect(queryAllTexts(".o_mysub_title")).toEqual(["Current Plan", "Database"]);
});

test("hide the database section when show_database_action is false", async () => {
    mockDashboardData({ enterpriseCode: "123-456-789", hasSubscription: true, showDatabaseAction: false });
    await mountWithCleanup(MySubscriptionDashboard);

    expect(".o_mysub_title").toHaveCount(1);
    expect(queryAllTexts(".o_mysub_title")).toEqual(["Current Plan"]);
});

test.tags("desktop");
test("navbar shows the standard apps dropdown, with the app name once", async () => {
    defineMenus([{ id: 1, actionID: 1 }]);
    await mountWithCleanup(MySubscriptionNavBar);

    expect(".o_navbar_apps_menu button.dropdown-toggle").toHaveCount(1);
    expect("a.o_menu_toggle").toHaveCount(0);
    expect(".o_menu_brand").toHaveCount(1);
    expect(".o_menu_brand").toHaveText("My Subscription");

    await contains(".o_navbar_apps_menu button.dropdown-toggle").click();
    expect(".dropdown-menu").toHaveCount(1);
});
