import { expect, test } from "@odoo/hoot";
import { PartnerList } from "@point_of_sale/app/screens/partner_list/partner_list";
import { definePosModels } from "../data/generate_model_definitions";
import { setupPosEnv } from "../utils";

definePosModels();

test("partner searchString includes additional identifier values", async () => {
    const store = await setupPosEnv();
    const partner = store.models["res.partner"].create({
        name: "Ecuadorian Customer",
        additional_identifiers: { EC_DNI: "1714616123" },
    });
    expect(partner.searchString).toInclude("1714616123");
    expect(partner.searchString).not.toInclude("EC_DNI");
});

test("partner search queries additional identifiers server side", () => {
    const getSearchFields = PartnerList.prototype._getSearchFields;
    expect(getSearchFields("1714616123")).toInclude("additional_identifiers");
    expect(getSearchFields("A00012345")).toInclude("additional_identifiers");
});
