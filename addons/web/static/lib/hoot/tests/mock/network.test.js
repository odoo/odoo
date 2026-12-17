/** @odoo-module */

import {
    describe,
    expect,
    microTick,
    mockFetch,
    mockWebSocket,
    mockWorker,
    test,
    tick,
} from "@odoo/hoot";
import { parseUrl } from "../local_helpers";

describe(parseUrl(import.meta.url), () => {
    /** @type {BroadcastChannel} */
    let broadcastChannel;
    let objectURL;

    test("setup network values", async () => {
        expect(document.cookie).toBe("");

        document.cookie = "cids=4";
        document.title = "kek";

        expect(document.cookie).toBe("cids=4");
        expect(document.title).toBe("kek");
    });

    test("values are reset between test", async () => {
        expect(document.cookie).toBe("");
        expect(document.title).toBe("");
    });

    test("fetch with internal URLs works without mocking fetch", async () => {
        const blob = new Blob([JSON.stringify({ name: "coucou" })], {
            type: "application/json",
        });
        const blobUrl = URL.createObjectURL(blob);
        const blobResponse = await fetch(blobUrl).then((res) => res.json());
        const dataResponse = await fetch("data:text/html,<body></body>").then((res) => res.text());

        expect(blobResponse).toEqual({ name: "coucou" });
        expect(dataResponse).toBe("<body></body>");

        await expect(fetch("http://some.url")).rejects.toThrow(/fetch is not mocked/);
    });

    test("fetch with internal URLs should return default value", async () => {
        mockFetch(expect.step);

        const external = await fetch("http://some.url").then((res) => res.text());
        const internal = await fetch("/odoo").then((res) => res.text());
        const data = await fetch("data:text/html,<body></body>").then((res) => res.text());

        expect(external).toBe("null");
        expect(internal).toBe("null");
        expect(data).toBe("<body></body>");

        expect.verifySteps(["http://some.url", "/odoo", "data:text/html,<body></body>"]);
    });

    test("fetch JSON with blob URLs", async () => {
        mockFetch(expect.step);

        const blob = new Blob([JSON.stringify({ name: "coucou" })], {
            type: "application/json",
        });
        const blobUrl = URL.createObjectURL(blob);
        const response = await fetch(blobUrl);
        const json = await response.json();

        expect(json).toEqual({ name: "coucou" });

        expect.verifySteps([blobUrl]);
    });

    test("fetch with mocked blob URLs", async () => {
        mockFetch((input) => {
            expect.step(input);
            return "Some other content";
        });

        const blob = new Blob([JSON.stringify({ name: "coucou" })], {
            type: "application/json",
        });
        const blobUrl = URL.createObjectURL(blob);
        const response = await fetch(blobUrl);

        expect(response.headers).toEqual(new Headers([["Content-Type", "text/plain"]]));

        const text = await response.text();

        expect(text).toBe("Some other content");

        expect.verifySteps([blobUrl]);
    });

    // ! WARNING: the following 2 tests need to be run sequentially to work, as they
    // ! attempt to test the in-between-tests object URLs cleanup.
    test("object URLs are revoked between tests: setup", async () => {
        objectURL = URL.createObjectURL(new Blob(["coucou"]));

        expect(await fetch(objectURL).then((res) => res.text())).toBe("coucou");
    });
    test("object URLs are revoked between tests: check", async () => {
        expect(objectURL).toMatch(/^blob:/);

        await expect(fetch(objectURL)).rejects.toThrow();
    });

    test("broadcast channels only reach other channels of the same name", async () => {
        const sender = new BroadcastChannel("hoot");
        const receiver = new BroadcastChannel("hoot");
        const other = new BroadcastChannel("other");
        const message = { value: 1 };
        sender.onmessage = () => expect.step("sender");
        receiver.onmessage = (ev) => {
            expect.step(`receiver:${ev.data.value}`);
            expect(ev.data).not.toBe(message);
        };
        other.onmessage = () => expect.step("other");

        expect(sender.name).toBe("hoot");

        sender.postMessage(message);

        // Messages are delivered asynchronously, in a later task
        expect.verifySteps([]);

        await microTick();

        expect.verifySteps([]);

        await tick();

        expect.verifySteps(["receiver:1"]);

        receiver.close();
        sender.postMessage(message);
        await tick();

        expect.verifySteps([]);

        sender.close();

        expect(() => sender.postMessage(message)).toThrow(DOMException);
        expect(() => new BroadcastChannel()).toThrow(TypeError);
    });

    test("mocked messages are delivered in posting order", async () => {
        const first = new BroadcastChannel("hoot");
        const second = new BroadcastChannel("hoot");
        const { port1, port2 } = new MessageChannel();
        first.onmessage = (ev) => expect.step(`first:${ev.data}`);
        second.onmessage = (ev) => {
            expect.step(`second:${ev.data}`);
            if (ev.data === "a") {
                second.postMessage("d");
            }
        };
        port2.onmessage = (ev) => expect.step(`port:${ev.data}`);

        first.postMessage("a");
        port1.postMessage("b");
        second.postMessage("c");
        await tick();

        // Messages posted while delivering are delivered in a later task
        expect.verifySteps(["second:a", "port:b", "first:c"]);

        await tick();

        expect.verifySteps(["first:d"]);
    });

    test("message ports send copies of their messages", async () => {
        const { port1, port2 } = new MessageChannel();
        const message = { value: 1 };
        port2.onmessage = (ev) => {
            expect.step(`message:${ev.data.value}`);
            expect(ev.data).not.toBe(message);
        };

        port1.postMessage(message);
        message.value = 2;

        expect.verifySteps([]);

        await microTick();

        expect.verifySteps([]);

        await tick();

        expect.verifySteps(["message:1"]);
        expect(() => port1.postMessage(() => {})).toThrow(/could not be cloned/);
    });

    test("message ports queue messages until started", async () => {
        const { port1, port2 } = new MessageChannel();
        port2.addEventListener("message", (ev) => expect.step(ev.data));

        port1.postMessage("a");
        await tick();

        expect.verifySteps([]);

        port1.postMessage("b");
        port2.start();
        port1.postMessage("c");
        await tick();

        expect.verifySteps(["a", "b", "c"]);

        port2.close();
        port1.postMessage("d");
        await tick();

        expect.verifySteps([]);
    });

    test("message ports deliver messages posted before their sibling is closed", async () => {
        const { port1, port2 } = new MessageChannel();
        port1.onmessage = (ev) => expect.step(`port1:${ev.data}`);
        port2.addEventListener("message", (ev) => expect.step(`port2:${ev.data}`));

        port1.postMessage("a");
        port2.postMessage("b");
        port1.postMessage("c");
        port1.close();
        port1.postMessage("d");
        port2.postMessage("e");
        await tick();

        expect.verifySteps([]);

        port2.start();
        await tick();

        expect.verifySteps(["port2:a", "port2:c"]);
    });

    test("message ports do not receive messages once closed", async () => {
        const { port1, port2 } = new MessageChannel();
        port2.onmessage = (ev) => {
            expect.step(ev.data);
            port2.close();
        };

        port1.postMessage("a");
        port1.postMessage("b");
        await tick();

        expect.verifySteps(["a"]);
    });

    test("message ports transfer ports", async () => {
        const channel = new MessageChannel();
        const { port1, port2 } = new MessageChannel();
        port2.onmessage = (ev) => {
            expect.step(ev.data);
            expect(ev.ports).toEqual([channel.port1]);
        };

        port1.postMessage("transfer", [channel.port1]);
        await tick();

        expect.verifySteps(["transfer"]);
    });

    test("terminated workers drop their pending messages", async () => {
        /** @type {MessagePort} */
        let workerPort;
        mockWorker((worker) => {
            workerPort = worker._messageChannel.port2;
            workerPort.addEventListener("message", (ev) => expect.step(`worker:${ev.data}`));
        });

        const worker = new Worker("/worker.js");
        worker.onmessage = (ev) => expect.step(`page:${ev.data}`);
        worker.postMessage("a");
        workerPort.postMessage("b");
        await tick();

        expect.verifySteps(["worker:a", "page:b"]);

        worker.postMessage("c");
        workerPort.postMessage("d");
        worker.terminate();
        await tick();

        expect.verifySteps([]);
    });

    test("websockets close after their last messages", async () => {
        /** @type {WebSocket} */
        let serverWs;
        mockWebSocket((ws) => {
            serverWs = ws;
            ws.addEventListener("message", (ev) => expect.step(`server:${ev.data}`));
            ws.addEventListener("close", () => expect.step("server:close"));
        });

        const clientWs = new WebSocket("ws://127.0.0.1/hoot");
        clientWs.onmessage = (ev) => expect.step(`client:${ev.data}`);
        clientWs.onclose = () => expect.step("client:close");
        await tick();

        serverWs.send("a");
        serverWs.send("b");
        serverWs.close();

        expect.verifySteps([]);

        await tick();

        expect.verifySteps(["client:a", "client:b", "client:close", "server:close"]);

        const otherWs = new WebSocket("ws://127.0.0.1/hoot");
        await tick();
        otherWs.send("c");
        otherWs.close();

        expect.verifySteps([]);

        await tick();

        expect.verifySteps(["server:c", "server:close"]);
    });

    // ! WARNING: the following 2 tests need to be run sequentially to work, as they
    // ! attempt to test the in-between-tests broadcast channels cleanup.
    test("broadcast channels are closed between tests: setup", async () => {
        broadcastChannel = new BroadcastChannel("hoot");

        expect(broadcastChannel.name).toBe("hoot");
    });
    test("broadcast channels are closed between tests: check", async () => {
        broadcastChannel.onmessage = () => expect.step("message");
        new BroadcastChannel("hoot").postMessage("test");
        await tick();

        expect.verifySteps([]);
        expect(() => broadcastChannel.postMessage("test")).toThrow(DOMException);
    });

    test("mock response with nested blobs", async () => {
        mockFetch(
            () =>
                new Blob(["some blob", new Blob([" with nested content"], { type: "text/plain" })])
        );

        const response = await fetch("/nestedBlob");
        const blob = await response.blob();
        const result = await blob.text();

        expect(result).toBe("some blob with nested content");
    });

    test("mock responses: array buffer", async () => {
        mockFetch(() => "some text");

        const response = await fetch("/arrayBuffer");
        const result = await response.arrayBuffer();

        expect(result).toBeInstanceOf(ArrayBuffer);
        expect(new TextDecoder("utf-8").decode(result)).toBe("some text");
    });

    test("mock responses: blob", async () => {
        mockFetch(() => "blob content");

        const response = await fetch("/blob");
        const result = await response.blob();

        expect(result).toBeInstanceOf(Blob);
        expect(result.size).toBe(12);

        const buffer = await result.arrayBuffer();
        expect(new TextDecoder("utf-8").decode(buffer)).toBe("blob content");
    });

    test("mock responses: bytes", async () => {
        mockFetch(() => "some text");

        const response = await fetch("/bytes");
        const result = await response.bytes();

        expect(result).toBeInstanceOf(Uint8Array);
        expect(new TextDecoder("utf-8").decode(result)).toBe("some text");
    });

    test("mock responses: formData", async () => {
        mockFetch(() => {
            const data = new FormData();
            data.append("name", "Frodo");
            return data;
        });

        const response = await fetch("/formData");
        const result = await response.formData();

        expect(result).toBeInstanceOf(FormData);
        expect(result.get("name")).toBe("Frodo");
    });

    test("mock responses: invalid formData", async () => {
        mockFetch(() => "some text");

        const response = await fetch("/formData");

        await expect(response.formData()).rejects.toThrow(TypeError);
    });

    test("mock responses: json", async () => {
        mockFetch(() => ({ json: "content" }));

        const response = await fetch("/json");
        const result = await response.json();

        expect(result).toEqual({ json: "content" });
    });

    test("mock responses: text", async () => {
        mockFetch(() => "some text");

        const response = await fetch("/text");
        const result = await response.text();

        expect(result).toBe("some text");
    });

    test("mock responses: stream", async () => {
        const encoder = new TextEncoder();
        mockFetch(
            () =>
                new Response(
                    new ReadableStream({
                        start(controller) {
                            controller.enqueue(encoder.encode("streamed content"));
                            controller.close();
                        },
                    })
                )
        );
        const response = await fetch("/stream");
        const { value } = await response.body.getReader().read();
        expect(response.headers.get("content-type")).toBe(null);
        expect(new TextDecoder().decode(value)).toBe("streamed content");
    });

    test("mock responses: error handling after reading body", async () => {
        mockFetch(() => "some text");

        const response = await fetch("/text");
        const responseClone = response.clone();
        const result = await response.text(); // read once

        expect(result).toBe("some text");

        // Rejects for every reader after body is used
        await expect(response.arrayBuffer()).rejects.toThrow(TypeError);
        await expect(response.blob()).rejects.toThrow(TypeError);
        await expect(response.bytes()).rejects.toThrow(TypeError);
        await expect(response.formData()).rejects.toThrow(TypeError);
        await expect(response.json()).rejects.toThrow(TypeError);
        await expect(response.text()).rejects.toThrow(TypeError);

        const cloneResult = await responseClone.text(); // read clone

        expect(cloneResult).toBe(result);

        // Clone rejects reader as well
        await expect(responseClone.text()).rejects.toThrow(TypeError);
    });
});
