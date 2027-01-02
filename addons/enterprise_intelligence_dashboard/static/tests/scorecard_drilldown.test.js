import { expect, test } from "@odoo/hoot";
import { components } from "@odoo/o-spreadsheet";
import "@enterprise_intelligence_dashboard/scorecard_drilldown";
import { createModelWithDataSource } from "@spreadsheet/../tests/helpers/model";
import { defineSpreadsheetDashboardModels } from "@spreadsheet_dashboard/../tests/helpers/data";

defineSpreadsheetDashboardModels();

test("scorecard source metadata survives a native model export and import", async () => {
    const mapping = { "eid-card": "eid-pivot" };
    const presentation = { key: "inventory", metrics: [], top: [] };
    const { model } = await createModelWithDataSource({
        spreadsheetData: { eidScorecardPivots: mapping, eidPresentation: presentation },
    });
    expect(model.getters.getEidScorecardPivot("eid-card")).toBe("eid-pivot");
    const exported = model.exportData();
    expect(exported.eidScorecardPivots).toEqual(mapping);
    expect(exported.eidPresentation).toEqual(presentation);
    const { model: restored } = await createModelWithDataSource({ spreadsheetData: exported });
    expect(restored.getters.getEidScorecardPivot("eid-card")).toBe("eid-pivot");
    expect(restored.getters.getEidScorecardPivot("ordinary-card")).toBe(undefined);
    expect(restored.getters.getEidPresentation()).toEqual(presentation);
});

test("source drill keeps the loaded company and global-filter domain and context", async () => {
    const domain = [
        ["company_id", "=", 7],
        ["partner_id", "in", [31]],
        ["date", ">=", "2026-01-01"],
    ];
    const context = { allowed_company_ids: [7], lang: "ar_001" };
    const receiver = {
        props: { chartId: "eid-card" },
        title: "مقبوضات السيولة المرحلة",
        env: {
            isDashboard: () => true,
            model: { getters: {
                getEidScorecardPivot: () => "eid-pivot",
                getPivot: (id) => {
                    expect(id).toBe("eid-pivot");
                    return {
                        load: async () => expect.step("loaded"),
                        getPivotCellDomain: (args) => {
                            expect(args).toEqual([]);
                            expect.step("domain");
                            return domain;
                        },
                    };
                },
                getPivotCoreDefinition: () => ({ model: "account.move.line", context }),
            } },
        },
        actionService: { doAction: async (action) => {
            expect.step("action");
            expect(action.res_model).toBe("account.move.line");
            expect(action.domain).toEqual(domain);
            expect(action.context).toEqual(context);
            expect(action.views).toEqual([[false, "list"], [false, "form"]]);
            expect(action.target).toBe("current");
        } },
    };
    await components.ScorecardChart.prototype.onClick.call(receiver);
    expect.verifySteps(["loaded", "domain", "action"]);
});

test("ordinary scorecards retain native linked-menu navigation", async () => {
    const receiver = {
        props: { chartId: "ordinary-card" },
        hasOdooMenu: true,
        env: { isDashboard: () => true, model: { getters: { getEidScorecardPivot: () => undefined } } },
        navigateToOdooMenu: async () => expect.step("native-menu"),
    };
    await components.ScorecardChart.prototype.onClick.call(receiver);
    expect.verifySteps(["native-menu"]);
});

test("mapped scorecards do not navigate from the spreadsheet editor", async () => {
    const receiver = {
        props: { chartId: "eid-card" },
        hasOdooMenu: true,
        env: { isDashboard: () => false, model: { getters: { getEidScorecardPivot: () => "eid-pivot" } } },
        actionService: { doAction: async () => expect.step("unexpected-source-action") },
        navigateToOdooMenu: async () => expect.step("unexpected-menu-action"),
    };
    await components.ScorecardChart.prototype.onClick.call(receiver);
    expect.verifySteps([]);
});

test("a missing native pivot domain does not open an unrestricted source", async () => {
    const receiver = {
        props: { chartId: "eid-card" },
        env: { isDashboard: () => true, model: { getters: {
            getEidScorecardPivot: () => "eid-pivot",
            getPivot: () => ({ load: async () => {}, getPivotCellDomain: () => undefined }),
            getPivotCoreDefinition: () => ({ model: "account.move.line", context: {} }),
        } } },
        actionService: { doAction: async () => expect.step("unexpected-action") },
    };
    await components.ScorecardChart.prototype.onClick.call(receiver);
    expect.verifySteps([]);
});
