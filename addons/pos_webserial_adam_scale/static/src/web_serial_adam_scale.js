import { WEB_SERIAL_SCALES, WebSerialScale } from "@iot_webserial/web_serial_scale";

const ADAM_WEIGHT_REGEX = /([0-9.]+)kg/;

export class WebSerialAdamScale extends WebSerialScale {
    /** @returns {import("@iot_webserial/web_serial_device").SerialPortOptions} */
    get serialPortOptions() {
        return { baudRate: 4800, dataBits: 8, stopBits: 1, parity: "none" };
    }

    async supported() {
        return true;
    }

    /** @returns {Promise<number | null>} the new weight or null if it didn't change */
    async readWeight() {
        await this.write("P\r\n");
        const weightMatch = (await this.readUntil("\r")).match(ADAM_WEIGHT_REGEX);
        return weightMatch ? parseFloat(weightMatch[1]) : null;
    }
}

WEB_SERIAL_SCALES.push(WebSerialAdamScale);
