import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { GloryErrorDialog } from "@pos_glory_cash/app/components/glory_error_dialog";
import { CancelDialog } from "@pos_glory_cash/app/components/cancel_dialog";
import { GLORY_STATUS_STRING } from "@pos_glory_cash/utils/constants";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { GloryService } from "@pos_glory_cash/glory_service";

const CONNECT_TIMEOUT_MS = 5000;

export class PaymentGlory extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.cancellationResolver = null;
        this.firstStatusReceived = false;
        this.closeErrorDialog = null;
        this.gloryService = new GloryService(this.onStatusChange.bind(this));

        try {
            this.gloryService.connect(
                this.payment_method_id.glory_websocket_address,
                this.payment_method_id.glory_username,
                this.payment_method_id.glory_password,
                this.payment_method_id.glory_use_lna
            );
        } catch (error) {
            this.showPaymentError(error.message);
            return;
        }

        setTimeout(() => {
            if (this.gloryService.status === "DISCONNECTED") {
                this.onStatusChange("DISCONNECTED");
            }
        }, CONNECT_TIMEOUT_MS);
    }

    onStatusChange(newStatus) {
        const isFirstStatus = !this.firstStatusReceived;
        this.firstStatusReceived = true;

        if (isFirstStatus && newStatus !== "IDLE" && this.paymentLine) {
            this.gloryService
                .resumePayment()
                .then((gloryResult) => this.handlePaymentResult(gloryResult))
                .then((paymentResult) => {
                    const line = this.paymentLine;
                    if (line) {
                        this.handleLostPaymentResponse(line, paymentResult);
                    }
                });
        }

        if (this.closeErrorDialog && !["ERROR", "WAITING_ERROR_RECOVERY"].includes(newStatus)) {
            this.closeErrorDialog();
            this.closeErrorDialog = null;
        }

        switch (newStatus) {
            case "IDLE": {
                const staleLine = isFirstStatus && this.paymentLine;
                if (staleLine) {
                    staleLine.pos_order_id.removePaymentline(staleLine);
                }
                return;
            }
            case "DISCONNECTED": {
                this.showPaymentError(
                    _t(
                        "Failed to connect to Glory cash machine, please ensure it is switched on and connected to the network."
                    )
                );
                return;
            }
            case "BAD_CREDENTIALS": {
                this.showPaymentError(
                    _t(
                        "Failed to login to Glory cash machine, please check the configured username and password."
                    )
                );
                return;
            }
            case "WAITING_ERROR_RECOVERY": {
                this.closeErrorDialog = this.dialog.add(GloryErrorDialog, {
                    errorCode: this.gloryService.state.errorCode,
                    errorGif: this.gloryService.state.errorGif,
                    reset: () => this.gloryService.reset(),
                });
                return;
            }
            case "WAITING_CANCEL": {
                if (this.paymentLine) {
                    this.showCancelDialog(
                        _t(
                            "There is insufficient change in the cash machine to handle the payment. It must be cancelled to continue."
                        )
                    );
                }
                return;
            }
        }
    }

    get status() {
        return GLORY_STATUS_STRING[this.gloryService.status] ?? this.gloryService.status;
    }

    get amountInserted() {
        return this.gloryAmountToPosAmount(this.gloryService.state.amountInserted);
    }

    get paymentLine() {
        return this.getProcessingLine();
    }

    getDenominationsWithStatus(status) {
        return this.gloryService.state.inventory
            .filter((denomination) => denomination.status === status)
            .map((denomination) => ({
                ...denomination,
                value: this.gloryAmountToPosAmount(denomination.value),
            }));
    }

    get currentErrorMessage() {
        if (
            this.gloryService.status !== "ERROR" &&
            this.gloryService.status !== "WAITING_ERROR_RECOVERY"
        ) {
            return null;
        }
        return (
            this.gloryService.state.lastDeviceError ??
            _t("The cash machine has an error, please consult its display for details.")
        );
    }

    async sendPaymentRequest(line) {
        if (!this.paymentLine) {
            return false;
        }

        if (this.paymentLine.amount < 0 && this.pos.accessRight.loggedCashier._role !== "manager") {
            this.showPaymentError(_t("Only managers can withdraw cash from the cash machine."));
            return false;
        }

        const amountInCents = Math.round(
            this.paymentLine.amount * Math.pow(10, this.pos.currency.decimal_places)
        );
        const paymentResult = await this.gloryService.sendPaymentRequest(amountInCents);
        return this.handlePaymentResult(paymentResult);
    }

    async handlePaymentResult(paymentResult) {
        if (!this.paymentLine) {
            console.warn("Glory payment response received, but no payment in progress");
            return false;
        }

        if (this.cancellationResolver) {
            this.cancellationResolver();
            this.cancellationResolver = null;
        }

        switch (paymentResult.status) {
            case "DISCONNECTED":
            case "BAD_CREDENTIALS": {
                this.showPaymentError(_t("The cash machine is disconnected."));
                return false;
            }
            case "ERROR":
            case "WAITING_ERROR_RECOVERY": {
                this.closeErrorDialog = this.dialog.add(GloryErrorDialog, {
                    errorCode: this.gloryService.state.errorCode,
                    errorGif: this.gloryService.state.errorGif,
                    reset: () => this.gloryService.reset(),
                });
                return false;
            }
            case "COLLECTING":
            case "WAITING_REPLENISHMENT": {
                this.showPaymentError(
                    _t(
                        "The cash machine is currently in collection/replenishment mode, please finish this process on the machine before making a payment."
                    )
                );
                return false;
            }
            case "SUCCESS": {
                this.setPaymentInfo(paymentResult, true);
                return true;
            }
            case "CHANGE_SHORTAGE": {
                const amountToRefund =
                    this.gloryAmountToPosAmount(
                        paymentResult.cashGiven - paymentResult.cashReturned
                    ) - this.paymentLine.amount;
                const message = _t(
                    "There is insufficient cash in the machine to give change. You will need to refund %s via another method.",
                    this.pos.formatCurrency(amountToRefund)
                );
                if (paymentResult.cashGiven === 0 && paymentResult.cashReturned === 0) {
                    // This is the case where we requested a refund but it could not be processed
                    this.showPaymentError(message);
                    return false;
                }
                this.showChangeShortageError(message);
                this.setPaymentInfo(paymentResult, false);
                return true;
            }
            case "CANCEL_CHANGE_SHORTAGE": {
                const amountToRefund = this.gloryAmountToPosAmount(
                    paymentResult.cashGiven - paymentResult.cashReturned
                );
                this.showPaymentError(
                    _t(
                        "The cash machine is unable to return the inserted cash, please refund the client %s via another method.",
                        this.pos.formatCurrency(amountToRefund)
                    )
                );
                return false;
            }
            case "DEVICE_ERROR": {
                this.dialog.add(GloryErrorDialog, {
                    message: _t(
                        "There is an error with the bill or coin device. The machine will now be reset and the contents verified. Once this is complete, the amount that must be returned to the customer will be displayed."
                    ),
                    errorCode: this.gloryService.state.errorCode,
                    errorGif: this.gloryService.state.errorGif,
                });
                this.gloryService.reset(true);

                const difference =
                    await this.gloryService.waitForIncompleteTransactionAndReturnInventoryDifference();
                const amountToRefund =
                    this.gloryAmountToPosAmount(difference) - this.paymentLine.amount;
                this.showChangeShortageError(
                    _t(
                        "There is insufficient cash in the machine to give change. You will need to refund %s via another method.",
                        this.pos.formatCurrency(amountToRefund)
                    )
                );

                paymentResult.cashGiven = difference;
                this.setPaymentInfo(paymentResult, false);
                return true;
            }
            case "WAITING_CASH_OUT_REMOVE":
            case "WAITING_CASH_IN_REMOVE": {
                this.showPaymentError(
                    _t(
                        "Please remove the cash from the exit of the cash machine before starting a transaction."
                    )
                );
                return false;
            }
            case "WAITING_INVENTORY": {
                this.showPaymentError(
                    _t(
                        "The cash machine is busy counting its inventory, please wait a few seconds and retry."
                    )
                );
                return false;
            }
            case "OCCUPIED_BY_OTHER": {
                this.showPaymentError(_t("The cash machine is in use by another POS."));
                return false;
            }
            case "EXCLUSIVE_ERROR": {
                if (this.gloryService.status === "IDLE") {
                    this.showPaymentError(
                        _t(
                            "The cash machine is not ready to start a transaction. Check all the covers are closed and then try again."
                        )
                    );
                } else {
                    this.showCancelDialog(
                        _t(
                            "The cash machine is busy with another operation. Do you want to cancel it?"
                        )
                    );
                }
                return false;
            }
            case "AUTO_RECOVERY_FAILURE": {
                this.showPaymentError(
                    _t(
                        "The payment failed due to an unrecoverable error - see the cash machine screen for details."
                    )
                );
                return false;
            }
            case "CANCEL": {
                return false;
            }
            default: {
                this.showPaymentError(
                    _t("The payment failed for an unknown reason: %s", paymentResult.status)
                );
                return false;
            }
        }
    }

    async sendPaymentCancel(line) {
        const cancelResult = await this.gloryService.initiatePaymentCancel();

        if (cancelResult === "DISCONNECTED") {
            this.showPaymentError(_t("The cash machine is disconnected."));
            return false;
        }

        if (cancelResult !== "SUCCESS") {
            this.showPaymentError(
                _t("Failed to cancel cash machine transaction: %s.", cancelResult)
            );
            return false;
        }

        const cancelPromise = new Promise((resolve) => {
            this.cancellationResolver = resolve;
        });
        return await cancelPromise;
    }

    /**
     * @param {{ status: string, cashGiven?: number, cashReturned?: number, transactionId?: string }} paymentResponse
     */
    setPaymentInfo(paymentResponse) {
        const { transactionId, cashGiven, cashReturned } = paymentResponse;
        this.paymentLine.transaction_id = transactionId;
        this.paymentLine.setAmount(this.gloryAmountToPosAmount(cashGiven - cashReturned));
    }

    gloryAmountToPosAmount(amountInCents) {
        const amount = amountInCents / Math.pow(10, this.pos.currency.decimal_places);
        return this.pos.config.currency_id.round(amount);
    }

    showChangeShortageError(message) {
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

    showCancelDialog(message) {
        this.dialog.add(CancelDialog, {
            message,
            cancel: async () => {
                const cancelStatus = await this.gloryService.initiatePaymentCancel();
                if (
                    cancelStatus !== "SUCCESS" &&
                    !["IDLE", "RESETTING"].includes(this.gloryService.status)
                ) {
                    await this.gloryService.reset();
                }
            },
        });
    }
}

registry.category("pos_payment_providers").add("glory", PaymentGlory);
