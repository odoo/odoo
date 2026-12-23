import { onMounted, onPatched } from "@odoo/owl";
import {
    click,
    defineMailModels,
    hover,
    observeRenders,
    openDiscuss,
    prepareObserveRenders,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { insertTextInComposer } from "@mail/../tests/mail_test_helpers_composer";
import { Composer } from "@mail/core/common/composer";
import { Message } from "@mail/core/common/message";
import { MessageAction } from "@mail/core/common/message_actions";
import { describe, expect, rightClick, test, waitFor } from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

test("posting new message should only render relevant part", async () => {
    // For example, it should not render old messages again
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageIds = [];
    for (let i = 0; i < 10; i++) {
        messageIds.push(
            pyEnv["mail.message"].create({
                body: `not_empty_${i}`,
                model: "discuss.channel",
                res_id: channelId,
            })
        );
    }
    messageIds.pop(); // remove last as it might need re-render (it was the newest message before)
    let posting = false;
    prepareObserveRenders();
    patch(Message.prototype, {
        setup() {
            const cb = () => {
                if (posting) {
                    if (messageIds.includes(this.message.id)) {
                        throw new Error(
                            "Should not re-render old messages again on posting a new message"
                        );
                    }
                }
            };
            onMounted(cb);
            onPatched(cb);
            return super.setup();
        },
    });
    await start();
    const stopObserve1 = observeRenders();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(10)");
    await insertTextInComposer(".o-mail-Composer", "Test");
    const result1 = stopObserve1();
    // LessThan because renders could be batched
    expect(result1.get(Message)).toBeLessThan(11); // 10: all messages initially
    const stopObserve2 = observeRenders();
    posting = true;
    triggerHotkey("Enter");
    await waitFor(".o-mail-Message:count(11)");
    posting = false;
    const result2 = stopObserve2();
    expect(result2.get(Composer)).toBeLessThan(3); // 2: temp disabling + clear content
    expect(result2.get(Message)).toBeLessThan(4); // 3: new temp msg + new genuine msg + prev msg
});

test("replying to message should only render relevant part", async () => {
    // For example, it should not render all messages when selecting message to reply
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageIds = pyEnv["mail.message"].create(
        range(10).map((i) => ({ body: `${i}`, model: "discuss.channel", res_id: channelId }))
    );
    messageIds.pop(); // remove last as this is the one to be replied to
    let replying = false;
    prepareObserveRenders();
    patch(Message.prototype, {
        setup() {
            const cb = () => {
                if (replying) {
                    if (messageIds.includes(this.message.id)) {
                        throw new Error(
                            "Should not re-render other messages on replying to a message"
                        );
                    }
                }
            };
            onMounted(cb);
            onPatched(cb);
            return super.setup();
        },
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(10)");
    await hover(".o-mail-Message:last");
    const stopObserve = observeRenders();
    replying = true;
    await click(".o-mail-Message:last [title='Expand']");
    await click(".o-dropdown-item:contains('Reply')");
    await waitFor(".o-mail-Composer:has(:text('Replying to Mitchell Admin')):count(1)");
    replying = false;
    const result = stopObserve();
    expect(result.get(Composer)).toBeLessThan(2);
    expect(result.get(Message)).toBeLessThan(3);
});

test("right-click message selection should only render relevant part", async () => {
    // For example, it should not render all messages when right-click selecting message from opening dropdown with actions
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageIds = pyEnv["mail.message"].create(
        range(10).map((i) => ({ body: `${i}`, model: "discuss.channel", res_id: channelId }))
    );
    messageIds.pop(); // remove last as this is the one to be right-clicking
    let rightClicking = false;
    prepareObserveRenders();
    patch(Message.prototype, {
        setup() {
            const cb = () => {
                if (rightClicking) {
                    if (messageIds.includes(this.message.id)) {
                        throw new Error(
                            "Should not re-render other messages on right-clicking on a message"
                        );
                    }
                }
            };
            onMounted(cb);
            onPatched(cb);
            return super.setup();
        },
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(10)");
    const stopObserve = observeRenders();
    rightClicking = true;

    await rightClick(".o-mail-Message:last");
    await waitFor(".dropdown-menu .o-mail-ActionList:count(1)");
    rightClicking = false;
    const result = stopObserve();
    expect(result.get(Message)).toBe(1);
});

test("message actions are only created on first use", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    const messageIds = pyEnv["mail.message"].create(
        range(3).map((i) => ({ body: `msg_${i}`, model: "discuss.channel", res_id: channelId }))
    );
    const createdFor = new Set();
    patch(MessageAction.prototype, {
        setup() {
            createdFor.add(this.params.message.id);
            return super.setup();
        },
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(3)");
    expect([...createdFor]).toEqual([]);
    await hover(".o-mail-Message:last");
    await waitFor(".o-mail-Message:last [title='Expand']:count(1)");
    expect([...createdFor]).toEqual([messageIds.at(-1)]);
});
