import { describe, expect, test } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import { saleManagementModels } from "@sale_management/../tests/sale_management_test_helpers";
import { SaleTemplateDropdown } from "@sale_management/components/template_dropdown/template_dropdown";
import {
    contains,
    defineModels,
    fields,
    mountWithCleanup,
    patchWithCleanup,
    serverState,
} from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";

class SaleOrderTemplate extends saleManagementModels.SaleOrderTemplate {
    company_id = fields.Many2one({ relation: "res.company" });
    template_type = fields.Char();

    _records = [
        { id: 1, name: "Other company", company_id: 1, template_type: "quotation" },
        { id: 2, name: "Current company", company_id: 2, template_type: "quotation" },
        { id: 3, name: "Shared", company_id: false, template_type: "quotation" },
    ];
}

describe.current.tags("desktop");
defineModels({ ...saleManagementModels, SaleOrderTemplate });

test("template dropdown hides the templates of the other selected companies", async () => {
    serverState.companies = [
        { id: 1, name: "Company 1" },
        { id: 2, name: "Company 2" },
    ];
    // The first active company is the current one
    patchWithCleanup(user.activeCompanies, [serverState.companies[1], serverState.companies[0]]);
    await mountWithCleanup(SaleTemplateDropdown, { props: { newButtonClasses: "o_new" } });
    await contains(".o_new").click();

    expect(queryAllTexts(".o_sale_management_template")).toEqual(["Current company", "Shared"]);
});
