import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { CashmaticService } from "@pos_cashmatic/cashmatic_service";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

const CENTS_PER_UNIT = 100;

export class PaymentCashmatic extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.cashmaticService = new CashmaticService();
        this.cashmaticService.connect(
            this.payment_method_id.cashmatic_ip,
            this.payment_method_id.cashmatic_username,
            this.payment_method_id.cashmatic_password,
            this.payment_method_id.cashmatic_use_lna
        );
    }

    get paymentLine() {
        return this.getProcessingLine();
    }

    async sendPaymentRequest() {
        if (!this.paymentLine) {
            return false;
        }

        this.cancelling = false;
        const amountInCents = Math.round(this.paymentLine.amount * CENTS_PER_UNIT);
        const reference = this.paymentLine.pos_order_id.name;
        let notDispensed;
        try {
            if (amountInCents < 0) {
                notDispensed = await this.cashmaticService.sendWithdrawalRequest(
                    Math.abs(amountInCents),
                    reference
                );
            } else {
                notDispensed = await this.cashmaticService.sendPaymentRequest(
                    amountInCents,
                    reference
                );
            }
        } catch (error) {
            this.showPaymentError(_t("Cashmatic payment failed: %s", error.message));
            return false;
        }

        if (this.cancelling) {
            return false;
        }

        if (notDispensed > 0) {
            this.showDispenseError(notDispensed);
        }
        return true;
    }

    async sendPaymentCancel() {
        let notDispensed;
        try {
            this.cancelling = true;
            notDispensed = await this.cashmaticService.cancelCurrentPayment();
        } catch (error) {
            this.showPaymentError(_t("Cashmatic cancellation failed: %s", error.message));
            return false;
        }
        if (notDispensed > 0) {
            this.showDispenseError(notDispensed);
        }
        return true;
    }

    onForceDone() {
        this.cashmaticService.cancelCurrentPayment();
    }

    get amountInserted() {
        return this.cashmaticAmountToPosAmount(this.cashmaticService.state.amountInserted);
    }

    get amountDispensed() {
        return this.cashmaticAmountToPosAmount(this.cashmaticService.state.amountDispensed);
    }

    cashmaticAmountToPosAmount(amountInCents) {
        const amount = amountInCents / CENTS_PER_UNIT;
        return this.pos.config.currency_id.round(amount);
    }

    showDispenseError(notDispensed) {
        const message = _t(
            "The cash machine could not dispense %s. Please give the remaining amount to the customer manually.",
            this.pos.formatCurrency(
                this.cashmaticAmountToPosAmount(notDispensed),
                this.pos.config.currency_id.id
            )
        );
        if (!this.isPaymentOrderDisplayed(this.paymentLine)) {
            this.notification.add(message, {
                title: this.paymentErrorTitle,
                type: "danger",
                sticky: true,
            });
            return;
        }
        this.dialog.add(AlertDialog, { title: this.paymentErrorTitle, body: message });
    }

    get paymentErrorTitle() {
        return _t("Cash Machine Error");
    }
}

registry.category("pos_payment_providers").add("cashmatic", PaymentCashmatic);
