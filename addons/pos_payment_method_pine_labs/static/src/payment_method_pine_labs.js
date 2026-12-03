import { electronicPaymentRegistry, PaymentMethod } from "@pos_payment_method/payment_method";

class PaymentMethodPineLabs extends PaymentMethod {
    supportsRefunds() {
        return false;
    }

    supportsReversals() {
        return false;
    }

    pollingIntervalMs() {
        return 5000;
    }
}

electronicPaymentRegistry.add("pine_labs", PaymentMethodPineLabs);
