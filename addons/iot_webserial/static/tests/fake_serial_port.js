import { expect, microTick } from "@odoo/hoot";

export class FakeSerialPort {
    constructor() {
        this.connected = true;
        this.isOpen = false;
        this.options = null;
        this.dataPending = Promise.withResolvers();
        this.writeBuffer = "";
    }

    _createReadable() {
        return new ReadableStream({
            pull: async (controller) => {
                // eslint-disable-next-line no-constant-condition
                while (true) {
                    const message = await this.dataPending.promise;
                    controller.enqueue(new TextEncoder().encode(message));
                    this.dataPending = Promise.withResolvers();
                }
            },
        });
    }

    async simulateReadError(name, { fatal }) {
        this.dataPending.reject(new DOMException("", name));
        this.dataPending = Promise.withResolvers();
        this.readable = fatal ? null : this._createReadable();
        await microTick();
    }

    async simulateResponse(response) {
        this.dataPending.resolve(response);
        await microTick();
    }

    async expectWrite(expectedMessage) {
        await microTick();
        expect(this.writeBuffer.startsWith(expectedMessage)).toBe(true);
        this.writeBuffer = this.writeBuffer.slice(expectedMessage.length);
    }

    open(options) {
        this.options = options;
        this.isOpen = true;
        this.readable = this._createReadable();
        this.writable = new WritableStream({
            write: (chunk) => {
                this.writeBuffer += new TextDecoder().decode(chunk);
            },
        });
    }

    close() {
        this.isOpen = false;
        this.readable = null;
        this.writable = null;
    }
}
