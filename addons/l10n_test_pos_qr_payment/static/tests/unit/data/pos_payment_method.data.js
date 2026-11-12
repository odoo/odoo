import { PosPaymentMethod } from "@point_of_sale/../tests/unit/data/pos_payment_method.data";

PosPaymentMethod._records = [
    ...PosPaymentMethod._records,
    {
        id: 101,
        name: "QR Code",
        type: "bank",
        image: false,
        sequence: 1,
        payment_method_type: "qr",
        payment_provider: "bank_qr",
        electronic_payment_id: 101,
    },
];
