import { registerPosModel } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { models } from "@web/../tests/web_test_helpers";

export class PosElectronicPayment extends models.ServerModel {
    _name = "pos.electronic.payment";

    start_payment() {
        return {
            status: "pending",
            qr_code_data: "mockQr",
        };
    }

    init_payment_method() {
        return { qr_code_method: "sepa_qr" };
    }

    _records = [
        {
            id: 101,
            name: "QR Code",
            integration_type: "qr",
            payment_provider: "bank_qr",
        },
    ];
}

registerPosModel(PosElectronicPayment);
