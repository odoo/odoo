import { onWillDestroy, usePlugin } from "@odoo/owl";
import { BarcodeReaderPlugin } from "@point_of_sale/app/plugins/barcode_reader_plugin";

export function useBarcodeReader(callbackMap, exclusive = false) {
    const barcodeReader = usePlugin(BarcodeReaderPlugin);
    onWillDestroy(barcodeReader.register(callbackMap, exclusive));
}
