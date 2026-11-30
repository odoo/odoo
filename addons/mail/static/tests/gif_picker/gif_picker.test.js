import {
    SIZES,
    click,
    contains as mailContains,
    defineMailModels,
    insertText,
    openDiscuss,
    openFormView,
    openMessagingMenu,
    patchUiSize,
    scroll,
    start,
    startServer,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { describe, expect, test } from "@odoo/hoot";
import { contains, getService, onRpc, preloadBundle } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

import { GifPicker } from "@mail/discuss/gif_picker/common/gif_picker";
import { animationFrame, waitFor, waitForNone } from "@odoo/hoot-dom";

describe.current.tags("desktop");
defineMailModels();
preloadBundle("web.assets_emoji");

let gifId = 0;
const gifFactory = (count = 1, options = {}) => {
    const gifs = [];
    for (let i = 0; i < count; i++) {
        gifs.push({
            id: `${gifId}`,
            title: "",
            media_formats: {
                tinygif: {
                    url: options.url || "https://media.tenor.com/np49Y1vrJO8AAAAM/crying-cry.gif",
                    duration: 0,
                    preview: "",
                    dims: [220, 190],
                    size: 1007885,
                },
            },
            created: 1654414453.782169,
            content_description: "Cry GIF",
            itemurl: "https://tenor.com/view/cry-gif-25866484",
            url: "https://tenor.com/bUHdw.gif",
            tags: ["cry"],
            flags: [],
            hasaudio: false,
        });
        gifId++;
    }
    return gifs;
};

const rpc = {
    search: {
        results: gifFactory(2),
        next: "CAgQpIGj_8WN_gIaHgoKAD-_xMQ20dMU_xIQ1MVHUnSAQxC98Y6VAAAAADAI",
    },
    categories: {
        locale: "en",
        tags: [
            {
                searchterm: "cry",
                path: "/v2/search?q=cry&locale=en&component=categories&contentfilter=low",
                image: "https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif",
                name: "#cry",
            },
            {
                searchterm: "yes",
                path: "/v2/search?q=yes&locale=en&component=categories&contentfilter=low",
                image: "https://media.tenor.com/UVmpVqlpVhQAAAAM/yess-yes.gif",
                name: "#yes",
            },
            {
                searchterm: "no",
                path: "/v2/search?q=no&locale=en&component=categories&contentfilter=low",
                image: "https://media.tenor.com/aeswYw-86k8AAAAM/no-nooo.gif",
                name: "#no",
            },
            {
                searchterm: "lol",
                path: "/v2/search?q=lol&locale=en&component=categories&contentfilter=low",
                image: "https://media.tenor.com/BiseY2UXovAAAAAM/lmfao-laughing.gif",
                name: "#lol",
            },
        ],
    },
};

test("composer should display a GIF button", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    await openDiscuss(channelId);
    await waitFor("button[title='Send GIF']:count(1)");
});

test("Composer GIF button should open the GIF picker (discuss app)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await waitFor(".o-discuss-GifPicker:count(1)");
    await contains(".o-mail-DiscussContent-header:count(1)").click(); // ensure the picker reopens correctly
    await waitForNone(".o-discuss-GifPicker");
    await contains("button[title='Send GIF']:count(1)").click();
    await waitFor(".o-discuss-GifPicker:count(1)");
});

test("Composer GIF and emoji pickers open one at a time (discuss app)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Add Emojis']:count(1)").click();
    await waitFor(".o-EmojiPicker:count(1)");
    await contains("button[title='Send GIF']:count(1)").click();
    await waitFor(".o-discuss-GifPicker:count(1)");
    await waitForNone(".o-EmojiPicker");
    await contains("button[title='Add Emojis']:count(1)").click();
    await waitFor(".o-EmojiPicker:count(1)");
    await waitForNone(".o-discuss-GifPicker");
});

test("Composer GIF button should open the GIF picker (chat window)", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem:contains('General'):count(1)").click();
    await waitFor(".o-mail-ChatWindow .o-mail-Composer-html:focus:count(1)");
    await contains(".o-mail-ChatWindow .o-mail-Composer [title='More Actions']:count(1)").click();
    await contains(".o-dropdown-item:contains('Send GIF'):count(1)").click();
    await waitFor(".o-discuss-GifPicker:count(1)");
});

test("Not loading of GIF categories when feature is not available", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    let isFeatureEnabled = true;
    onRpc("/discuss/gif/categories", () => {
        expect.step("/discuss/gif/categories");
        if (isFeatureEnabled) {
            return rpc.categories;
        }
    });
    await start();
    await openDiscuss(channelId);
    const store = getService(StorePlugin).store;
    store.hasGifPickerFeature = false;
    isFeatureEnabled = false;
    await contains("button[title='Send GIF']:count(1)").click();
    await waitFor(".o-discuss-GifPicker:count(1)");
    await animationFrame();
    expect.verifySteps([]); // no "/discuss/gif/categories"
    await contains("button[title='Send GIF']:count(1)").click();
    await waitForNone(".o-discuss-GifPicker");
    store.hasGifPickerFeature = true;
    isFeatureEnabled = true;
    await contains("button[title='Send GIF']:count(1)").click();
    await waitFor(".o-discuss-GifPicker:count(1)");
    await expect.waitForSteps(["/discuss/gif/categories"]);
});

test("Searching for a GIF", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await insertText("input[placeholder='Search Klipy']", "search");
    await waitFor("i[aria-label='back']:count(1)");
    await waitFor(".o-discuss-Gif:count(2)");
});

test("Open a GIF category trigger the search for the category", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await contains(
        "img[data-src='https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif']:count(1)"
    ).click();
    await waitFor(".o-discuss-Gif:count(2)");
    await mailContains("input[placeholder='Search Klipy']", { value: "cry" });
});

test("Can have GIF categories with same name", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => ({
        locale: "en",
        tags: [
            {
                searchterm: "duplicate",
                path: "/v2/search?q=duplicate&locale=en&component=categories&contentfilter=low",
                image: "https://media.tenor.com/BiseY2UXovAAAAAM/duplicate.gif",
                name: "#duplicate",
            },
            {
                searchterm: "duplicate",
                path: "/v2/search?q=duplicate&locale=en&component=categories&contentfilter=low",
                image: "https://media.tenor.com/BiseY2UXovAAAAAM/duplicate.gif",
                name: "#duplicate",
            },
        ],
    }));
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await waitFor(
        "img[data-src='https://media.tenor.com/BiseY2UXovAAAAAM/duplicate.gif']:count(2)"
    );
});

test("Reopen GIF category list when going back", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await contains(
        "img[data-src='https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif']:count(1)"
    ).click();
    await contains("i[aria-label='back']:count(1)").click();
    await waitFor(".o-discuss-GifPicker div[aria-label='list']:count(1)");
});

test("Add GIF to favorite", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await click("button[title='Send GIF']");
    await click("img[data-src='https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif']");
    await click(":nth-child(1 of div) > .o-discuss-Gif [data-icon='star']");
    await waitFor(".o-discuss-Gif [data-icon='star'].oi-filled:count(1)");
    await click("i[aria-label='back']");
    await click(".o-discuss-GifPicker div[aria-label='list-item']:text('Favorites')");
    await waitFor(".o-discuss-Gif:count(1)");
});

test("Chatter should not have the GIF button", async () => {
    const pyEnv = await startServer();
    await start();
    const partnerId = pyEnv["res.partner"].create({ name: "John Doe" });
    await openFormView("res.partner", partnerId);
    await contains("button:text('Log note'):enabled:count(1)").click();
    await waitForNone("button[title='Send GIF']");
});

test("Composer GIF button should open the GIF picker keyboard in footer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await click("button[title='More Actions']");
    await click(".dropdown-item:contains('Send GIF')");
    await waitFor(".o-mail-Composer-footer .o-discuss-GifPicker:count(1)");
});

test("Searching for a GIF with a failling RPC should display an error", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => {
        throw new Error("Rpc failed");
    });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await insertText("input[placeholder='Search Klipy']", "search");
    await waitFor(".o-discuss-GifPicker-error:count(1)");
});

test("Scrolling at the bottom should trigger the search to load more gif, even after visiting the favorite.", async () => {
    patch(GifPicker.prototype, {
        get style() {
            return "width: 200px;height: 200px;background: #000";
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => {
        const _rpc = rpc.search;
        _rpc.results = gifFactory(4);
        return _rpc;
    });
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    // gif picker quires extra delay before click (to give time to load initial state)
    await waitFor(".o-discuss-GifPicker:count(1)");
    await contains(
        ".o-discuss-GifPicker div[aria-label='list-item']:text('Favorites'):count(1)"
    ).click();
    await contains("i[aria-label='back']:count(1)").click();
    await contains(
        "img[data-src='https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif']:count(1)"
    ).click();
    await waitFor(".o-discuss-Gif:count(4)");
    await scroll(".o-discuss-GifPicker-content", "bottom");
    await waitFor(".o-discuss-Gif:count(8)");
});

test("Pause GIF when thread is not focused", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await click("button[title='Send GIF']");
    await click("img[data-src='https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif']");
    await click("img[data-src='https://media.tenor.com/np49Y1vrJO8AAAAM/crying-cry.gif']:eq(0)");
    await waitFor(".o-mail-LinkPreviewImage img:not([data-paused]):count(1)");
    await click("button[title='Send GIF']");
    await waitFor(".o-mail-LinkPreviewImage img[data-paused]:count(1)");
    await click(".o-mail-Composer-html");
    await waitFor(".o-mail-LinkPreviewImage img:not([data-paused]):count(1)");
});

test("Show help when no favorite GIF", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    // gif picker quires extra delay before click (to give time to load initial state)
    await waitFor(".o-discuss-GifPicker:count(1)");
    await contains(
        ".o-discuss-GifPicker div[aria-label='list-item']:text('Favorites'):count(1)"
    ).click();
    await waitFor("span:text('So uhh... maybe go favorite some GIFs?'):count(1)");
});

test("Clicking GIF preview does not raise an error", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "" });
    onRpc("/discuss/gif/categories", () => rpc.categories);
    onRpc("/discuss/gif/search", () => rpc.search);
    await start();
    await openDiscuss(channelId);
    await contains("button[title='Send GIF']:count(1)").click();
    await contains(
        "img[data-src='https://media.tenor.com/6uIlQAHIkNoAAAAM/cry.gif']:count(1)"
    ).click();
    await contains(
        "img[data-src='https://media.tenor.com/np49Y1vrJO8AAAAM/crying-cry.gif']:eq(0):count(1)"
    ).click();
    await contains(".o-mail-LinkPreviewImage img:count(1)").click();
    await waitFor(".o-mail-Message:count(1)");
});
