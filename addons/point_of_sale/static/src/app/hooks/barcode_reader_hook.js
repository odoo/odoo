import { onWillDestroy, usePlugin } from "@odoo/owl";
import { BarcodeReaderPlugin } from "../services/barcode_reader_plugin";

export function useBarcodeReader(callbackMap, exclusive = false) {
    const barcodeReader = usePlugin(BarcodeReaderPlugin);
    if (barcodeReader.parser) {
        onWillDestroy(barcodeReader.register(callbackMap, exclusive));
    }
}
