import { _t } from "@web/core/l10n/translation";
import { delay } from "@web/core/utils/concurrency";
import { PaymentInterface } from "@point_of_sale/app/utils/payment/payment_interface";
import { registry } from "@web/core/registry";

export class PaymentWorldline extends PaymentInterface {
    setup() {
        super.setup(...arguments);
        this.paymentLineResolvers = {};
        // Payment line uuid -> resolver of a cancellation
        this.cancelResolvers = {};

        this.connectWebSocket("WORLDLINE_API_PAYMENT_STATUS", (payload) => {
            if (payload.pos_session_id !== this.pos.session.id) {
                return;
            }
            const paymentLine = this.pos.models["pos.payment"].getBy("uuid", payload.payment_uuid);
            const paymentInterface = paymentLine?.payment_interface;
            if (
                paymentInterface instanceof PaymentWorldline &&
                paymentInterface._isPending(paymentLine)
            ) {
                paymentInterface.handleWorldlineStatusResponse(paymentLine, payload);
            }
        });

        this._resumePendingTransactions();
    }

    /**
     * Keep listening for payment confirmations after web page refresh
     */
    _resumePendingTransactions() {
        const pendingLines = this.pos.models["pos.payment"].filter(
            (line) =>
                line.payment_method_id?.id === this.payment_method_id.id &&
                line.uiState?.worldlineExchangeId &&
                this._isPending(line)
        );
        for (const paymentLine of pendingLines) {
            this._trackTransaction(paymentLine).then((success) =>
                this.handleLostPaymentResponse(paymentLine, success)
            );
        }
    }

    _isPending(paymentLine) {
        return !paymentLine.isDone() && paymentLine.getPaymentStatus() !== "retry";
    }

    async sendPaymentRequest(line) {
        await super.sendPaymentRequest(...arguments);
        return this._createWorldlineTransaction(line, line.amount >= 0 ? "CardPayment" : "Refund");
    }

    async _createWorldlineTransaction(paymentLine, transactionType) {
        try {
            const data = await this.callPaymentMethod("worldline_create_transaction", [
                [paymentLine.payment_method_id.id],
                transactionType,
                Math.abs(paymentLine.amount),
                paymentLine.uuid,
                this.pos.session.id,
            ]);
            // Transaction failure/cancellation/etc.
            if (data.error) {
                this._showWorldlineError(data.error, paymentLine);
                return false;
            }
            // Stored in uiState so it is persisted in IndexedDB and the transaction
            // can still be cancelled after a page refresh.
            paymentLine.uiState.worldlineExchangeId = data.exchange_id;
            paymentLine.setPaymentStatus("waitingCard");
            return this._trackTransaction(paymentLine);
        } catch (error) {
            this._showWorldlineError(error, paymentLine);
            return false;
        }
    }

    async sendPaymentCancel(paymentLine) {
        const exchangeId = paymentLine.uiState.worldlineExchangeId;
        if (!exchangeId) {
            this._showWorldlineError(
                "Cannot cancel a Worldline payment line without an exchange ID with uuid " +
                    paymentLine.uuid,
                paymentLine
            );
            this._popPaymentResolver(paymentLine)?.(false);
            return true;
        }
        try {
            const data = await this.callPaymentMethod("worldline_cancel_transaction", [
                [paymentLine.payment_method_id.id],
                exchangeId,
                paymentLine.uuid,
                this.pos.session.id,
            ]);
            if (data.error) {
                this._showWorldlineError(data.error, paymentLine);
                return false;
            }
        } catch (error) {
            this._showWorldlineError(error, paymentLine);
            return false;
        }
        // It's impossible to confirm a cancellation sent from PoS by status polling
        // We cannot rely on 200 OK abort endpoint response so the only way to confirm this is through the webhook
        const { promise, resolve } = Promise.withResolvers();
        this.cancelResolvers[paymentLine.uuid] = resolve;
        return promise;
    }

    /**
     * Settle the promises still pending for a payment line set to "retry" without any Worldline response
     * (ex: "Force Cancel"), otherwise the payment screen keeps waiting for the terminal payment.
     */
    releasePendingTransaction(paymentLine) {
        this._popCancelResolver(paymentLine)?.(true);
        this._popPaymentResolver(paymentLine)?.(false);
    }

    _popPaymentResolver(paymentLine) {
        const resolver = this.paymentLineResolvers[paymentLine.uuid];
        delete this.paymentLineResolvers[paymentLine.uuid];
        return resolver;
    }

    _popCancelResolver(paymentLine) {
        const resolver = this.cancelResolvers[paymentLine.uuid];
        delete this.cancelResolvers[paymentLine.uuid];
        return resolver;
    }

    /**
     * Wait for the outcome of the transaction stored in the payment line uiState,
     * through the webhook notification or the status polling.
     */
    _trackTransaction(paymentLine) {
        const { promise, resolve } = Promise.withResolvers();
        this.paymentLineResolvers[paymentLine.uuid] = resolve;
        this._pollWorldlineStatus(paymentLine);
        return promise;
    }

    async _pollWorldlineStatus(paymentLine) {
        const exchangeId = paymentLine.uiState.worldlineExchangeId;
        // Note: there is no way to confirm a cancellation through polling
        // /status endpoint returns the same JSON before and after the cancellation ("pending")

        const deadline = Date.now() + 120000; // 2 minutes
        let errorShown = false;
        while (Date.now() < deadline) {
            await delay(5000);
            // Stop once the payment is resolved by the webhook or cancelled.
            if (!this.paymentLineResolvers[paymentLine.uuid]) {
                return;
            }
            let data;
            try {
                data = await this.callPaymentMethod("worldline_get_transaction_status", [
                    [paymentLine.payment_method_id.id],
                    exchangeId,
                ]);
            } catch {
                continue;
            }
            if (!this.paymentLineResolvers[paymentLine.uuid]) {
                return;
            }
            if (data.status !== "done") {
                // Show a request error (e.g. terminal unreachable) once, but keep polling:
                // the transaction may still complete on the terminal.
                if (data.error && !errorShown) {
                    errorShown = true;
                    this._showWorldlineError(data.error, paymentLine);
                }
                continue;
            }
            this.handleWorldlineStatusResponse(paymentLine, data);
            return;
        }
        const resolver = this._popPaymentResolver(paymentLine);
        if (resolver && !paymentLine.isDone()) {
            paymentLine.setPaymentStatus("force_done");
            this._showWorldlineError(
                _t("The transaction status could not be confirmed. Please check the terminal."),
                paymentLine
            );
        }
        resolver?.(false);
    }

    handleWorldlineStatusResponse(paymentLine, payload) {
        paymentLine.transaction_id = payload.transaction_id;
        const cancelResolver = this._popCancelResolver(paymentLine);
        // Transaction successful
        if (payload.success) {
            paymentLine.card_brand = payload.card_brand;
            paymentLine.card_no = payload.card_no;
            paymentLine.payment_method_authcode = payload.payment_method_authcode;
        } else if (!cancelResolver) {
            // Transaction failed
            this._showWorldlineError(
                payload.error ?? _t("The transaction was declined or failed. Please try again."),
                paymentLine
            );
        }
        cancelResolver?.(true);

        const resolver = this._popPaymentResolver(paymentLine);
        if (resolver) {
            resolver(payload.success);
        } else {
            this.handleLostPaymentResponse(paymentLine, payload.success);
        }
    }

    _extractErrorMessage(error) {
        if (typeof error === "string") {
            return error;
        }
        if (error.name === "RPC_ERROR") {
            return error.data.message;
        }
        return error.message;
    }

    _showWorldlineError(error, paymentLine) {
        this.showPaymentError(this._extractErrorMessage(error), {
            title: _t("Worldline Error"),
            line: paymentLine,
        });
    }
}

registry.category("pos_payment_providers").add("worldline_api", PaymentWorldline);
