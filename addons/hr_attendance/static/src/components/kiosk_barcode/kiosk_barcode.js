import { proxy, t, useProps } from "@odoo/owl";
import { BarcodeScanner } from "@barcodes/components/barcode_scanner";
import { scanBarcode } from "@web/core/barcode/barcode_dialog";
import { loadJS } from "@web/core/assets";
import { AttendanceVideoStream } from "@hr_attendance/components/attendance_video_stream/attendance_video_stream";

export class KioskBarcodeScanner extends BarcodeScanner {
    static template = "hr_attendance.KioskBarcodeScanner";
    static components = {
        AttendanceVideoStream,
    };

    kioskProps = useProps({
        barcodeSource: t.string(),
        captureCheckInImage: t.boolean(),
        exposeCameraCapture: t.function(),
        fromTrialMode: t.boolean(),
        kioskMode: t.string(),
        onIdentifyManually: t.function(),
    });

    setup() {
        super.setup();
        this.scanBarcode = () => scanBarcode(this.env, this.facingMode);
        this.state = proxy({
            streamAvailable: null,
        });
        if (
            this.isBarcodeScannerSupported &&
            this.kioskProps.barcodeSource !== "scanner" &&
            !("BarcodeDetector" in window)
        ) {
            // the fallback of the camera scanner, loaded now to scan badges while offline too
            loadJS("/web/static/lib/zxing-library/zxing-library.js").catch(() => {});
        }
    }

    get facingMode() {
        if (this.kioskProps.barcodeSource == "front") {
            return "user";
        }
        return super.facingMode;
    }

    get showVideoStream() {
        return this.kioskProps.captureCheckInImage && this.state.streamAvailable !== false;
    }

    setStreamAvailable(isAvailable) {
        this.state.streamAvailable = isAvailable;
    }
}
