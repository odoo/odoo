import { PosPaymentMethod } from "@point_of_sale/../tests/unit/data/pos_payment_method.data";

PosPaymentMethod._records = [
    ...PosPaymentMethod._records,
    {
        id: 10,
        name: "Pine Labs",
        type: "bank",
        sequence: 1,
        payment_method_type: "terminal",
        use_payment_terminal: "pine_labs",
    },
];
