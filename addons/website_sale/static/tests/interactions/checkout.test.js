import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, click } from "@odoo/hoot-dom";
import { onRpc } from "@web/../tests/web_test_helpers";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";

setupInteractionWhiteList("website_sale.checkout");
describe.current.tags("interaction_dev");

const deliveryForm = `
    <ul id="o_delivery_methods">
        <li name="o_delivery_method">
            <input name="o_delivery_radio" type="radio" data-dm-id="1" checked="checked"/>
            <span class="o_wsale_delivery_price_badge"/>
        </li>
    </ul>
`;

function addressCard(type, partnerId, selected) {
    return `
        <div
            name="address_card"
            class="card o_address_card ${selected ? "bg-400 border border-primary" : ""}"
            data-address-type="${type}"
            data-partner-id="${partnerId}"
        >
            <div class="card-body">
                <input
                    type="radio"
                    class="o_wsale_address_radio"
                    name="o_${type}_address"
                    value="${partnerId}"
                    ${selected ? 'checked="checked"' : ""}
                />
                <div>Address ${partnerId}</div>
            </div>
        </div>
    `;
}

/**
 * Start the checkout with the delivery addresses 1 (selected) and 2.
 *
 * @param {Object} rates - `rates.pending`, when set, is awaited before answering the requests of
 *     delivery rates, which the checkout waits for when it restarts after an address change.
 * @param {Object} [options]
 * @param {boolean} [options.useDeliveryAsBilling] - Whether the toggle is present and checked.
 */
async function startCheckout(rates = {}, { useDeliveryAsBilling = false } = {}) {
    onRpc("/shop/update_address", async (request) => {
        const { params } = await request.json();
        expect.step(`${params.address_type}:${params.partner_id}`);
        return {};
    });
    onRpc("/shop/delivery_methods", () => deliveryForm);
    onRpc("/shop/set_delivery_method", async () => {
        await rates.pending;
        return { success: true, amount_delivery: "$ 0.00" };
    });
    const { core } = await startInteractions(`
        <div id="shop_checkout">
            <form id="o_delivery_form">${deliveryForm}</form>
            <div id="delivery_address_list">
                ${addressCard("delivery", 1, true)}
                ${addressCard("delivery", 2, false)}
            </div>
            <div id="billing_address_list">
                ${
                    useDeliveryAsBilling
                        ? '<input type="checkbox" id="use_delivery_as_billing" checked="checked"/>'
                        : ""
                }
                ${addressCard("billing", 1, true)}
            </div>
        </div>
    `);
    return core;
}

test("selecting the radio of an address saves it", async () => {
    await startCheckout();

    // Clicking a radio checks it and triggers `change`, as the arrow keys do.
    await click('[data-partner-id="2"] .o_wsale_address_radio');
    expect('[data-partner-id="2"]').toHaveClass("bg-400");
    expect('[data-partner-id="1"][data-address-type="delivery"]').not.toHaveClass("bg-400");
    await expect.waitForSteps(["delivery:2"]);
});

test("clicking an address card checks its radio", async () => {
    await startCheckout();

    await click('[data-partner-id="2"] .card-body > div');
    expect('[data-partner-id="2"] .o_wsale_address_radio').toBeChecked();
    expect('[data-partner-id="1"][data-address-type="delivery"] .o_wsale_address_radio').not.toBeChecked();
    await expect.waitForSteps(["delivery:2"]);
});

test("an address checked while the checkout restarts is saved once it has restarted", async () => {
    const rates = {};
    const core = await startCheckout(rates);

    const { promise, resolve } = Promise.withResolvers();
    rates.pending = promise;
    await click('[data-partner-id="2"] .o_wsale_address_radio');
    await expect.waitForSteps(["delivery:2"]);
    // The checkout restarts and waits for the delivery rates before listening again.
    await animationFrame();

    await click('[data-partner-id="1"][data-address-type="delivery"] .o_wsale_address_radio');
    expect('[data-partner-id="1"][data-address-type="delivery"] .o_wsale_address_radio').toBeChecked();
    expect('[data-partner-id="2"]').toHaveClass("bg-400");
    expect.verifySteps([]);

    resolve();
    await core.isReady;
    expect('[data-partner-id="1"][data-address-type="delivery"]').toHaveClass("bg-400");
    expect('[data-partner-id="2"]').not.toHaveClass("bg-400");
    await expect.waitForSteps(["delivery:1"]);
});

test("the old billing address is not saved again when the delivery address has no billing card", async () => {
    const core = await startCheckout({}, { useDeliveryAsBilling: true });
    expect('[data-address-type="billing"]').toHaveClass("bg-400");

    await click('[data-partner-id="2"] .card-body > div');
    await expect.waitForSteps(["delivery:2"]);
    // The checkout restarts once the delivery methods are updated.
    await animationFrame();
    await core.isReady;
    await animationFrame();

    expect('[data-partner-id="2"]').toHaveClass("bg-400");
    expect('[data-address-type="billing"]').not.toHaveClass("bg-400");
    expect('[data-address-type="billing"] .o_wsale_address_radio').not.toBeChecked();
    expect.verifySteps([]);
});
