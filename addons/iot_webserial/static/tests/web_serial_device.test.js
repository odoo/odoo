import { advanceTime, describe, expect, test } from "@odoo/hoot";
import { openWebSerialPort, WebSerialDevice } from "../src/web_serial_device";
import { patchTranslations, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { FakeSerialPort } from "./fake_serial_port";

describe.current.tags("headless");

class FakeDevice extends WebSerialDevice {
    get serialPortOptions() {
        return { baudRate: 9600 };
    }

    supported() {
        return true;
    }
}

test("opens serial port", async () => {
    const port = new FakeSerialPort();
    const device = new FakeDevice(port);

    await device.open();

    expect(port.isOpen).toBe(true);
    expect(port.options.baudRate).toBe(9600);
});

test("writes to serial port", async () => {
    const port = new FakeSerialPort();
    const device = new FakeDevice(port);

    await device.open();
    await device.write("hello");

    await port.expectWrite("hello");
});

test("reads from serial port until a terminator", async () => {
    const port = new FakeSerialPort();
    const device = new FakeDevice(port);
    await device.open();

    let readPending = true;
    const readPromise = device.readUntil("world").then((result) => {
        readPending = false;
        return result;
    });

    expect(readPending).toBe(true);
    await port.simulateResponse("hello");
    expect(readPending).toBe(true);
    await port.simulateResponse(" world");
    expect(readPending).toBe(false);
    await expect(readPromise).resolves.toBe("hello world");
});

test("returns what was read when the read times out", async () => {
    const port = new FakeSerialPort();
    const device = new FakeDevice(port);
    await device.open();

    const readPromise = device.readUntil("world");
    await port.simulateResponse("hello");
    await advanceTime(1000);

    await expect(readPromise).resolves.toBe("hello");
});

test("opens a port with the first supported device class", async () => {
    class UnsupportedDevice extends FakeDevice {
        supported() {
            return false;
        }
    }
    const port = new FakeSerialPort();

    const device = await openWebSerialPort(port, [UnsupportedDevice, FakeDevice]);

    expect(device.constructor).toBe(FakeDevice);
    expect(port.isOpen).toBe(true);
});

test("reopens the port after it was unplugged and plugged back", async () => {
    const port = new FakeSerialPort();
    patchWithCleanup(navigator, { serial: { getPorts: async () => [port] } });
    const device = new FakeDevice(port);
    await device.open();
    port.close();

    await device.write("hello");

    expect(port.isOpen).toBe(true);
    await port.expectWrite("hello");
});

test("throws when writing to an unplugged device", async () => {
    patchTranslations();
    const port = new FakeSerialPort();
    patchWithCleanup(navigator, { serial: { getPorts: async () => [port] } });
    const device = new FakeDevice(port);
    await device.open();
    port.close();
    port.connected = false;

    await expect(device.write("hello")).rejects.toThrow("The device has been disconnected");
});

test("throws when writing to a device that is no longer allowed", async () => {
    patchTranslations();
    const port = new FakeSerialPort();
    patchWithCleanup(navigator, { serial: { getPorts: async () => [] } });
    const device = new FakeDevice(port);
    await device.open();
    port.close();

    await expect(device.write("hello")).rejects.toThrow("The device has been disconnected");
});
