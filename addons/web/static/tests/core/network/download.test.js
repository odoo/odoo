import { after, describe, expect, test, runAllTimers } from "@odoo/hoot";
import { mockFetch } from "@odoo/hoot-mock";
import { allowTranslations } from "@web/../tests/web_test_helpers";

import { download, downloadFile, parse } from "@web/core/network/download";
import { ConnectionLostError, RequestEntityTooLargeError, RPCError } from "@web/core/network/rpc";

describe.current.tags("headless");

test("parse: tab character in quoted-string filename is valid per RFC 2616", () => {
    // HT (\x09) is valid qdtext: TEXT includes LWS which includes HT
    const result = parse('attachment; filename="\ttabFilename.gif"');
    expect(result.parameters.filename).toBe("\ttabFilename.gif");
});

test("handles connection error when behind a server", async () => {
    mockFetch(() => new Response("", { status: 502 }));

    const error = new ConnectionLostError("/some_url");
    await expect(download({ data: {}, url: "/some_url" })).rejects.toThrow(error);
});

test("handles request entity too large error when behind a server", async () => {
    const serverError = /* xml */ `<html><body><h1>413 Request Entity Too Large</h1></body></html>`;
    mockFetch(() => new Response(new Blob([serverError], { type: "text/html" }), { status: 413 }));

    const error = new RequestEntityTooLargeError();
    await expect(download({ data: {}, url: "/some_url" })).rejects.toThrow(error);
});

test("handles connection error when network unavailable", async () => {
    mockFetch(() => Promise.reject());

    const error = new ConnectionLostError("/some_url");
    await expect(download({ data: {}, url: "/some_url" })).rejects.toThrow(error);
});

test("handles business error from server", async () => {
    const serverError = {
        code: 0,
        data: {
            name: "odoo.exceptions.RedirectWarning",
            arguments: ["Business Error Message", "someArg"],
            message: "Business Error Message",
        },
        message: "Odoo Server Error",
    };

    mockFetch(() => new Blob([JSON.stringify(serverError)], { type: "text/html" }));

    let error = null;
    try {
        await download({
            data: {},
            url: "/some_url",
        });
    } catch (e) {
        error = e;
    }
    expect(error).toBeInstanceOf(RPCError);
    expect(error.data).toEqual(serverError.data);
});

test("handles arbitrary error", async () => {
    const serverError = /* xml */ `<html><body><div>HTML error message</div></body></html>`;

    mockFetch(() => new Blob([JSON.stringify(serverError)], { type: "text/html" }));

    let error = null;
    try {
        await download({
            data: {},
            url: "/some_url",
        });
    } catch (e) {
        error = e;
    }

    expect(error).toBeInstanceOf(RPCError);
    expect(error.message).toBe("Arbitrary Uncaught Python Exception");
    expect(error.data.debug.trim()).toBe("200\nHTML error message");
});

test("handles success download", async () => {
    allowTranslations();
    // This test relies on a implementation detail of the lowest layer of download
    // That is, a link will be created with the download attribute

    mockFetch((_, { body }) => {
        expect(body).toBeInstanceOf(FormData);
        expect(body.get("someKey")).toBe("someValue");
        expect(body.has("token")).toBe(false);
        expect(body.has("csrf_token")).toBe(true);
        expect.step("fetching file");

        return new Blob(["some plain text file"], { type: "text/plain" });
    });

    const deferred = Promise.withResolvers();

    // This part asserts the implementation detail in question
    const downloadOnClick = (ev) => {
        const target = ev.target;
        if (target.tagName === "A" && "download" in target.attributes) {
            ev.preventDefault();

            expect(target.href).toMatch(/^blob:/);
            expect.step("file downloaded");
            document.removeEventListener("click", downloadOnClick);
            deferred.resolve();
        }
    };

    document.addEventListener("click", downloadOnClick);
    after(() => document.removeEventListener("click", downloadOnClick));

    expect("a[download]").toHaveCount(0); // link will be added by download
    download({ data: { someKey: "someValue" }, url: "/some_url" });
    await deferred.promise;
    expect.verifySteps(["fetching file", "file downloaded"]);
});

test("url with an apostrophe is fetched, not turned into a text blob", async () => {
    allowTranslations();

    const fileUrl = "/web/content/1?filename=file'name.zip&download=true";
    mockFetch((url) => {
        expect.step(url);
        return new Response(new Blob(["zip"], { type: "application/zip" }), {
            headers: { "Content-Disposition": "attachment; filename*=UTF-8''file%27name.zip" },
        });
    });

    await downloadFile(fileUrl);
    await runAllTimers();
    expect.verifySteps([fileUrl]);
});
