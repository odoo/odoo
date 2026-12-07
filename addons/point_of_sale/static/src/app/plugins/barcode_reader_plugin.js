import { onWillStart, Plugin, useListener, usePlugin } from "@odoo/owl";
import { BarcodePlugin } from "@barcodes/barcode_plugin";
import { BarcodeParser } from "@barcodes/js/barcode_parser";
import { GS1BarcodeError } from "@barcodes_gs1_nomenclature/js/barcode_parser";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { ORM } from "@web/core/orm_plugin";
import { services } from "@web/core/services";
import { Mutex } from "@web/core/utils/concurrency";
import { session } from "@web/session";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";

export class BarcodeReaderPlugin extends Plugin {
    #dialog = usePlugin(DialogPlugin);
    #notification = usePlugin(NotificationPlugin);
    #orm = usePlugin(ORM);
    #mutex = new Mutex();
    #callbackMaps = new Set();
    #exclusiveCallbackMap = null;
    #fallbackParser = null;

    parser = null;

    setup() {
        onWillStart(async () => {
            const [parser, fallbackParser] = await Promise.all(
                [session.nomenclature_id, session.fallback_nomenclature_id].map((id) =>
                    this.#fetchParser(id)
                )
            );
            this.parser = parser;
            this.#fallbackParser = parser && fallbackParser;
        });
        useListener(usePlugin(BarcodePlugin).bus, "barcode_scanned", (ev) =>
            this.scan(ev.detail.barcode)
        );
    }

    register(callbackMap, exclusive) {
        if (!exclusive) {
            this.#callbackMaps.add(callbackMap);
            return () => this.#callbackMaps.delete(callbackMap);
        }
        this.#exclusiveCallbackMap = callbackMap;
        return () => {
            if (this.#exclusiveCallbackMap === callbackMap) {
                this.#exclusiveCallbackMap = null;
            }
        };
    }

    scan(code) {
        if (!code) {
            return;
        }
        if (!this.parser) {
            this.#dialog.add(AlertDialog, {
                title: _t("Unable to parse barcode"),
                body: _t(
                    "It seems that no barcode format is set in your point of sale. You can add it in the settings of your shop."
                ),
            });
            return;
        }
        return this.#mutex.exec(() => this.#dispatch(this.#parse(code)));
    }

    showNotFoundNotification(parsedBarcode) {
        const { code } = parsedBarcode;
        const shortCode = code.length > 32 ? code.slice(0, 29) + "..." : code;
        this.#notification.add(
            _t(
                "The Point of Sale could not find any product, customer, employee or action associated with the scanned barcode."
            ),
            {
                type: "warning",
                title: `${_t("Unknown Barcode")} ${shortCode}`,
            }
        );
    }

    async #fetchParser(nomenclatureId) {
        if (!nomenclatureId) {
            return null;
        }
        try {
            const nomenclature = await BarcodeParser.fetchNomenclature(this.#orm, nomenclatureId);
            return new BarcodeParser({ nomenclature });
        } catch (error) {
            logPosMessage(
                "BarcodeReaderPlugin",
                "fetchParser",
                "Failed to load nomenclature",
                false,
                [error]
            );
            return null;
        }
    }

    #parse(code) {
        try {
            const parsed = this.parser.parse_barcode(code);
            if (!Array.isArray(parsed) || parsed.some((element) => element.type === "product")) {
                return parsed;
            }
        } catch (error) {
            if (!(error instanceof GS1BarcodeError)) {
                throw error;
            }
        }
        if (this.#fallbackParser) {
            return this.#fallbackParser.parse_barcode(code);
        }
        this.#notification.add(
            _t(
                "This barcode is not compatible with the GS1 standard. Consider configuring a fallback barcode parser from the PoS settings."
            ),
            { type: "warning", title: _t("Unsupported Barcode Format") }
        );
        return null;
    }

    async #dispatch(parsed) {
        if (!parsed) {
            return;
        }
        const callbackMaps = this.#exclusiveCallbackMap
            ? [this.#exclusiveCallbackMap]
            : [...this.#callbackMaps];
        if (Array.isArray(parsed)) {
            for (const callbackMap of callbackMaps) {
                callbackMap.gs1?.(parsed);
            }
            return;
        }
        const callbacks = callbackMaps.map((map) => map[parsed.type]).filter(Boolean);
        if (!callbacks.length) {
            this.showNotFoundNotification(parsed);
        }
        for (const callback of callbacks) {
            await callback(parsed);
        }
    }
}

services.add(BarcodeReaderPlugin);
