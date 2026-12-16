import { unmockedOrm } from "@web/../tests/_framework/module_set.hoot";
import { onRpc } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";

async function getNomenclatureId(xmlId) {
    const [module, name] = xmlId.split(".");
    const [data] = await unmockedOrm(
        "ir.model.data",
        "search_read",
        [
            [
                ["module", "=", module],
                ["name", "=", name],
                ["model", "=", "barcode.nomenclature"],
            ],
        ],
        { fields: ["res_id"] }
    );
    return data.res_id;
}

/**
 * Make the barcode reader use the nomenclatures and rules installed from the XML data
 * The session points to their real ids and the RPCs of `BarcodeParser.fetchNomenclature`
 * are forwarded to the server.
 *
 * Must be called before the POS is mounted.
 *
 * @param {string} xmlId
 * @param {string} [fallbackXmlId]
 */
export async function useServerNomenclature(xmlId, fallbackXmlId) {
    const [nomenclatureId, fallbackId] = await Promise.all(
        [xmlId, fallbackXmlId].map((id) => id && getNomenclatureId(id))
    );
    patch(session, {
        nomenclature_id: nomenclatureId,
        fallback_nomenclature_id: fallbackId || false,
    });
    const forward = ({ model, method, args, kwargs }) =>
        unmockedOrm(model, method, args, { ...kwargs, context: {} });
    onRpc("barcode.nomenclature", "read", forward);
    onRpc("barcode.rule", "search_read", async function (params) {
        const rules = await forward(params);
        // The rule's UoM is a server id, which depends on the database,
        // whereas products use the mocked UoMs: match by name.
        for (const rule of rules) {
            if (rule.associated_uom_id) {
                const uomName = rule.associated_uom_id[1];
                const [mockUomId] = this.env["uom.uom"].search([["name", "=", uomName]]);
                rule.associated_uom_id = mockUomId ? [mockUomId, uomName] : false;
            }
        }
        return rules;
    });
}
