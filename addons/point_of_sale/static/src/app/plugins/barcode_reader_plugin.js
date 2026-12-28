import { Plugin, useListener, usePlugin } from "@odoo/owl";
import { BarcodePlugin } from "@barcodes/barcode_plugin";
import { BarcodeParser } from "@barcodes/js/barcode_parser";
import { GS1BarcodeError } from "@barcodes_gs1_nomenclature/js/barcode_parser";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { services } from "@web/core/services";
import { Mutex } from "@web/core/utils/concurrency";

export class BarcodeReaderPlugin extends Plugin {
    #dialog = usePlugin(DialogPlugin);
    #notification = usePlugin(NotificationPlugin);
    #mutex = new Mutex();
    #callbackMaps = new Set();
    #exclusiveCallbackMap = null;
    #fallbackParser = null;

    parser = null;

    setup() {
        useListener(usePlugin(BarcodePlugin).bus, "barcode_scanned", (ev) =>
            this.scan(ev.detail.barcode)
        );
    }

    /**
     * The nomenclatures are loaded with the PoS data: there is no parser until this is called.
     *
     * @param {Object} nomenclature `barcode.nomenclature` record loaded in the PoS
     * @param {Object} [fallbackNomenclature] `barcode.nomenclature` record loaded in the PoS
     */
    setNomenclatures(nomenclature, fallbackNomenclature) {
        this.parser = this.#createParser(nomenclature);
        this.#fallbackParser = fallbackNomenclature
            ? this.#createParser(fallbackNomenclature)
            : null;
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

    #createParser(nomenclature) {
        const rules = nomenclature.rule_ids
            .map((rule) => ({ ...rule.raw }))
            .sort((a, b) => a.sequence - b.sequence || a.id - b.id);
        return new BarcodeParser({ nomenclature: { ...nomenclature.raw, rules } });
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
