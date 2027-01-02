import { formatDateTime } from "@web/core/l10n/dates";
import { EpsonPrinter } from "../utils/printer/epson_printer";
import { GeneratePrinterData } from "../utils/printer/generate_printer_data";
import { RetryPrintPopup } from "../components/popups/retry_print_popup/retry_print_popup";
import { _t } from "@web/core/l10n/translation";
import { Mutex } from "@web/core/utils/concurrency";
import { renderToElement, renderToString } from "@web/core/utils/render";
import { toCanvas } from "../utils/html-to-image";
import { logPosImage, logPosMessage } from "../utils/pretty_console_log";
import { waitImages } from "@point_of_sale/utils";
import { SelectDefaultPrinterPopup } from "@point_of_sale/app/components/popups/select_default_printer_popup/select_default_printer_popup";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { ZebraPrinter } from "@point_of_sale/app/utils/printer/zebra_printer";
import { useApp, usePlugin, Plugin } from "@odoo/owl";
import { PosDataPlugin } from "../plugins/pos_data_plugin";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { services } from "@web/core/services";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";

const { DateTime } = luxon;

// Added to the printer's own timeout, which is always given the chance to fail first
const PRINT_TIMEOUT_MARGIN = 15000;

export class PosTicketPrinterPlugin extends Plugin {
    // After PosDataPlugin (20)
    static sequence = 30;

    debugMode = usePlugin(DebugModePlugin);
    data = usePlugin(PosDataPlugin);
    notification = usePlugin(NotificationPlugin);
    dialog = usePlugin(DialogPlugin);

    setup() {
        this.app = useApp();
        this.env = null; // needed in createPrinterInstance for iot printers, will be removed after full conversion to owl 3
        this.defaultPrinter = null;
        this.deviceMutexes = new Map();
    }

    init(env) {
        this.env = env; // needed in createPrinterInstance for iot printers, will be removed after full conversion to owl 3

        this.initDefaultPrinter(); // Will be moved in setup after full conversion to owl 3
        this.initPrinters(); // Will be moved in setup after full conversion to owl 3
    }

    get defaultPrinter() {
        return this._defaultPrinter;
    }

    set defaultPrinter(printer) {
        this._defaultPrinter = printer;
        if (printer) {
            localStorage.setItem(this.printerStorageKey, printer.id);
        }
    }

    get printers() {
        return [...this.preparationPrinters, ...this.receiptPrinters];
    }

    get useLna() {
        return this.printers.find((p) => p.use_lna);
    }

    get config() {
        return this.data.models["pos.config"].get(odoo.pos_config_id);
    }

    get session() {
        return this.data.models["pos.session"].get(odoo.pos_session_id);
    }

    get receiptPrinters() {
        return this.config?.receipt_printer_ids || [];
    }

    get preparationPrinters() {
        return this.config?.preparation_printer_ids || [];
    }

    get hasReceiptPrinters() {
        return this.receiptPrinters.length > 0;
    }

    get hasPreparationPrinters() {
        return this.preparationPrinters.length > 0;
    }

    get printerStorageKey() {
        return `pos_default_printer_id_${this.config?.id}_${odoo.info?.db}`;
    }

    getGenerator() {
        return new GeneratePrinterData(...arguments);
    }

    getOrderReceiptData(order, { basic = false, simplified = false } = {}) {
        const generator = this.getGenerator({
            models: this.data.models,
            basicReceipt: basic,
            simplified: simplified,
            order,
        });
        return generator.generateReceiptData();
    }

    printWeb(iframe) {
        // By default ticket scale will be full width, when printing
        // this can be changed from the print dialog
        if (this.debugMode.isActive("assets")) {
            this.generateImage(iframe).then((image) => {
                logPosImage(image);
            });
        }

        iframe.contentWindow.focus();
        this._print(iframe.contentWindow);
        // Keyboard events (barcode scanner) are only listened to on the POS document
        iframe.blur();
    }

    /**
        Proxy method so we can patch it.
     */
    _print(window) {
        window.print();
    }

    showPrinterErrorDialog(message, retryFunction, canRetry = true, fallbackFunction = undefined) {
        return this.dialog.add(RetryPrintPopup, {
            title: message.title,
            message: message.body,
            canRetry: Boolean(canRetry),
            retry: retryFunction,
            download: fallbackFunction,
        });
    }

    async openCashbox() {
        const printer = this.defaultPrinter || (await this.selectPrinter());
        if (!printer?._instance?.openCashbox) {
            return false;
        }

        this._getPrinterDeviceMutex(printer).exec(() =>
            this._runWithTimeout(printer, () => printer._instance.openCashbox())
        );
        return true;
    }

    async print({ printer, iframe, image = null }) {
        try {
            if (!image) {
                await this.setIframeSizeFromPrinter(iframe, printer);
                image = await this.generateImage(iframe);
            }
            // A device prints one job at a time, whatever the flow that sends it
            return await this._getPrinterDeviceMutex(printer).exec(() =>
                this._runWithTimeout(printer, () => printer._instance.print(image))
            );
        } catch {
            return {
                successful: false,
                message: { body: _t("An unexpected error occurred while printing.") },
            };
        }
    }

    // A job that never settles must not block the next jobs of its device
    async _runWithTimeout(printer, job) {
        let timer;
        const timeout = new Promise((resolve) => {
            timer = setTimeout(
                () =>
                    resolve({
                        successful: false,
                        message: {
                            title: _t("Printing failed"),
                            body: _t("The printer did not respond."),
                        },
                    }),
                (printer._instance.timeout || 0) + PRINT_TIMEOUT_MARGIN
            );
        });
        try {
            return await Promise.race([job(), timeout]);
        } finally {
            clearTimeout(timer);
        }
    }

    _getPrinterDeviceKey(printer) {
        return printer._instance?.getDeviceKey?.() ?? `pos.printer_${printer.id}`;
    }

    _getPrinterDeviceMutex(printer) {
        const key = this._getPrinterDeviceKey(printer);
        if (!this.deviceMutexes.has(key)) {
            this.deviceMutexes.set(key, new Mutex());
        }
        return this.deviceMutexes.get(key);
    }

    initDefaultPrinter() {
        const storedPrinterId = Number(localStorage.getItem(this.printerStorageKey));
        if (storedPrinterId) {
            const relPrinter = Array.from(this.printers).find((d) => d.id === storedPrinterId);
            if (relPrinter) {
                this.defaultPrinter = relPrinter;
                return;
            }
        }
    }
    async selectPrinter(force = false) {
        const receiptPrinters = this.receiptPrinters;
        const printer_id = Number(localStorage.getItem(this.printerStorageKey));
        const isValidPrinter = receiptPrinters.some((printer) => printer.id === printer_id);
        if (!receiptPrinters.length) {
            return;
        }
        if (!force && isValidPrinter) {
            this.defaultPrinter = receiptPrinters.find((printer) => printer.id === printer_id);
        } else if (receiptPrinters.length == 1) {
            this.defaultPrinter = receiptPrinters[0];
        } else {
            const setDefaultPrinter = await makeAwaitable(this.dialog, SelectDefaultPrinterPopup, {
                receipt_printers: receiptPrinters,
                selectedId: printer_id,
            });
            if (setDefaultPrinter) {
                const printer = receiptPrinters.find(
                    (printer) => printer.id === parseInt(setDefaultPrinter)
                );
                this.defaultPrinter = printer;
            }
        }
        return this.defaultPrinter;
    }

    async printWithFallback({
        iframe,
        image = null,
        webFallback = true,
        download = false,
        printer = this.defaultPrinter,
        fallbacks = this.config.receipt_printer_ids,
    } = {}) {
        if (this.hasReceiptPrinters && !printer) {
            printer = await this.selectPrinter();
        }

        const printersToTry = [];
        if (printer) {
            printersToTry.push(printer);
        }
        for (const fallbackPrinter of fallbacks) {
            if (!printer || fallbackPrinter.id !== printer.id) {
                printersToTry.push(fallbackPrinter);
            }
        }

        if (!printersToTry.length && !download) {
            webFallback && this.printWeb(iframe);
            return;
        }

        let status = { successful: false };

        for (const printer of printersToTry.filter(Boolean)) {
            try {
                status = await this.print({ printer, iframe, image });
                if (status.successful) {
                    break;
                }
            } catch (error) {
                console.error(`Printing failed on printer ${printer.name}:`, error);
            }
        }

        if (download && !status.successful) {
            const image = await this.generateImage(iframe);
            const link = document.createElement("a");
            const currentDate = formatDateTime(DateTime.now(), {
                format: "MM_dd_yyyy-HH_mm_ss",
            });
            const configName = this.config.name.replaceAll(" ", "_");
            link.download = `${configName}-${this.session.id}-${currentDate}.png`;
            link.href = image.toDataURL("image/png");
            link.click();
            status = { successful: true };
        } else if (!status.successful) {
            this.showPrinterErrorDialog(
                status.message,
                () => this.printWithFallback(...arguments),
                () => this.printWeb(iframe)
            );
        }

        return status;
    }

    /**
     * All bellow method are using the default receipt printer but can
     * fallback to another printer if needed.
     * - this.config.receipt_printer_ids
     */
    async printSaleDetailsReceipt({ webFallback = true, download = false } = {}) {
        const generator = this.getGenerator({ models: this.data.models });
        const saleDetails = await this.data.call(
            "report.point_of_sale.report_saledetails",
            "get_sale_details",
            [false, false, false, [this.session.id]]
        );
        const data = generator.generateSaleDetailsData(saleDetails);
        const iframe = await this.generateIframe("point_of_sale.pos_sale_details_receipt", data);
        return await this.printWithFallback({ iframe, webFallback, download });
    }

    async printTipReceipt({ order, name, webFallback = true }) {
        const generator = this.getGenerator({ models: this.data.models, order });
        const data = generator.generateTipData(name);
        const iframe = await this.generateIframe("point_of_sale.pos_tip_receipt", data);
        return await this.printWithFallback({ iframe, webFallback });
    }

    async printCashMoveReceipt({
        reason,
        translatedType,
        order,
        formattedAmount,
        webFallback = true,
        extraData = {},
    }) {
        const generator = this.getGenerator({ models: this.data.models, order });
        const data = generator.generateCashMoveData({ reason, translatedType, formattedAmount });
        data.extra_data = { ...data.extra_data, ...extraData };
        const iframe = await this.generateIframe("point_of_sale.pos_cash_move_receipt", data);
        return await this.printWithFallback({ iframe, webFallback });
    }

    async printOrderReceipt({
        order,
        basic = false,
        printBillActionTriggered = false,
        webFallback = true,
        simplified = false,
    } = {}) {
        const data = this.getOrderReceiptData(order, { basic, simplified });
        const iframe = await this.generateIframe("point_of_sale.pos_order_receipt", data);
        const result = await this.printWithFallback({ iframe, webFallback });

        if (!printBillActionTriggered && result) {
            await this.markReceiptAsPrinted(order);
        } else if (!order.nb_print) {
            order.nb_print = 0;
        }

        if (result?.warningCode) {
            this.displayPrinterWarning(result, _t("Receipt Printer"));
        }

        return result;
    }

    /**
     * Changes use preparation printers via this.config.preparation_printer_ids
     */
    async printOrderChanges({
        order,
        opts = {},
        printers = this.config.preparation_printer_ids,
        retryChanges = new Map(),
    }) {
        const template = opts.template || "point_of_sale.pos_order_change_receipt";
        const generator = this.getGenerator({ models: this.data.models, order });
        let isPrinted = false;
        const unsuccessfulPrints = [];
        // Each printer has its own change (filtered on its categories) to print again on retry
        const failedChanges = new Map();
        // Devices print in parallel; a device prints its tickets in order, printer after printer
        const jobsByDevice = new Map();
        // Identical tickets (same paper size) are rendered once, and freed after their last print
        const renderedTickets = new Map();

        for (const printer of printers) {
            const categoryIds = new Set(printer.product_categories_ids.map((c) => c.id));
            const printerOpts = retryChanges.has(printer)
                ? { ...opts, orderChange: retryChanges.get(printer) }
                : opts;
            const changes = generator.generatePreparationData(categoryIds, printerOpts);
            const tickets = (
                printer.is_split_per_product
                    ? this._splitTicketsPerProduct(changes, generator)
                    : changes
            ).filter((ticket) => opts.explicitReprint || !ticket.extra_data.reprint);
            if (!tickets.length) {
                continue;
            }
            if (!printer._instance) {
                unsuccessfulPrints.push(printer.name + " is not connected");
                continue;
            }
            const deviceKey = this._getPrinterDeviceKey(printer);
            const deviceJobs = jobsByDevice.get(deviceKey) || [];
            for (const ticket of tickets) {
                // Same image only if rendered with the same ticket data & style
                const key = JSON.stringify([
                    printer.paper_size,
                    printer._instance.getStyle?.(),
                    ticket.changes,
                    ticket.extra_data,
                ]);
                const entry = renderedTickets.get(key) || { users: 0, image: null };
                entry.users++;
                renderedTickets.set(key, entry);
                deviceJobs.push({ printer, ticket, key });
            }
            jobsByDevice.set(deviceKey, deviceJobs);
        }

        // Tickets are rendered one at a time, each device rendering at most one ticket ahead
        const renderMutex = new Mutex();
        // Above this limit, an image kept for a slower device is dropped and rendered again later
        const maxCachedImages = 2 * jobsByDevice.size;
        const getImage = ({ printer, ticket, key }) => {
            const entry = renderedTickets.get(key);
            // A failed render gives no image: its tickets fail, the other tickets still print
            entry.image ??= renderMutex.exec(() =>
                this._renderPreparationTicket(printer, template, ticket).catch((error) => {
                    console.error(`Rendering failed for printer ${printer.name}:`, error);
                    return null;
                })
            );
            return entry.image;
        };
        const releaseImage = ({ key }) => {
            const entry = renderedTickets.get(key);
            entry.users--;
            const cachedImages = [...renderedTickets.values()].filter((e) => e.image).length;
            if (!entry.users) {
                renderedTickets.delete(key);
            } else if (cachedImages > maxCachedImages) {
                entry.image = null;
            }
        };

        const printDeviceJobs = async (jobs) => {
            let nextImage = getImage(jobs[0]);
            for (let i = 0; i < jobs.length; i++) {
                const { printer, ticket } = jobs[i];
                const image = await nextImage;
                nextImage = jobs[i + 1] && getImage(jobs[i + 1]);
                const result = image
                    ? await this.print({ printer, image })
                    : {
                          successful: false,
                          message: { body: _t("An unexpected error occurred while printing.") },
                      };
                releaseImage(jobs[i]);
                if (result.successful) {
                    isPrinted = true;
                }

                if (!result.successful) {
                    failedChanges.set(printer, ticket._rawChange);
                    unsuccessfulPrints.push(printer.name + ": " + result.message.body);
                } else if (result.warningCode) {
                    this.displayPrinterWarning(result, printer.name);
                }
            }
        };
        await Promise.all([...jobsByDevice.values()].map(printDeviceJobs));

        if (unsuccessfulPrints.length) {
            const message = {
                title: _t("Printing failed"),
                body: unsuccessfulPrints.join("\n"),
            };
            this.showPrinterErrorDialog(
                message,
                this.printOrderChanges.bind(this, {
                    order,
                    opts,
                    printers: [...failedChanges.keys()],
                    retryChanges: !opts.orderChange ? failedChanges : undefined,
                }),
                !opts.skipRetry
            );
        }

        return isPrinted;
    }

    // Renders a ticket as ZPL (label printer) or an image (other printers)
    async _renderPreparationTicket(printer, template, ticket) {
        if (printer.paper_size === "label") {
            return renderToString("point_of_sale.pos_order_change_receipt_zpl", ticket);
        }
        // Dedicated container: the shared one can be emptied by a concurrent generateIframe
        const container = document.createElement("div");
        container.style.cssText = "position: absolute; left: -9999px; top: 0; height: 100%;";
        document.body.appendChild(container);
        try {
            const iframe = await this.generateIframe(template, ticket, container);
            await this.setIframeSizeFromPrinter(iframe, printer);
            return await this.generateImage(iframe);
        } finally {
            container.remove();
        }
    }

    /**
     * Split tickets so each product gets its own ticket.
     * Combo parent + its combo choices count as one item.
     */
    _splitTicketsPerProduct(tickets, generator) {
        const result = [];
        for (const ticket of tickets) {
            const data = ticket.changes?.data || [];
            if (!data.length) {
                result.push(ticket);
                continue;
            }
            // Group combo children with their parent
            const childrenByParentUuid = new Map();
            for (const line of data) {
                if (!line.combo_parent_uuid) {
                    continue;
                }
                const children = childrenByParentUuid.get(line.combo_parent_uuid) || [];
                children.push(line);
                childrenByParentUuid.set(line.combo_parent_uuid, children);
            }
            const items = [];
            for (const line of data) {
                if (line.combo_parent_uuid) {
                    continue;
                }
                const children = line.uuid ? childrenByParentUuid.get(line.uuid) || [] : [];
                if (children.length) {
                    items.push([line, ...children]);
                } else {
                    items.push([line]);
                }
            }
            // Split each item group by quantity: one ticket per unit
            for (const itemLines of items) {
                const parentLine = itemLines[0];
                const isCombo = itemLines.length > 1;
                if (!Number.isInteger(parentLine.quantity) || !parentLine.uom_is_base_unit) {
                    const splitChanges = {
                        ...ticket.changes,
                        data: itemLines.map((line) => ({
                            ...line,
                            quantity: line.quantity,
                        })),
                    };
                    generator.preparePreparationGroupedData(splitChanges);
                    result.push({ ...ticket, changes: splitChanges });
                    continue;
                }
                for (let i = 0; i < Math.abs(parentLine.quantity); i++) {
                    const ticketLines = itemLines.map((line) => {
                        const lineQty = Math.abs(line.quantity);
                        // For combo children, divide their qty by parent qty
                        // to get per-combo-unit quantity
                        const perUnitQty =
                            isCombo && line.combo_parent_uuid
                                ? lineQty / Math.abs(parentLine.quantity)
                                : 1;
                        return {
                            ...line,
                            quantity: line.quantity > 0 ? perUnitQty : -perUnitQty,
                        };
                    });
                    const splitChanges = {
                        ...ticket.changes,
                        data: ticketLines,
                    };
                    generator.preparePreparationGroupedData(splitChanges);
                    result.push({ ...ticket, changes: splitChanges });
                }
            }
        }
        return result;
    }

    /**
     * Helpers for printer initialization, warnings messages and
     * data generation.
     */
    displayPrinterWarning(printResult, printerName) {
        let notification;
        if (printResult.warningCode === "ROLL_PAPER_HAS_ALMOST_RUN_OUT") {
            notification = _t("%s almost runs out of paper.", printerName);
        }
        if (notification) {
            this.notification.add(notification, {
                type: "warning",
            });
        }
    }

    async initPrinters() {
        const printers = [...this.preparationPrinters, ...this.receiptPrinters];
        for (const printer of printers) {
            const instance = await this.createPrinterInstance(printer);
            printer._instance = instance;
        }
    }

    async createPrinterInstance(printer) {
        if (printer.printer_type === "epson_epos") {
            if (printer.paper_size === "label") {
                return new ZebraPrinter({ printer });
            }
            return new EpsonPrinter({ printer });
        }

        return false;
    }

    async getHtmlFromComponent(ComponentClass, data) {
        const container = document.getElementById("receipt-iframe-container");
        container.innerHTML = "";
        const root = this.app.createRoot(ComponentClass, { props: data });
        await root.mount(container);
        const result = container.innerHTML;
        root.destroy();
        return result;
    }

    async generateIframe(
        template,
        data,
        container = document.getElementById("receipt-iframe-container")
    ) {
        const iframe = document.createElement("iframe");
        const el = renderToElement(template, data);
        iframe.style.width = "100%";
        iframe.style.height = "100%";
        iframe.style.border = "none";
        iframe.srcdoc = el.outerHTML;
        container.innerHTML = "";
        container.appendChild(iframe);
        await new Promise((resolve) => (iframe.onload = resolve));
        if ((await waitImages(iframe.contentDocument.body)).timedOut) {
            logPosMessage(
                "WARNING",
                "generateIframe",
                "Timeout while waiting for images to load in the receipt."
            );
        }
        for (const img of iframe.contentDocument.images) {
            img.decoding = "sync";
        }
        return iframe;
    }

    async setIframeSizeFromPrinter(iframe, printer) {
        const doc = iframe.contentDocument || iframe.contentWindow.document;
        const iframeEl = doc.getElementById("pos-receipt");
        const iframeHead = iframeEl.querySelector("head");
        const { maxWidth, fontSize } = printer._instance.getStyle();

        const style = document.createElement("style");
        style.id = "printer-receipt-style";

        const LINE_HEIGHT_RATIO = 1.4;

        const getFontRules = (multiplier) => {
            const size = fontSize * multiplier;
            const height = size * LINE_HEIGHT_RATIO;
            return `
                font-size: ${size}px !important;
                line-height: ${height}px !important;
            `;
        };

        const cssRules = `
            #pos-receipt { width: ${maxWidth}px !important; font-size: ${fontSize}px !important; }
            /** Text classes **/
            #pos-receipt .text-small { ${getFontRules(0.8)} }
            #pos-receipt .text-normal { ${getFontRules(1.0)} }
            #pos-receipt .text-large { ${getFontRules(1.4)} }
            #pos-receipt .text-huge { ${getFontRules(2.0)} }
            #pos-receipt .text-insane { ${getFontRules(2.3)} }
        `;

        style.textContent = cssRules;
        iframeHead.appendChild(style);
    }

    async generateImage(iframe) {
        const doc = iframe.contentDocument || iframe.contentWindow.document;
        const iframeEl = doc.getElementById("pos-receipt");
        const sizes = iframeEl.getBoundingClientRect();
        const image = await toCanvas(iframeEl, {
            backgroundColor: "#ffffff",
            height: Math.ceil(sizes.height),
            width: Math.ceil(sizes.width),
            pixelRatio: 1,
            inlineStyles: false,
        });

        logPosImage(image);
        return image;
    }

    async reprintOrderChanges({ order, opts = {} }) {
        return this.printOrderChanges({
            order,
            opts: {
                ...opts,
                explicitReprint: true,
                orderChange: {
                    quantity: 0,
                    categoryCount: {},
                    addedQuantity: order.lines.map((l) => order.dataMaker(l, l.qty).data),
                    removedQuantity: [],
                    noteUpdate: [],
                    internal_note: order.internal_note,
                    general_customer_note: order.general_customer_note,
                },
            },
        });
    }
    async markReceiptAsPrinted(order) {
        const count = order.nb_print ? order.nb_print + 1 : 1;
        if (order.isSynced) {
            const wasDirty = order.isDirty();
            await this.data.write("pos.order", [order.id], { nb_print: count });
            if (!wasDirty) {
                order._dirty = false;
            }
        } else {
            order.nb_print = count;
        }
    }
}

services.add(PosTicketPrinterPlugin);
