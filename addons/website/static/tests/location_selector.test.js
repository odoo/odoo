import { describe, expect, test } from "@odoo/hoot";
import { press } from "@odoo/hoot-dom";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { LocationList } from "@website/components/location_selector/location_list/location_list";

defineMailModels();

describe.current.tags("desktop");

const LOCATIONS = [1, 2, 3].map((id) => ({
    id,
    name: `Shop ${id}`,
    street: `${id} Main Street`,
    city: "Brussels",
    zip_code: "1000",
    country_code: "BE",
    latitude: 50.85,
    longitude: 4.35,
}));

async function mountLocationList(props) {
    await mountWithCleanup(LocationList, {
        props: {
            locations: LOCATIONS,
            selectedLocationId: "1",
            setSelectedLocation: (id) => expect.step(`select ${id}`),
            ...props,
        },
    });
}

test("arrow keys move the focus and the selection between locations", async () => {
    await mountLocationList();
    expect("#location-1").toBeFocused();

    await press("ArrowDown");
    expect("#location-2").toBeFocused();
    expect.verifySteps(["select 2"]);

    await press("ArrowDown");
    await press("ArrowDown");
    expect("#location-3").toBeFocused();
    expect.verifySteps(["select 3"]);

    await press("ArrowUp");
    expect("#location-2").toBeFocused();
    expect.verifySteps(["select 2"]);
});

test("Enter chooses the focused location when the selection can be confirmed", async () => {
    await mountLocationList({ validateSelection: () => expect.step("validate") });
    await press("ArrowDown");
    expect.verifySteps(["select 2"]);

    await press("Enter");
    expect.verifySteps(["select 2", "validate"]);
});

test("Enter only selects the focused location when the selection cannot be confirmed", async () => {
    await mountLocationList();
    await press("Enter");
    expect.verifySteps(["select 1"]);
});

test("the buttons of a location choose it and show it on the map", async () => {
    await mountLocationList({
        validateSelection: () => expect.step("validate"),
        viewOnMap: (id) => expect.step(`map ${id}`),
    });

    await contains(
        ".o_location_selector_location:first button:contains(Choose this location)"
    ).click();
    expect.verifySteps(["select 1", "validate"]);

    await contains(".o_location_selector_location:eq(1) button:contains(Map)").click();
    expect.verifySteps(["map 2"]);
});

test("a read-only location can be neither selected nor chosen", async () => {
    await mountLocationList({
        locations: LOCATIONS.slice(0, 1),
        readonly: true,
        validateSelection: () => expect.step("validate"),
    });

    expect("strong[name=location_name]").toHaveText("Shop 1");
    expect(".o_location_selector_number i[data-icon=storefront]").toHaveCount(1);
    expect("button[name=location_name]").toHaveCount(0);
    expect("button:contains(Choose this location)").toHaveCount(0);
});
