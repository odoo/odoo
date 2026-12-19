import { describe, expect, test } from "@odoo/hoot";
import { Deferred } from "@odoo/hoot-mock";
import { makeMockEnv, patchWithCleanup, preloadBundle } from "@web/../tests/web_test_helpers";

import { emojiLoader } from "@web/core/emoji_picker/emoji_loader";

describe.current.tags("headless");
preloadBundle("web.assets_emoji");

test("aborted load does not block the other loads", async () => {
    await makeMockEnv();
    const bundleLoaded = new Deferred();
    const loadEmojiBundle = emojiLoader.loadEmojiBundle.bind(emojiLoader);
    patchWithCleanup(emojiLoader, {
        _loadingPromise: null,
        _map: null,
        categories: [],
        emojis: [],
        async loadEmojiBundle() {
            await bundleLoaded;
            return loadEmojiBundle();
        },
    });
    const abortedLoad = emojiLoader.load();
    abortedLoad.then(() => expect.step("aborted load resolved"));
    emojiLoader.load().then(() => expect.step("other load resolved"));
    abortedLoad.abort();
    bundleLoaded.resolve();
    await expect.waitForSteps(["other load resolved"]);
    expect(emojiLoader.loaded).toBe(true);
});
