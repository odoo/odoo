import {
    click,
    defineMailModels,
    dragBy,
    expectRectInFixture,
    getRectInFixture,
    MENU_ACTIVE_IDS,
    openMessagingMenu,
    patchUiSize,
    setupChatHub,
    SIZES,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { CHAT_HUB_KEY } from "@mail/core/common/chat_hub_model";
import { CHAT_WINDOW_CSS_WIDTH, CHAT_WINDOW_LIMITS } from "@mail/core/common/chat_window_model";
import { animationFrame, describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { contains, getService } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

const SCREEN = { width: 1366, height: 768 };

/** @param {string} name */
function chatWindow(name) {
    return `.o-mail-ChatWindow:has(.o-mail-ChatWindow-displayName:text('${name}'))`;
}

test("move a chat window by its header", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await patchUiSize(SCREEN);
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(3)");
    const inRow = getRectInFixture(".o-mail-ChatWindow");
    // grab the name, whose click opens the actions menu
    await dragBy("[title='Open Actions Menu']", -600, -50);
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    expectRectInFixture(".o-mail-ChatWindow", {
        ...inRow,
        left: inRow.left - 600,
        top: inRow.top - 50,
    });
    expect(".o-mail-ChatBubble").toHaveCount(0);
    expect(".o-dropdown--menu").toHaveCount(0);
    const moved = getRectInFixture(".o-mail-ChatWindow");
    expect(JSON.parse(localStorage.getItem(CHAT_HUB_KEY)).opened[0].position).toEqual({
        left: moved.left,
        bottom: SCREEN.height - moved.top - moved.height,
    });
    await click(".o-mail-ChatWindow-header");
    await waitFor(".o-mail-ChatBubble:count(1)");
    await waitForNone(".o-mail-ChatWindow");
    await click(".o-mail-ChatBubble");
    await waitFor(".o-mail-ChatWindow:count(1)");
    expectRectInFixture(".o-mail-ChatWindow", moved);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await waitFor(".o-dropdown--menu:count(1)");
});

test("moving a chat window keeps it on the screen", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await patchUiSize(SCREEN);
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(3)");
    const { width, height } = getRectInFixture(".o-mail-ChatWindow");
    const { margin } = CHAT_WINDOW_LIMITS;
    await dragBy(".o-mail-ChatWindow-header", 3000, 3000);
    expectRectInFixture(".o-mail-ChatWindow", {
        left: SCREEN.width - margin - width,
        top: SCREEN.height - margin - height,
    });
    await dragBy(".o-mail-ChatWindow-header", -3000, -3000);
    expectRectInFixture(".o-mail-ChatWindow", { left: margin, top: margin });
});

test("a moved chat window opens at its place after a reload, and in the row once closed", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await patchUiSize(SCREEN);
    setupChatHub({
        opened: [
            {
                id: channelId,
                size: { width: 400, height: 500 },
                position: { left: 30, top: 40 },
            },
        ],
    });
    await start();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    expectRectInFixture(".o-mail-ChatWindow", { left: 30, top: 40, width: 400, height: 500 });
    await click(".o-mail-ChatWindow-header [title*='Close Chat Window']");
    await waitForNone(".o-mail-ChatWindow");
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem:count(1)").click();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(3)");
    const chatHub = getService("mail.store").chatHub;
    const rowEnd =
        SCREEN.width - (chatHub.BUBBLE_START + chatHub.BUBBLE + chatHub.BUBBLE_OUTER * 2);
    expectRectInFixture(".o-mail-ChatWindow", {
        left: rowEnd - CHAT_WINDOW_CSS_WIDTH,
        width: CHAT_WINDOW_CSS_WIDTH,
    });
});

test("a moved chat window stays in its corner and on the screen when the screen is resized", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await patchUiSize(SCREEN);
    setupChatHub({
        opened: [
            {
                id: channelId,
                size: { width: 400, height: 500 },
                position: { right: 20, bottom: 30 },
            },
        ],
    });
    await start();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    expectRectInFixture(".o-mail-ChatWindow", { left: 946, top: 238, width: 400, height: 500 });
    await patchUiSize({ width: 1000, height: 700 });
    await animationFrame();
    expectRectInFixture(".o-mail-ChatWindow", { left: 580, top: 170, width: 400, height: 500 });
    await patchUiSize({ width: 1000, height: 400 });
    await animationFrame();
    const { margin } = CHAT_WINDOW_LIMITS;
    expectRectInFixture(".o-mail-ChatWindow", {
        left: 580,
        top: margin,
        width: 400,
        height: 400 - 2 * margin,
    });
    await patchUiSize(SCREEN);
    await animationFrame();
    expectRectInFixture(".o-mail-ChatWindow", { left: 946, top: 238, width: 400, height: 500 });
});

test("resizing a chat window in the row moves its neighbours and sizes the next windows", async () => {
    const pyEnv = await startServer();
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
        { name: "Support" },
    ]);
    await patchUiSize(SCREEN);
    setupChatHub({ opened: [generalId, salesId] });
    await start();
    await waitFor(".o-mail-ChatWindow:count(2)");
    const general = getRectInFixture(chatWindow("General"));
    const sales = getRectInFixture(chatWindow("Sales"));
    await dragBy(`${chatWindow("Sales")} .o-mail-ResizeHandles-handle.o-nw`, 60, 100);
    const resized = {
        left: sales.left + 60,
        top: sales.top + 100,
        width: sales.width - 60,
        height: sales.height - 100,
    };
    expectRectInFixture(chatWindow("Sales"), resized);
    expectRectInFixture(chatWindow("General"), { ...general, left: general.left + 60 });
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem-name:text('Support'):count(1)").click();
    await waitFor(`${chatWindow("Support")}:count(1)`);
    const gap = getService("mail.store").chatHub.WINDOW_INBETWEEN * 2;
    expectRectInFixture(chatWindow("Support"), {
        ...resized,
        left: general.left + 60 - gap - resized.width,
    });
});

test("resizing a moved chat window keeps it within its limits and sizes only that window", async () => {
    const pyEnv = await startServer();
    const [generalId] = pyEnv["discuss.channel"].create([{ name: "General" }, { name: "Sales" }]);
    await patchUiSize(SCREEN);
    setupChatHub({
        opened: [
            {
                id: generalId,
                size: { width: 400, height: 500 },
                position: { left: 30, top: 40 },
            },
        ],
    });
    await start();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    const { margin, maxWidth, minHeight, minWidth } = CHAT_WINDOW_LIMITS;
    await dragBy(".o-mail-ResizeHandles-handle.o-se", 2000, 2000);
    expectRectInFixture(".o-mail-ChatWindow", {
        left: 30,
        top: 40,
        width: maxWidth,
        height: SCREEN.height - margin - 40,
    });
    await dragBy(".o-mail-ResizeHandles-handle.o-se", -2000, -2000);
    expectRectInFixture(".o-mail-ChatWindow", {
        left: 30,
        top: 40,
        width: minWidth,
        height: minHeight,
    });
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem-name:text('Sales'):count(1)").click();
    await waitFor(`${chatWindow("Sales")}:count(1)`);
    expectRectInFixture(chatWindow("Sales"), { width: CHAT_WINDOW_CSS_WIDTH });
});

test("reset the position and size of a chat window, or of all of them", async () => {
    const pyEnv = await startServer();
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
        { name: "Support" },
    ]);
    await patchUiSize(SCREEN);
    setupChatHub({ opened: [generalId, salesId] });
    await start();
    await waitFor(".o-mail-ChatWindow:count(2)");
    await dragBy(`${chatWindow("Sales")} .o-mail-ResizeHandles-handle.o-nw`, 60, 100);
    const sales = getRectInFixture(chatWindow("Sales"));
    await dragBy(`${chatWindow("General")} .o-mail-ChatWindow-header`, -300, -100);
    await waitFor(`${chatWindow("General")} .o-mail-ResizeHandles-handle:count(8)`);
    await contains(`${chatWindow("General")} [title='Open Actions Menu']:count(1)`).click();
    await click(".o-dropdown-item:text('Reset Position and Size')");
    await waitFor(`${chatWindow("General")} .o-mail-ResizeHandles-handle:count(3)`);
    const gap = getService("mail.store").chatHub.WINDOW_INBETWEEN * 2;
    expectRectInFixture(chatWindow("General"), {
        ...sales,
        left: sales.left - gap - sales.width,
    });
    // the windows opened next get the size of Sales, which has nothing of its own to reset
    await contains(`${chatWindow("Sales")} [title='Open Actions Menu']:count(1)`).click();
    await waitFor(".o-dropdown-item:text('Search Messages'):count(1)");
    expect(".o-dropdown-item:text('Reset Position and Size')").toHaveCount(0);
    await click("button[title='Chat Options']");
    await click(".o-dropdown-item:text('Reset chat window positions and sizes')");
    await animationFrame();
    expectRectInFixture(chatWindow("Sales"), { width: CHAT_WINDOW_CSS_WIDTH });
    expectRectInFixture(chatWindow("General"), { width: CHAT_WINDOW_CSS_WIDTH });
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await contains(".o-mail-NotificationItem-name:text('Support'):count(1)").click();
    await waitFor(`${chatWindow("Support")}:count(1)`);
    expectRectInFixture(chatWindow("Support"), { width: CHAT_WINDOW_CSS_WIDTH });
});

test("small screens show a moved chat window full screen, without moving or resizing it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await patchUiSize(SCREEN);
    setupChatHub({
        opened: [
            {
                id: channelId,
                size: { width: 400, height: 500 },
                position: { left: 30, top: 40 },
            },
        ],
    });
    await start();
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    await patchUiSize({ size: SIZES.SM });
    await waitFor(".o-mail-ChatWindow.o-mobile:count(1)");
    expect(".o-mail-ResizeHandles-handle").toHaveCount(0);
    const fullScreen = { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };
    expectRectInFixture(".o-mail-ChatWindow", fullScreen);
    await dragBy(".o-mail-ChatWindow-header", -100, -100);
    expectRectInFixture(".o-mail-ChatWindow", fullScreen);
    await patchUiSize(SCREEN);
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    expectRectInFixture(".o-mail-ChatWindow", { left: 30, top: 40, width: 400, height: 500 });
});
