import { AlertDialog, ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { handleRPCError } from "./error_handlers";
import { ask } from "./make_awaitable_dialog";

export class UserInteractionRequiredError extends Error {}

// The validated order acts as the current one, and any dialog or screen change stops the
// validation instead of showing over the order the cashier is working on. Once the order is
// saved, a dialog no longer stops it: its message is kept for the cashier's notification.
function makeBackgroundPos(validation, pos) {
    const dialog = {
        add(component, props, options) {
            if (validation.order.state === "draft") {
                throw new UserInteractionRequiredError();
            }
            if (props?.body) {
                validation.backgroundMessages.push(String(props.body));
            }
            options?.onClose?.();
            return () => {};
        },
        closeAll() {},
    };
    return new Proxy(pos, {
        get(target, key) {
            if (key === "dialog") {
                return dialog;
            }
            if (key === "getOrder") {
                return () => validation.order;
            }
            if (key === "navigate" || key === "selectPartner") {
                return () => {
                    throw new UserInteractionRequiredError();
                };
            }
            const value = Reflect.get(target, key);
            return typeof value === "function" ? value.bind(target) : value;
        },
    });
}

/**
 * This class contains all methods related to order validation. Previously,
 * these methods were only used on the payment screen, but now that we have quick
 * order validation, they are used in different places.
 *
 * All behaviors related to order validation must be found in this class.
 *
 * @param {Object} params - The parameters for the order validation.
 * @param {Object} params.pos - The pos_store instance.
 * @param {Object} params.order - The order to validate.
 * @param {Object} [params.fastPaymentMethod=null] - The payment method to use for fast payment validation.
 * @param {boolean} [params.background=false] - Validate without any screen change or dialog,
 *  see validateInBackground.
 */
export default class OrderPaymentValidation {
    constructor({ pos, orderUuid, fastPaymentMethod = null, background = false }) {
        this.setup({ pos, orderUuid, fastPaymentMethod, background });
    }

    setup(vals) {
        this.background = Boolean(vals.background);
        this.backgroundMessages = [];
        this.orderUuid = vals.orderUuid;
        this.pos = this.background ? makeBackgroundPos(this, vals.pos) : vals.pos;
        this.payment_methods_from_config = this.pos.config.payment_method_ids
            .slice()
            .sort((a, b) => a.sequence - b.sequence);
        if (vals.fastPaymentMethod) {
            this.order.addPaymentline(vals.fastPaymentMethod);
        }
    }

    get order() {
        return this.pos.models["pos.order"].getBy("uuid", this.orderUuid);
    }

    get nextPage() {
        if (this.pos.config.set_tip_after_payment && !this.order.is_tipped) {
            if (this.order.adjustableTipLine) {
                return {
                    page: "TipScreen",
                    params: { orderUuid: this.order.uuid },
                };
            }
        }

        return {
            page: "FeedbackScreen",
            params: {
                orderUuid: this.order.uuid,
            },
        };
    }

    get paymentLines() {
        return this.order.payment_ids;
    }

    /**
     * This method can be overridden to perform checks before starting the order validation process.
     */
    async beforePostPushOrderResolve(order, order_server_ids) {
        return true;
    }

    /**
     * This method can be overridden to perform checks before starting the order validation process.
     */
    shouldDownloadInvoice() {
        if (!this.pos.config.canInvoice) {
            return false;
        }
        return true;
    }

    async shouldHideValidationBehindFeedbackScreen() {
        if (this.background) {
            await this.finalizeValidation();
            return;
        }
        const nextPage = this.nextPage;
        const waitForFn = async () => {
            await this.finalizeValidation();
        };
        if (nextPage.page === "FeedbackScreen") {
            nextPage.params.waitFor = waitForFn();
        } else if (nextPage.page === "TipScreen" && !this.pos.config.module_pos_restaurant) {
            nextPage.params.finalizeValidation = waitForFn;
        } else {
            try {
                this.pos.env.services.ui.block();
                const response = await this.finalizeValidation();
                if (response instanceof RPCError) {
                    return false;
                }
            } finally {
                this.pos.env.services.ui.unblock();
            }
        }

        this.pos.navigate(nextPage.page, nextPage.params);
    }

    async validateOrder(isForceValidate) {
        if ((await this.askBeforeValidation()) === false) {
            return false;
        }
        if ((await this._askForCustomerIfRequired()) === false) {
            return false;
        }
        if (!this.background) {
            this.pos.numberBuffer.capture();
        }
        if (!this.checkCashRoundingHasBeenWellApplied()) {
            return false;
        }
        if (await this.isOrderValid(isForceValidate)) {
            // remove pending payments before finalizing the validation
            const toRemove = [];
            for (const line of this.paymentLines) {
                if (!line.isDone() || line.amount === 0) {
                    toRemove.push(line);
                }
            }

            for (const line of toRemove) {
                this.order.removePaymentline(line);
            }

            await this.shouldHideValidationBehindFeedbackScreen();
            return true;
        }

        return false;
    }

    async finalizeValidation() {
        if (this.order.isPaidWithCash() || this.order.change) {
            this.pos.openCashbox();
        }

        if (!this.order.finalized) {
            // Only update the datetime for normal orders not for the update
            this.order.date_order = serializeDateTime(luxon.DateTime.now());
        }
        for (const line of this.paymentLines) {
            if (!line.amount === 0) {
                this.order.removePaymentline(line);
            }
        }

        this.pos.addPendingOrder([this.order.id]);
        this.order.state = "paid";
        this.pos.data.localUnsyncedPaidOrderUuids().add(this.order.uuid);

        this.sendProcessingValidationToCustomerDisplay(true);
        try {
            // 1. Default the source to pos, keeping the original one (e.g. self-order) if already set.
            this.order.source = this.order.source || "pos";
            const syncOrderResult = await this.pos.syncAllOrders({ throw: true });
            if (!syncOrderResult) {
                return false;
            }

            // 2. Invoice, should not stop the validation process but a dialog is shown if an
            // error occurred.
            if (
                this.pos.config.use_download_invoice &&
                this.shouldDownloadInvoice() &&
                this.order.isToInvoice()
            ) {
                if (this.order.raw.account_move) {
                    await this.pos.env.services.account_move.downloadPdf(
                        this.order.raw.account_move
                    );
                } else {
                    this.pos.dialog.add(AlertDialog, {
                        title: _t("Backend Invoice"),
                        body: _t(
                            "An error occurred while trying to generate an invoice. Try again from the order tab or generate the invoice from the backend."
                        ),
                    });
                }
            }

            // 3. Post process.
            const postPushOrders = syncOrderResult.filter((order) => order.waitForPushOrder());
            if (postPushOrders.length > 0) {
                await this.postPushOrderResolve(postPushOrders.map((order) => order.id));
            }

            return await this.afterOrderValidation(!!syncOrderResult && syncOrderResult.length > 0);
        } catch (error) {
            return this.handleValidationError(error);
        } finally {
            this.sendProcessingValidationToCustomerDisplay(false);
        }
    }

    sendProcessingValidationToCustomerDisplay(processingValidation) {
        if (!this.background) {
            this.pos.customerDisplay.send({ processingValidation });
        }
    }

    async postPushOrderResolve(ordersServerId) {
        const postPushResult = await this.beforePostPushOrderResolve(this.order, ordersServerId);
        if (!postPushResult) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Error: no internet connection."),
                body: _t("Some, if not all, post-processing after syncing order failed."),
            });
        }
    }

    async afterOrderValidation() {
        // Always show the next screen regardless of error since pos has to
        // continue working even offline.
        await this.pos.checkPreparationStateAndSentOrderInPreparation(this.order, {
            orderDone: true,
            silent: this.background,
        });

        if (this.order.nb_print === 0 && this.pos.config.autoPrint) {
            const invoiced_finalized = this.order.isToInvoice() ? this.order.finalized : true;
            if (invoiced_finalized && this.background) {
                this.printResult = await this.pos.ticketPrinter.printOrderReceipt({
                    order: this.order,
                    webFallback: false,
                    silent: true,
                });
            } else if (invoiced_finalized) {
                this.pos.ticketPrinter.printOrderReceipt({ order: this.order });
            }
        }
    }

    // Override to exclude the cases that need the cashier
    canValidateInBackground() {
        return Boolean(
            this.pos.config.auto_validate_electronic_payment &&
                this.nextPage.page === "FeedbackScreen" &&
                this.order.toBeValidate() &&
                !this.order.isToInvoice() &&
                !this.order.isRefundInProcess()
        );
    }

    async validateInBackground() {
        if (!this.canValidateInBackground()) {
            return false;
        }
        try {
            await this.validateOrder(false);
            await this.afterValidation;
        } catch (error) {
            // Reported like in handleValidationError, the cashier is still told about the order
            if (!(error instanceof UserInteractionRequiredError)) {
                Promise.reject(error);
            }
        }
        return this.order.finalized;
    }

    /**
     * This method can be overridden to perform checks before starting the order validation process.
     */
    async askBeforeValidation() {
        return true;
    }

    handleValidationError(error) {
        if (error instanceof ConnectionLostError) {
            // Bypass the 300ms debounce to immediately persist the paid order to IndexedDB.
            // Without this, a page reload within the debounce window permanently loses the order.
            this.pos.data.synchronizeLocalDataInIndexedDB();
            this.afterValidation = this.afterOrderValidation();
            Promise.reject(error);
        } else if (error instanceof RPCError) {
            this.order.state = "draft";
            handleRPCError(error, this.pos.dialog);
        } else {
            throw error;
        }
        return error;
    }

    checkCashRoundingHasBeenWellApplied() {
        const useRound = this.pos.config.hasCashRounding;
        if (!useRound) {
            return true;
        }

        const cashRounding = this.pos.config.rounding_method;
        const order = this.pos.getOrder();
        const currency = this.pos.currency;
        for (const payment of order.payment_ids) {
            if (payment.payment_method_id.type !== "cash") {
                continue;
            }

            const amountPaid = payment.getAmount();
            const expectedAmountPaid = cashRounding.round(amountPaid);
            if (currency.isZero(expectedAmountPaid - amountPaid)) {
                continue;
            }

            this.pos.dialog.add(AlertDialog, {
                title: _t("Rounding error in payment lines"),
                body: _t(
                    "The amount of your payment lines must be rounded to validate the transaction.\n" +
                        "The rounding precision is %(rounding)s so you should set %(expectedAmount)s as payment amount instead of %(paidAmount)s.",
                    {
                        rounding: cashRounding.rounding.toFixed(this.pos.currency.decimal_places),
                        expectedAmount: expectedAmountPaid.toFixed(
                            this.pos.currency.decimal_places
                        ),
                        paidAmount: amountPaid.toFixed(this.pos.currency.decimal_places),
                    }
                ),
            });
            return false;
        }
        return true;
    }

    async isOrderValid(isForceValidate) {
        if (this.order.isRefundInProcess()) {
            return false;
        }

        if (this.order.getOrderlines().length === 0 && this.order.isToInvoice()) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Empty Order"),
                body: _t(
                    "There must be at least one product in your order before it can be validated and invoiced."
                ),
            });
            return false;
        }

        if (this.shouldAskForPartner()) {
            const confirmed = await ask(this.pos.dialog, {
                title: _t("Please select the Customer"),
                body: _t("Select a customer with a valid address."),
                confirmLabel: _t("Customer"),
            });
            if (confirmed) {
                const partner = await this.pos.selectPartner();
                if (!partner) {
                    return false;
                }
            } else {
                return false;
            }
        }

        if (!this.order.presetRequirementsFilled) {
            const { field, message } = this.order.uiState.requiredPartnerDetails || {};
            this.pos.dialog.add(AlertDialog, {
                title: field ? _t("%s required", field) : _t("Missing required"),
                body: message || _t("Some required information is missing."),
            });
            return false;
        }

        if (
            !this.pos.currency.isZero(this.order.priceIncl) &&
            this.order.payment_ids.length === 0
        ) {
            this.pos.notification.add(_t("Select a payment method to validate the order."));
            return false;
        }

        if (!this.order.toBeValidate() || this.invoicing) {
            return false;
        }

        // The exact amount must be paid if there is no cash payment method defined.
        if (
            Math.abs(this.order.priceIncl - this.order.amountPaid + this.order.appliedRounding) >
            0.00001
        ) {
            if (!this.pos.models["pos.payment.method"].some((pm) => pm.type === "cash")) {
                this.pos.dialog.add(AlertDialog, {
                    title: _t("Cannot return change without a cash payment method"),
                    body: _t(
                        "There is no cash payment method available in this point of sale to handle the change.\n\n Please pay the exact amount or add a cash payment method in the point of sale settings."
                    ),
                });
                return false;
            }
        }

        // if the change is too large, it's probably an input error, make the user confirm.
        if (
            !isForceValidate &&
            this.order.priceIncl > 0 &&
            this.order.priceIncl * 1000 < this.order.amountPaid
        ) {
            this.pos.dialog.add(ConfirmationDialog, {
                title: _t("Please Confirm Large Amount"),
                body:
                    _t("Are you sure that the customer wants to  pay") +
                    " " +
                    this.pos.formatCurrency(this.order.amountPaid) +
                    " " +
                    _t("for an order of") +
                    " " +
                    this.pos.formatCurrency(this.order.priceIncl) +
                    " " +
                    _t('? Clicking "Confirm" will validate the payment.'),
                confirm: () => this.validateOrder(true),
            });
            return false;
        }

        if (!this.order._isValidEmptyOrder()) {
            return false;
        }

        return true;
    }

    shouldAskForPartner() {
        return this.order.isToInvoice() && !this.order.getPartner();
    }

    async _askForCustomerIfRequired() {
        const splitPayments = this.order.payment_ids.filter(
            (payment) => payment.payment_method_id.type == "pay_later"
        );
        if (splitPayments.length && !this.order.getPartner()) {
            const paymentMethod = splitPayments[0].payment_method_id;
            const confirmed = await ask(this.pos.dialog, {
                title: _t("Customer Required"),
                body: _t("Customer is required for %s payment method.", paymentMethod.name),
            });
            if (confirmed) {
                await this.pos.selectPartner();
            }
            return false;
        }
    }
}
