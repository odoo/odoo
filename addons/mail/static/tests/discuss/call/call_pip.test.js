import {
    click,
    contains,
    defineMailModels,
    mockPipWindow,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { mailPopoutService } from "@mail/core/common/mail_popout_service";
import { describe, expect, getFixture, test } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { getService } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("Call has Picture-in-picture feature", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await click(".o-discuss-CallActionList button[title='More']");
    await contains("[name='picture-in-picture']");
});

test("Picture-in-picture copies the page's styles in standards mode", async () => {
    const { popoutIframe } = mockPipWindow();
    patch(mailPopoutService, {
        async addAssets() {
            expect.step("addAssets");
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='picture-in-picture']");
    await contains(".o-mail-Meeting", { target: popoutIframe.contentDocument });
    expect(popoutIframe.contentDocument.compatMode).toBe("CSS1Compat");
    expect.verifySteps([]);
});

test("Picture-in-picture of a call in a shadow root loads its own assets", async () => {
    const { popoutIframe } = mockPipWindow();
    patch(mailPopoutService, {
        async addAssets() {
            expect.step("addAssets");
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const host = document.createElement("div");
    getFixture().append(host);
    getService("discuss.rtc").rootEl = host.attachShadow({ mode: "open" });
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='picture-in-picture']");
    await contains(".o-mail-Meeting", { target: popoutIframe.contentDocument });
    expect.verifySteps(["addAssets"]);
});
