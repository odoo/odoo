import { patch } from "@web/core/utils/patch";
import { renderToElement } from "@web/core/utils/render";
import { PosTicketPrinterPlugin } from "@point_of_sale/app/plugins/pos_ticket_printer_plugin";
import { waitImages } from "@point_of_sale/utils";

patch(PosTicketPrinterPlugin.prototype, {
    async printOrderReceipt({
        order,
        basic = false,
        printBillActionTriggered = false,
        webFallback = true,
        simplified = false,
    } = {}) {
        const isOffline = this.data.network.offline;

        if (
            !printBillActionTriggered &&
            !isOffline &&
            order?.isPrintEcpayInvoice &&
            !order.ecpay_error
        ) {
            await this.env.services.pos._getUniformInvoiceData(order, { throw: true });
        }
        const printEcpay =
            !printBillActionTriggered &&
            !isOffline &&
            order?.isPrintEcpayInvoice &&
            !order.ecpay_error;
        // Without any printer, printWithFallback prints with the browser, which only shows
        // one print preview: print all receipts in one document, each on its own page
        if (printEcpay && webFallback && !this.hasReceiptPrinters && !this.defaultPrinter) {
            const data = this.getOrderReceiptData(order, { basic, simplified });
            const iframe = await this.generateIframe("point_of_sale.pos_order_receipt", data);
            const body = iframe.contentDocument.body;
            for (const template of [
                "l10n_tw_edi_ecpay_pos.ecpay_certificate_receipt",
                "l10n_tw_edi_ecpay_pos.ecpay_transaction_receipt",
            ]) {
                const receipt = renderToElement(template, data);
                const pageBreak = document.createElement("div");
                pageBreak.style.pageBreakAfter = "always";
                // Same <head> as the POS receipt
                receipt.querySelector("head").remove();
                body.append(pageBreak, ...receipt.children);
            }
            await waitImages(body);
            this.printWeb(iframe);
            return;
        }
        const result = await super.printOrderReceipt(...arguments);
        if (printEcpay) {
            const data = this.getOrderReceiptData(order, { basic, simplified });
            const ecpayCertificateReceiptIframe = await this.generateIframe(
                "l10n_tw_edi_ecpay_pos.ecpay_certificate_receipt",
                data
            );
            await this.printWithFallback({ iframe: ecpayCertificateReceiptIframe, webFallback });
            const ecpayTransactionReceiptIframe = await this.generateIframe(
                "l10n_tw_edi_ecpay_pos.ecpay_transaction_receipt",
                data
            );
            await this.printWithFallback({ iframe: ecpayTransactionReceiptIframe, webFallback });
        }
        return result;
    },
});
