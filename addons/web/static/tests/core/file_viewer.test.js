import { expect, mockTouch, test, waitFor, waitForNone } from "@odoo/hoot";
import { click, press } from "@odoo/hoot-dom";
import { signal } from "@odoo/owl";
import { contains, getService, mountWithCleanup } from "@web/../tests/web_test_helpers";

import { FileModel } from "@web/core/file_viewer/file_model";
import { FileViewer } from "@web/core/file_viewer/file_viewer";
import { FileViewerPlugin } from "@web/core/file_viewer/file_viewer_plugin";
import { MainComponentsContainer } from "@web/core/main_components_container";

test("can delete an attachment from the file viewer", async () => {
    const attachment = Object.assign(new FileModel(), {
        id: 1,
        name: "test_image.png",
        mimetype: "image/png",
    });
    await mountWithCleanup(FileViewer, {
        props: {
            files: [attachment],
            startIndex: 0,
            canUnlink: () => true,
            onUnlink: (file) => {
                expect.step(`delete_file ${file.name}`);
                return true;
            },
        },
    });
    await waitFor(".o-FileViewer");
    await click(".o-FileViewer-headerButton[title='Remove']");
    expect.verifySteps(["delete_file test_image.png"]);
});

/**
 * @param {{ id?: number, name?: string }} [values]
 * @returns {FileModel}
 */
function makeImage({ id = 1, name = "test_image.png" } = {}) {
    return Object.assign(new FileModel(), { id, name, mimetype: "image/png" });
}

const RESET_ZOOM_BUTTON =
    ".o-FileViewer-toolbar .o-FileViewer-toolbarButton[title='Reset Zoom (0)']";
const ZOOM_IN_BUTTON = ".o-FileViewer-toolbar .o-FileViewer-toolbarButton[title='Zoom In (+)']";
const ZOOM_OUT_BUTTON = ".o-FileViewer-toolbar .o-FileViewer-toolbarButton[title='Zoom Out (-)']";

function imageAtScale(scale) {
    return `.o-FileViewer-viewImage[style*='scale3d(${scale}, ${scale}, 1)']`;
}

test("header shows the icon of an image file", async () => {
    await mountWithCleanup(FileViewer, {
        props: { files: [makeImage()], startIndex: 0 },
    });
    await waitFor(".o-FileViewer-header:count(1)");
    expect(".o-FileViewer-header i[title='Image']").toHaveCount(1);
});

test("image toolbar exposes its buttons", async () => {
    await mountWithCleanup(FileViewer, {
        props: { files: [makeImage()], startIndex: 0 },
    });
    await waitFor(".o-FileViewer-toolbar");
    expect(".o-FileViewer-toolbar").toHaveAttribute("role", "toolbar");
    expect(ZOOM_IN_BUTTON).toHaveCount(1);
    expect(RESET_ZOOM_BUTTON).toHaveCount(1);
    expect(`${RESET_ZOOM_BUTTON} i`).toHaveAttribute("data-icon", "recenter");
    expect(ZOOM_OUT_BUTTON).toHaveCount(1);
    expect(".o-FileViewer-toolbar [title='Rotate (r)']").toHaveCount(1);
    expect(".o-FileViewer-toolbar [title='Print']").toHaveCount(1);
    expect(".o-FileViewer-toolbar .o-FileViewer-download").toHaveCount(1);
});

test("reset zoom button is inert at default zoom and active once zoomed", async () => {
    await mountWithCleanup(FileViewer, {
        props: { files: [makeImage()], startIndex: 0 },
    });
    await waitFor(".o-FileViewer-toolbar");
    expect(RESET_ZOOM_BUTTON).toHaveClass(["pe-none", "text-muted"]);
    expect(RESET_ZOOM_BUTTON).toHaveAttribute("aria-disabled", "true");

    await click(ZOOM_IN_BUTTON);
    await waitFor(imageAtScale(1.5));
    expect(RESET_ZOOM_BUTTON).not.toHaveClass("pe-none");
    expect(RESET_ZOOM_BUTTON).not.toHaveClass("text-muted");
    expect(RESET_ZOOM_BUTTON).not.toHaveAttribute("aria-disabled");

    await click(RESET_ZOOM_BUTTON);
    await waitFor(imageAtScale(1));
    expect(RESET_ZOOM_BUTTON).toHaveClass(["pe-none", "text-muted"]);
    expect(RESET_ZOOM_BUTTON).toHaveAttribute("aria-disabled", "true");
});

test("zoom out button is inert at minimum zoom", async () => {
    await mountWithCleanup(FileViewer, {
        props: { files: [makeImage()], startIndex: 0 },
    });
    await waitFor(".o-FileViewer-toolbar");
    expect(ZOOM_OUT_BUTTON).not.toHaveClass("pe-none");
    expect(ZOOM_OUT_BUTTON).not.toHaveAttribute("aria-disabled");

    // a single zoom out step (0.5) brings the scale down to the minimum (0.5)
    await click(ZOOM_OUT_BUTTON);
    await waitFor(imageAtScale(0.5));
    expect(ZOOM_OUT_BUTTON).toHaveClass(["pe-none", "text-muted"]);
    expect(ZOOM_OUT_BUTTON).toHaveAttribute("aria-disabled", "true");

    await click(ZOOM_IN_BUTTON);
    await waitFor(imageAtScale(1));
    expect(ZOOM_OUT_BUTTON).not.toHaveClass("pe-none");
    expect(ZOOM_OUT_BUTTON).not.toHaveAttribute("aria-disabled");
});

test("keyboard shortcuts still work after the focused button is removed", async () => {
    const pdf = Object.assign(new FileModel(), {
        id: 2,
        name: "test_pdf.pdf",
        mimetype: "application/pdf",
    });
    await mountWithCleanup(FileViewer, {
        props: {
            files: [makeImage(), pdf],
            startIndex: 0,
            close: () => expect.step("close"),
        },
    });
    await waitFor(".o-FileViewer-toolbar");
    await click(ZOOM_IN_BUTTON);
    await waitFor(imageAtScale(1.5));
    expect(ZOOM_IN_BUTTON).toBeFocused();

    // switching to the PDF removes the image toolbar, and its focused button
    await press("ArrowRight");
    await waitFor(".o-FileViewer-header:contains(test_pdf.pdf)");
    expect(".o-FileViewer-toolbar").toHaveCount(0);
    expect(".o-FileViewer").toBeFocused();

    await press("ArrowLeft");
    await waitFor(".o-FileViewer-header:contains(test_image.png)");
    await press("Escape");
    expect.verifySteps(["close"]);
});

/**
 * @param {string[]} names
 * @param {number} startIndex
 * @param {Object} [props]
 */
async function mountImageViewer(names, startIndex, props = {}) {
    const files = names.map((name, index) => makeImage({ id: index + 1, name }));
    await mountWithCleanup(FileViewer, { props: { files, startIndex, ...props } });
    await waitFor(`.o-FileViewer-headerStart span:text('${names[startIndex]}'):count(1)`);
}

test("counter jumps to the typed position when it is valid", async () => {
    await mountImageViewer(["a.png", "b.png", "c.png"], 0);
    expect(".o-FileViewer-counterInput").toHaveValue("1");
    expect(".o-FileViewer-counterTotal").toHaveText("3");
    await contains(".o-FileViewer-counterInput:count(1)").edit("3");
    await waitFor(".o-FileViewer-headerStart span:text('c.png'):count(1)");
    expect(".o-FileViewer-counterInput").toHaveValue("3");
    expect(".o-FileViewer").toBeFocused();

    await contains(".o-FileViewer-counterInput:count(1)").edit("2", { confirm: "tab" });
    await waitFor(".o-FileViewer-headerStart span:text('b.png'):count(1)");
    expect(".o-FileViewer-counterInput").toHaveValue("2");

    await contains(".o-FileViewer-counterInput:count(1)").edit("4");
    await waitFor(".o-FileViewer-counterInput:value(2):count(1)");
    expect(".o-FileViewer-headerStart span:text('b.png')").toHaveCount(1);
});

test("counter click selects the position already typed", async () => {
    mockTouch(false);
    await mountImageViewer(["a.png", "b.png", "c.png"], 0);
    await contains(".o-FileViewer-counterInput:count(1)").edit("3", { confirm: false });
    await contains(".o-FileViewer-counterInput:count(1)").click();
    await press("2");
    expect(".o-FileViewer-counterInput").toHaveValue("2");
});

test("counter escape keeps the current file", async () => {
    await mountImageViewer(["a.png", "b.png", "c.png"], 1, {
        close: () => expect.step("close"),
    });
    await contains(".o-FileViewer-counterInput:count(1)").edit("3", { confirm: false });
    expect(".o-FileViewer-counterInput").toHaveValue("3");
    await press("Escape");
    await waitFor(".o-FileViewer-counterInput:value(2):count(1)");
    expect(".o-FileViewer-headerStart span:text('b.png')").toHaveCount(1);
    expect(".o-FileViewer").toBeFocused();
    expect.verifySteps([]);

    await press("Escape");
    expect.verifySteps(["close"]);
});

test("backdrop click drops the typed position and closes the viewer without touch", async () => {
    mockTouch(false);
    await mountImageViewer(["a.png", "b.png", "c.png"], 0, {
        close: () => expect.step("close"),
    });
    await contains(".o-FileViewer-counterInput:count(1)").edit("3", { confirm: false });
    await contains(".o-FileViewer-main:count(1)").click();
    expect.verifySteps(["close"]);
    await waitFor(".o-FileViewer-counterInput:value(1):count(1)");
    expect(".o-FileViewer-headerStart span:text('a.png')").toHaveCount(1);
});

test("backdrop tap applies the typed position, the next one closes on touch devices", async () => {
    mockTouch(true);
    await mountImageViewer(["a.png", "b.png", "c.png"], 0, {
        close: () => expect.step("close"),
    });
    await contains(".o-FileViewer-counterInput:count(1)").edit("3", { confirm: false });
    await contains(".o-FileViewer-main:count(1)").click();
    await waitFor(".o-FileViewer-headerStart span:text('c.png'):count(1)");
    expect(".o-FileViewer-counterInput").toHaveValue("3");
    expect.verifySteps([]);

    await contains(".o-FileViewer-main:count(1)").click();
    expect.verifySteps(["close"]);
});

test("remove acts on the shown file after a position is typed on touch devices", async () => {
    mockTouch(true);
    await mountImageViewer(["a.png", "b.png", "c.png"], 0, {
        canUnlink: () => true,
        onUnlink: (file) => expect.step(`remove ${file.name}`),
    });
    await contains(".o-FileViewer-counterInput:count(1)").edit("3", { confirm: false });
    await contains(".o-FileViewer-headerButton[title='Remove']:count(1)").click();
    expect.verifySteps(["remove a.png"]);
    await waitFor(".o-FileViewer-counterInput:value(1):count(1)");
    expect(".o-FileViewer-headerStart span:text('a.png')").toHaveCount(1);
});

test("press outside the viewer drops the typed position on touch devices", async () => {
    mockTouch(true);
    await mountImageViewer(["a.png", "b.png", "c.png"], 0);
    await contains(".o-FileViewer-counterInput:count(1)").edit("3", { confirm: false });
    await click(document.body);
    await waitFor(".o-FileViewer-counterInput:value(1):count(1)");
    expect(".o-FileViewer-headerStart span:text('a.png')").toHaveCount(1);
});

test("viewer follows a files list given as a function", async () => {
    const [a, b, c, d, e, f, g] = [..."abcdefg"].map((name, index) =>
        makeImage({ id: index + 1, name: `${name}.png` })
    );
    d.checksum = g.checksum = "copy";
    const archive = Object.assign(new FileModel(), {
        id: 8,
        name: "archive.zip",
        mimetype: "application/zip",
    });
    const files = signal([a, archive, b, c, d, e, f, g]);
    await mountWithCleanup(MainComponentsContainer);
    getService(FileViewerPlugin)
        .createFileViewer()
        .open(d, () => files());
    await waitFor(".o-FileViewer-counterInput:value(4):count(1)");
    expect(".o-FileViewer-counterTotal").toHaveText("7");
    expect(".o-FileViewer-headerStart span:text('d.png')").toHaveCount(1);

    // another file leaves: the shown one stays
    files.set([archive, b, c, d, e, f, g]);
    await waitFor(".o-FileViewer-counterInput:value(3):count(1)");
    expect(".o-FileViewer-counterTotal").toHaveText("6");
    expect(".o-FileViewer-headerStart span:text('d.png')").toHaveCount(1);

    // the shown file and the one after it leave: the next one left is shown, not the copy
    files.set([archive, b, c, f, g]);
    await waitFor(".o-FileViewer-headerStart span:text('f.png'):count(1)");
    expect(".o-FileViewer-counterInput").toHaveValue("3");
    expect(".o-FileViewer-counterTotal").toHaveText("4");

    // no file is left after the shown one: the last one is shown
    files.set([archive, b, c]);
    await waitFor(".o-FileViewer-headerStart span:text('c.png'):count(1)");
    expect(".o-FileViewer-counterInput").toHaveValue("2");
    expect(".o-FileViewer-counterTotal").toHaveText("2");

    // a single file is left: the counter is hidden
    files.set([archive, b]);
    await waitFor(".o-FileViewer-headerStart span:text('b.png'):count(1)");
    expect(".o-FileViewer-counterInput").toHaveCount(0);

    files.set([archive]);
    await waitForNone(".o-FileViewer");
});
