import { advanceTime, describe, expect, test, tick } from "@odoo/hoot";
import { FakeSerialPort } from "@iot_webserial/../tests/fake_serial_port";
import { WebSerialAdamScale } from "@pos_webserial_adam_scale/web_serial_adam_scale";

describe.current.tags("headless");

test("Adam scale reads weight with the print command", async () => {
    const port = new FakeSerialPort();
    const scale = new WebSerialAdamScale(port);
    await expect(scale.open()).resolves.toBe(true);
    expect(port.options).toEqual({ baudRate: 4800, dataBits: 8, stopBits: 1, parity: "none" });

    const weightPromise = scale.readWeight();

    await port.expectWrite("P\r\n");
    await port.simulateResponse("     1.234kg\r\n");
    await expect(weightPromise).resolves.toBe(1.234);
});

test("Adam scale returns null when it does not answer", async () => {
    const port = new FakeSerialPort();
    const scale = new WebSerialAdamScale(port);
    await scale.open();

    const weightPromise = scale.readWeight();

    await port.expectWrite("P\r\n");
    await tick();
    await advanceTime(1000);
    await expect(weightPromise).resolves.toBe(null);
});
