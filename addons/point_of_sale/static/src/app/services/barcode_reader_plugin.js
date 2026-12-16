import { _t } from "@web/core/l10n/translation";
import { Mutex } from "@web/core/utils/concurrency";
import { session } from "@web/session";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { BarcodeParser } from "@barcodes/js/barcode_parser";
import { GS1BarcodeError } from "@barcodes_gs1_nomenclature/js/barcode_parser";
import { logPosMessage } from "../utils/pretty_console_log";
import { onWillStart, Plugin, useListener, usePlugin } from "@odoo/owl";
import { DialogPlugin } from "@html_editor/core/dialog_plugin";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { ORM } from "@web/core/orm_plugin";
import { services } from "@web/core/services";
import { BarcodePlugin } from "@barcodes/barcode_plugin";

export class BarcodeReaderPlugin extends Plugin {
    #orm = usePlugin(ORM);
    #dialog = usePlugin(DialogPlugin);
    #notification = usePlugin(NotificationPlugin);
    #barcode = usePlugin(BarcodePlugin);

    #mutex = new Mutex();
    #cbMaps = new Set();
    // FIXME POSREF: When LoginScreen becomes a normal screen, we can remove this exclusive callback handling.
    #exclusiveCbMap = null;

    parser = null;
    fallbackParser = null;

    setup() {
        onWillStart(() => this.#loadParsers());
        useListener(this.#barcode.bus, "barcode_scanned", (ev) => this.#onBarcodeScanned(ev));
    }

    async #loadParsers() {
        try {
            if (session.nomenclature_id) {
                const nomenclature = await BarcodeParser.fetchNomenclature(
                    this.#orm,
                    session.nomenclature_id
                );
                this.parser = new BarcodeParser({ nomenclature });
            }

            if (session.fallback_nomenclature_id && this.parser) {
                const fallbackNomenclature = await BarcodeParser.fetchNomenclature(
                    this.#orm,
                    session.fallback_nomenclature_id
                );
                this.fallbackParser = new BarcodeParser({
                    nomenclature: fallbackNomenclature,
                });
            }
        } catch (error) {
            logPosMessage(
                "BarcodeReaderPlugin",
                "start",
                "Failed to start barcode reader",
                false,
                [error]
            );
        }
    }

    #onBarcodeScanned(ev) {
        if (this.parser) {
            this.scan(ev.detail.barcode);
        } else {
            this.#dialog.add(AlertDialog, {
                title: _t("Unable to parse barcode"),
                body: _t(
                    "It seems that no barcode format is set in your point of sale. You can add it in the settings of your shop."
                ),
            });
        }
    }

    register(cbMap, exclusive) {
        if (exclusive) {
            this.#exclusiveCbMap = cbMap;
        } else {
            this.#cbMaps.add(cbMap);
        }
        return () => {
            if (exclusive && this.#exclusiveCbMap === cbMap) {
                this.#exclusiveCbMap = null;
            } else if (!exclusive) {
                this.#cbMaps.delete(cbMap);
            }
        };
    }

    scan(code) {
        return this.#mutex.exec(() => this._scan(code));
    }

    async _scan(code) {
        if (!code) {
            return;
        }

        const cbMaps = this.#exclusiveCbMap ? [this.#exclusiveCbMap] : [...this.#cbMaps];

        let parseBarcode;
        try {
            parseBarcode = this.parser.parse_barcode(code);
            if (
                Array.isArray(parseBarcode) &&
                !parseBarcode.some((element) => element.type === "product")
            ) {
                throw new GS1BarcodeError("The GS1 barcode must contain a product.");
            }
        } catch (error) {
            if (error instanceof GS1BarcodeError) {
                if (this.fallbackParser) {
                    parseBarcode = this.fallbackParser.parse_barcode(code);
                } else {
                    this.showGS1IncompatibleBarcodeWarning();
                    return;
                }
            } else {
                throw error;
            }
        }
        if (Array.isArray(parseBarcode)) {
            cbMaps.map((cb) => cb.gs1?.(parseBarcode));
        } else {
            const cbs = cbMaps.map((cbMap) => cbMap[parseBarcode.type]).filter(Boolean);
            if (cbs.length === 0) {
                this.showNotFoundNotification(parseBarcode);
            }
            for (const cb of cbs) {
                await cb(parseBarcode);
            }
        }
    }
    showNotFoundNotification(code) {
        this.#notification.add(
            _t(
                "The Point of Sale could not find any product, customer, employee or action associated with the scanned barcode."
            ),
            {
                type: "warning",
                title: _t(`Unknown Barcode`) + " " + this.codeRepr(code),
            }
        );
    }

    codeRepr(parsedBarcode) {
        if (parsedBarcode.code.length > 32) {
            return parsedBarcode.code.substring(0, 29) + "...";
        } else {
            return parsedBarcode.code;
        }
    }

    showGS1IncompatibleBarcodeWarning() {
        this.#notification.add(
            _t(
                "This barcode is not compatible with the GS1 standard. Consider configuring a fallback barcode parser from the PoS settings."
            ),
            {
                type: "warning",
                title: _t("Unsupported Barcode Format"),
            }
        );
    }
}

services.add(BarcodeReader);
