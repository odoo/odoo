import { _t } from "@web/core/l10n/translation";

const READ_TIMEOUT_MS = 1000;

/**
 * @typedef {{
 *   connected: boolean;
 *   open(options: SerialPortOptions): Promise<void>;
 *   close(): Promise<void>;
 *   readable: ReadableStream<Uint8Array>;
 *   writable: WritableStream<Uint8Array>;
 * }} SerialPort
 */

/**
 * @typedef {{
 *   baudRate: number;
 *   dataBits?: 7 | 8;
 *   parity?: "none" | "even" | "odd";
 *   stopBits?: 1 | 2;
 * }} SerialPortOptions
 */

export class WebSerialDevice {
    /**
     * @param {SerialPort} serialPort
     */
    constructor(serialPort) {
        this._encoder = new TextEncoder();
        this._decoder = new TextDecoder();
        this._serialPort = serialPort;
    }

    /**
     * @abstract
     * @returns {SerialPortOptions}
     */
    get serialPortOptions() {
        throw Error("Not implemented");
    }

    async open() {
        await this._serialPort.open(this.serialPortOptions);
        if (await this.supported()) {
            return true;
        }
        await this._serialPort.close();
        return false;
    }

    async close() {
        await this._serialPort.close();
    }

    async supported() {
        return false;
    }

    async reopen() {
        const ports = await getConnectedPorts();
        if (!ports.includes(this._serialPort) || !(await this.open())) {
            throw new Error(_t("The device has been disconnected"));
        }
    }

    /** @param {string} message */
    async write(message) {
        if (!this._serialPort.writable) {
            await this.reopen();
        }
        const writer = this._serialPort.writable.getWriter();
        await writer.write(this._encoder.encode(message));
        writer.releaseLock();
    }

    /** @param {string} terminator */
    async readUntil(terminator) {
        if (!this._serialPort.readable) {
            throw new Error(_t("The device has been disconnected"));
        }

        const reader = this._serialPort.readable.getReader();
        let timedOut = false;
        const timeout = setTimeout(() => {
            timedOut = true;
            reader.releaseLock();
        }, READ_TIMEOUT_MS);
        let result = "";
        try {
            while (!result.includes(terminator)) {
                const { value, done } = await reader.read();
                if (done) {
                    break;
                }
                result += this._decoder.decode(value);
            }
        } catch {
            if (!timedOut) {
                throw new Error(_t("The device has been disconnected"));
            }
        } finally {
            clearTimeout(timeout);
            reader.releaseLock();
        }

        return result;
    }
}

/** @returns {Promise<SerialPort[]>} */
export const getConnectedPorts = async () => {
    if (!navigator.serial) {
        return [];
    }
    const allowedPorts = await navigator.serial.getPorts();
    return allowedPorts.filter((port) => port.connected);
};

/**
 * @param {SerialPort} port
 * @param {(typeof WebSerialDevice)[]} deviceClasses
 * @returns {Promise<WebSerialDevice | null>}
 */
export const openWebSerialPort = async (port, deviceClasses) => {
    for (const deviceClass of deviceClasses) {
        const device = new deviceClass(port);
        if (await device.open()) {
            return device;
        }
    }
    return null;
};

/**
 * @param {...typeof WebSerialDevice} deviceClasses
 * @returns {Promise<WebSerialDevice | null>}
 */
export const openWebSerialDevice = async (...deviceClasses) => {
    for (const port of await getConnectedPorts()) {
        const device = await openWebSerialPort(port, deviceClasses);
        if (device) {
            return device;
        }
    }
    return null;
};
