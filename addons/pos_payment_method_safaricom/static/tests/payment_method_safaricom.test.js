import {
    animationFrame,
    beforeEach,
    click,
    edit,
    expect,
    queryAllTexts,
    test,
    waitUntil,
} from "@odoo/hoot";
import {
    defineModels,
    models,
    mountWithCleanup,
    runTestScope,
} from "@web/../tests/web_test_helpers";
import { defineBusModels } from "../../../bus/static/tests/bus_test_helpers";
import { PaymentMethodSafaricom } from "../src/payment_method_safaricom";
import { MainComponentsContainer } from "@web/core/main_components_container";

beforeEach(async () => {
    await mountWithCleanup(MainComponentsContainer);
});

class PosElectronicPayment extends models.ServerModel {
    _name = "pos.electronic.payment";

    init_payment_method(id) {
        return { safaricom_payment_type: id === 1 ? "mpesa_express" : "lipa_na_mpesa" };
    }

    start_payment(id, amount, currencyId, extraArgs) {
        if (extraArgs?.phone_number === "456") {
            return {
                transaction_id: "edited_phone_test",
                status: "pending",
            };
        }
        return {
            transaction_id: "test_qr_transaction",
            qr_code_img: "mockQr",
            status: "pending",
        };
    }

    safaricom_mark_transaction_used() {
        return true;
    }
}

class LipaTransaction extends models.ServerModel {
    _name = "transaction.lipa.na.mpesa";

    _records = [
        {
            id: 1,
            trans_id: "ABC123",
            name: "A Test Customer",
            number: "12345",
            amount: 10,
            received_at: "2025-01-01 00:00:00",
        },
    ];
}

defineModels([PosElectronicPayment, LipaTransaction]);
defineBusModels();

test("non-integer payment amount is rejected", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodSafaricom(1));

    await expect(paymentMethod.startPayment(5.5)).rejects.toThrow(
        "Cannot process M-Pesa transactions with decimal amounts. Please use whole units."
    );
});

test("phone number popup opens for m-pesa payments", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodSafaricom(1));

    const startPaymentPromise = paymentMethod.startPayment(5, 1, { phone_number: "123" });
    await animationFrame();

    expect(".o_input").toHaveValue("123");
    await click(".o_input");
    await edit("456");
    await click(".btn-primary");

    expect(startPaymentPromise).resolves.toEqual({
        transaction_id: "edited_phone_test",
        status: "pending",
    });
});

test("transaction popup opens for lipa payments", async () => {
    const paymentMethod = await runTestScope(() => new PaymentMethodSafaricom(2));

    let paymentResult = null;
    const startPaymentResult = await paymentMethod.startPayment(
        5,
        1,
        {},
        (result) => (paymentResult = result)
    );

    expect(startPaymentResult).toEqual({
        qr_code_img: "mockQr",
        transaction_id: "test_qr_transaction",
        status: "pending",
    });

    await animationFrame();
    expect(queryAllTexts("td")).toEqual([
        "A Test Customer",
        "12345",
        "10",
        "2025-01-01 00:00:00",
        "ABC123",
        "Accept",
    ]);
    await click("td > .btn");
    await waitUntil(() => paymentResult);

    expect(paymentResult).toEqual({
        card_type: "M-Pesa",
        cardholder_name: "12345",
        final_amount: 10,
        final_transaction_id: "ABC123",
        status: "paid",
        transaction_id: "test_qr_transaction",
    });
});
