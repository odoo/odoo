import { describe, expect, test } from "@odoo/hoot";
import { queryAllTexts, select } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList("portal.customer_address");

describe.current.tags("interaction_dev");

// Minimal /my/account form for a country enforcing cities, as rendered by qweb: the state of
// the partner is selected and the city dropdown holds the cities of that state.
const addressForm = `
<div class="o_customer_address_fill">
    <form class="address_autoformat">
        <input type="hidden" name="address_type" value="billing"/>
        <input type="hidden" name="required_fields" value=""/>
        <div><input name="phone"/></div>
        <div><input name="city"/></div>
        <div>
            <select name="country_id">
                <option value="46" code="CL" enforce-cities="True" selected="selected">Chile</option>
            </select>
        </div>
        <div>
            <select name="state_id">
                <option value="">State...</option>
                <option value="1" selected="selected">State A</option>
                <option value="2">State B</option>
            </select>
        </div>
        <div>
            <select name="city_id">
                <option value="">City...</option>
                <option value="11" data-state_id="1" selected="selected">City A1</option>
                <option value="12" data-state_id="1">City A2</option>
            </select>
        </div>
    </form>
</div>`;

const STATE_CITIES = {
    1: [{ id: 11, name: "City A1", state_id: 1 }, { id: 12, name: "City A2", state_id: 1 }],
    2: [{ id: 21, name: "City B1", state_id: 2 }],
};

// By default, the country info only knows the cities without a state.
async function startAddressForm({
    countryCities = [{ id: 99, name: "Stateless City", state_id: false }],
} = {}) {
    onRpc("/my/address/country_info/46", () => {
        expect.step("country_info");
        return { phone_code: 56, required_fields: [], cities: countryCities };
    });
    onRpc("/my/address/state_info/<int:state_id>", (request, { state_id }) => {
        expect.step(`state_info ${state_id}`);
        return { cities: STATE_CITIES[state_id] };
    });
    await startInteractions(addressForm);
}

const getCityOptions = () => queryAllTexts("select[name=city_id] option:not([value=''])");

test("first loading keeps the rendered cities and the city", async () => {
    await startAddressForm();

    expect.verifySteps(["country_info"]);
    expect(getCityOptions()).toEqual(["Stateless City", "City A1", "City A2"]);
    expect("select[name=city_id]").toHaveValue("11");
    expect("select[name=city_id]").toBeVisible();
    expect("input[name=city]").not.toBeVisible();
});

test("first loading doesn't duplicate the rendered cities known by the country", async () => {
    // e.g. l10n_br: the country info holds all the cities
    await startAddressForm({
        countryCities: [...STATE_CITIES[1], ...STATE_CITIES[2]],
    });

    expect.verifySteps(["country_info"]);
    expect(getCityOptions()).toEqual(["City A1", "City A2", "City B1"]);
    expect("select[name=city_id]").toHaveValue("11");
});

test("changing the state loads the cities of the new state", async () => {
    await startAddressForm();
    expect.verifySteps(["country_info"]);

    for (const [stateId, cities] of [["2", ["City B1"]], ["1", ["City A1", "City A2"]]]) {
        await select(stateId, { target: "select[name=state_id]" });
        await animationFrame();
        expect.verifySteps([`state_info ${stateId}`]);
        expect(getCityOptions()).toEqual(cities);
    }
});
