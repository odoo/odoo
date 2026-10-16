import {
    contains as mailContains,
    defineMailModels,
    insertText,
    openFormView,
    scroll,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { FOLLOWERS_OPEN_MAX_WAIT, LOAD_MORE_LIMIT } from "@mail/core/web/follower_list";

import { describe, expect, test } from "@odoo/hoot";
import {
    advanceTime,
    freezeTime,
    press,
    tick,
    unfreezeTime,
    waitFor,
    waitForNone,
} from "@odoo/hoot-dom";
import { contains, mockService, onRpc, serverState } from "@web/../tests/web_test_helpers";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

test("base rendering not editable", async () => {
    await start();
    await openFormView("res.partner", undefined, {});
    await waitFor(".o-mail-Followers:count(1)");
    await waitFor(".o-mail-Followers-button:disabled:count(1)");
    await waitForNone(".o-mail-Followers-dropdown");
    await contains(".o-mail-Followers-button:count(1)").click();
    await waitForNone(".o-mail-Followers-dropdown");
});

test("base rendering editable", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    await start();
    await openFormView("res.partner", partnerId);
    await waitFor(".o-mail-Followers:count(1)");
    await waitFor(".o-mail-Followers-button:count(1)");
    await waitFor(".o-mail-Followers-button:first:enabled:count(1)");
    await waitForNone(".o-mail-Followers-dropdown");
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Followers-dropdown:count(1)");
});

test("opening the dropdown waits for followers, up to a limit when it is slow", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(range(21).map((i) => ({ name: `Partner${i}` })));
    pyEnv["mail.followers"].create(
        partnerIds.map((partnerId) => ({
            partner_id: partnerId,
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    const followersDeferred = Promise.withResolvers();
    onRpc("/mail/thread/followers", async () => {
        await followersDeferred.promise;
    });
    await start();
    await openFormView("res.partner", partnerIds[0]);
    freezeTime();
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await advanceTime(FOLLOWERS_OPEN_MAX_WAIT - 1);
    await waitForNone(".o-mail-Followers-dropdown");
    await advanceTime(1);
    await waitFor(".o-mail-FollowerList-list :text('Loading...'):count(1)");
    await waitFor(".o-mail-Followers-dropdown button[title='Follow']:count(1)");
    await waitFor(".o-mail-Followers-dropdown button[title='Add Followers']:count(1)");
    await waitFor(
        ".o-mail-Followers-dropdown input[placeholder='Search by name or email']:focus:count(1)"
    );
    await waitForNone(".o-mail-Follower");
    await waitForNone(".o-mail-Followers-dropdown :text('No Followers')");
    unfreezeTime();
    followersDeferred.resolve();
    await waitFor(".o-mail-Follower:count(20)");
    await waitForNone(".o-mail-FollowerList-list :text('Loading...')");
});

test("show an error dialog when loading followers fails after the dropdown opens", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Armstrong" });
    const followersDeferred = Promise.withResolvers();
    onRpc("/mail/thread/followers", async () => {
        await followersDeferred.promise;
        throw new Error("Followers could not be loaded");
    });
    await start();
    await openFormView("res.partner", partnerId);
    freezeTime();
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await advanceTime(FOLLOWERS_OPEN_MAX_WAIT);
    await waitFor(".o-mail-FollowerList-list :text('Loading...'):count(1)");
    unfreezeTime();
    expect.errors(1);
    followersDeferred.resolve();
    await waitFor(".o_error_dialog:count(1)");
    await waitForNone(".o-mail-FollowerList-list :text('Loading...')");
    expect.verifyErrors([/Followers could not be loaded/]);
});

test('click on "add followers" button', async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2, partnerId_3] = pyEnv["res.partner"].create([
        { name: "Partner1" },
        { name: "François Perusse" },
        { name: "Partner3" },
    ]);
    pyEnv["mail.followers"].create({
        partner_id: partnerId_2,
        email: "bla@bla.bla",
        is_active: true,
        res_id: partnerId_1,
        res_model: "res.partner",
    });
    mockService("action", {
        doAction(action, options) {
            if (action?.res_model !== "mail.followers.edit") {
                return super.doAction(...arguments);
            }
            expect.step("action:open_view");
            expect(action.context.default_res_model).toBe("res.partner");
            expect(action.context.default_res_ids).toEqual([partnerId_1]);
            expect(action.res_model).toBe("mail.followers.edit");
            expect(action.type).toBe("ir.actions.act_window");
            pyEnv["mail.followers"].create({
                partner_id: partnerId_3,
                email: "bla@bla.bla",
                is_active: true,
                name: "Wololo",
                res_id: partnerId_1,
                res_model: "res.partner",
            });
            options.onClose();
        },
    });
    await start();
    await openFormView("res.partner", partnerId_1);
    await waitFor(".o-mail-Followers:count(1)");
    await waitFor(".o-mail-Followers-counter:text('1'):count(1)");
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Followers-dropdown:count(1)");
    await contains("button[title='Add Followers']:text('Add'):count(1)").click();
    await waitForNone(".o-mail-Followers-dropdown");
    await expect.waitForSteps(["action:open_view"]);
    await waitFor(".o-mail-Followers-counter:text('2'):count(1)");
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(2)");
    await waitFor(".o-mail-Follower:eq(0):text('François Perusse'):count(1)");
    await waitFor(".o-mail-Follower:eq(1):text('Partner3'):count(1)");
});

test("click on remove follower", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Partner1" },
        { name: "Partner2" },
    ]);
    pyEnv["mail.followers"].create({
        partner_id: partnerId_2,
        email: "bla@bla.bla",
        is_active: true,
        name: "Wololo",
        res_id: partnerId_1,
        res_model: "res.partner",
    });
    await start();
    await openFormView("res.partner", partnerId_1);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(1)");
    await contains("[title='Remove this follower']:count(1)", { visible: false }).click();
    await waitForNone(".o-mail-Follower");
    await waitFor(".o-mail-Followers-dropdown:count(1)");
});

test("followers update when navigating and creating records with hotkeys", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2, partnerId_3, partnerId_4] = pyEnv["res.partner"].create([
        { name: "Partner1" },
        { name: "Partner2" },
        { name: "Alice" },
        { name: "Bob" },
    ]);
    pyEnv["mail.followers"].create([
        {
            partner_id: partnerId_3,
            res_id: partnerId_1,
            res_model: "res.partner",
        },
        {
            partner_id: partnerId_4,
            res_id: partnerId_2,
            res_model: "res.partner",
        },
    ]);
    onRpc("/mail/thread/followers", async (request) => {
        const { params } = await request.json();
        expect.step(params.thread_id);
    });
    await start();
    await openFormView("res.partner", partnerId_1, { resIds: [partnerId_1, partnerId_2] });
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Follower:text('Alice'):count(1)");
    await press(["alt", "n"]);
    await waitFor(".o_pager:text(2 / 2):count(1)");
    // The hotkey clicks the pager button outside the dropdown, which closes it.
    await waitForNone(".o-mail-Followers-dropdown");
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Follower:text('Bob'):count(1)");
    await waitForNone(".o-mail-Follower:text('Alice')");
    await press(["alt", "c"]);
    await waitFor(".o-mail-Message-body:text('Creating a new record...'):count(1)");
    await waitFor(".o-mail-Followers-button:disabled:count(1)");
    await waitForNone(".o-mail-Followers-dropdown");
    await waitForNone(".o-mail-Follower");
    expect.verifySteps([partnerId_1, partnerId_2]);
});

test("Load 20 followers at once", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(
        range(60).map((i) => ({ display_name: `Partner${i}`, name: `Partner${i}` }))
    );
    pyEnv["mail.followers"].create(
        range(60).map((i) => ({
            is_active: true,
            partner_id: i === 0 ? serverState.partnerId : partnerIds[i],
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    await start();
    await openFormView("res.partner", partnerIds[0]);
    await contains("button[title='Show Followers']:text('60'):enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    await waitFor(".o-mail-Followers-dropdown:has(:text('Load more')):count(1)");
    await scroll(".o-mail-FollowerList-list", "bottom");
    await waitFor(".o-mail-Follower:count(40)");
    await tick(); // give enough time for the useVisible hook to register load more as hidden
    await scroll(".o-mail-FollowerList-list", "bottom");
    await waitFor(".o-mail-Follower:count(59)");
    await waitForNone(".o-mail-Followers-dropdown:has(:text('Load more'))");
});

test("ArrowDown past Load more focuses the first new follower", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(range(45).map((i) => ({ name: `Partner${i}` })));
    pyEnv["mail.followers"].create(
        partnerIds.map((partnerId) => ({
            partner_id: partnerId,
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    const nextPage = Promise.withResolvers();
    onRpc("/mail/thread/followers", async (request) => {
        const { params } = await request.json();
        if (params.exclude_ids?.length === LOAD_MORE_LIMIT) {
            expect.step("load next page");
            await nextPage.promise;
        }
    });
    await start();
    await openFormView("res.partner", partnerIds[0]);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    await contains(".o-mail-Follower:eq(19) .o-mail-Follower-details").focus();
    await contains(".o-mail-Follower:eq(19) [title='Remove this follower']").press("ArrowDown");
    await waitFor(".o-mail-Followers-dropdown button:text('Load more'):focus:count(1)");
    await expect.waitForSteps(["load next page"]);
    nextPage.resolve();
    await waitFor(".o-mail-Follower:count(40)");
    // Replacing the keyed Load more button transfers focus to its former position.
    await waitFor(".o-mail-Follower:eq(20) .o-mail-Follower-details:focus:count(1)");
});

test("Load more does not skip a follower when a loaded one is removed elsewhere", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(range(21).map((i) => ({ name: `Partner${i}` })));
    const followerIds = pyEnv["mail.followers"].create(
        partnerIds.map((partnerId) => ({
            partner_id: partnerId,
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    await start();
    await openFormView("res.partner", partnerIds[0]);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    // Another user removes a loaded follower.
    pyEnv["mail.followers"].unlink([followerIds[0]]);
    await contains(".o-mail-Followers-dropdown button:text('Load more')").click();
    await waitFor(".o-mail-Follower:count(21)");
    await waitForNone(".o-mail-Followers-dropdown button:text('Load more')");
});

test("Search followers list by name or email", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(
        range(21).map((i) => ({ email: `partner${i}@example.com`, name: `Partner${i}` }))
    );
    pyEnv["mail.followers"].create(
        partnerIds.map((partnerId) => ({
            partner_id: partnerId,
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    await start();
    await openFormView("res.partner", partnerIds[0]);
    // Search is visible when the thread has otherFollowersCount > 20 followers.
    await contains("button[title='Show Followers']:text('21'):enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    await waitFor("input[placeholder='Search by name or email']:focus:count(1)");
    await insertText("input[placeholder='Search by name or email']", "Partner9");
    await waitFor(".o-mail-Follower:has(:text('Partner9')):count(1)");
    await contains("[title='Clear']:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    await insertText("input[placeholder='Search by name or email']", "partner9@example.com");
    await waitFor(".o-mail-Follower:has(:text('Partner9')):count(1)");
    await contains("[title='Clear']:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    await insertText("input[placeholder='Search by name or email']", "Armstrong");
    await waitFor(".o-mail-FollowerList-list :text('No Matching Followers'):count(1)");
    await contains("[title='Clear']:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    // Search is hidden when the thread has otherFollowersCount <= 20 followers.
    await contains(
        ".o-mail-Follower:has(:text('Partner0')) [title='Remove this follower']:count(1)",
        { visible: false }
    ).click();
    await waitFor("button[title='Show Followers']:text('20'):enabled:count(1)");
    await waitFor(".o-mail-Follower:count(19)");
    await waitForNone("input[placeholder='Search by name or email']");
});

test("Followers list scrolls to top when searching or clearing search", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(range(21).map((i) => ({ name: `Partner${i}` })));
    pyEnv["mail.followers"].create(
        partnerIds.map((partnerId) => ({
            partner_id: partnerId,
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    await start();
    await openFormView("res.partner", partnerIds[0]);
    await contains("button[title='Show Followers']:text('21'):enabled:count(1)").click();
    await waitFor(".o-mail-Follower:count(20)");
    // Keep the same matching followers so the scroll reset does not depend on a shorter list.
    await scroll(".o-mail-FollowerList-list", 150);
    await mailContains(".o-mail-FollowerList-list", { scroll: 150 });
    await insertText("input[placeholder='Search by name or email']", "Partner");
    await mailContains(".o-mail-FollowerList-list", { scroll: 0 });
    await scroll(".o-mail-FollowerList-list", 150);
    await mailContains(".o-mail-FollowerList-list", { scroll: 150 });
    // Clear is reachable by keyboard, and activating it restores focus to the search input.
    await press("ArrowDown");
    await waitFor("[title='Clear']:focus:count(1)");
    await press("Enter");
    await waitFor("input[placeholder='Search by name or email']:focus:count(1)");
    await mailContains(".o-mail-FollowerList-list", { scroll: 0 });
});

test("Load 100 recipients at once", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create(
        range(210).map((i) => ({
            display_name: `Partner${i}`,
            name: `Partner${i}`,
            email: `partner${i}@example.com`,
        }))
    );
    pyEnv["mail.followers"].create(
        range(210).map((i) => ({
            is_active: true,
            partner_id: i === 0 ? serverState.partnerId : partnerIds[i],
            res_id: partnerIds[0],
            res_model: "res.partner",
        }))
    );
    await start();
    await openFormView("res.partner", partnerIds[0]);
    await waitFor("button[title='Show Followers']:text('210'):count(1)");
});

test('Show "Add follower" and subtypes edition/removal buttons on all followers if user has write access', async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Partner1" },
        { name: "Partner2" },
    ]);
    pyEnv["mail.followers"].create([
        {
            is_active: true,
            partner_id: serverState.partnerId,
            res_id: partnerId_1,
            res_model: "res.partner",
        },
        {
            is_active: true,
            partner_id: partnerId_2,
            res_id: partnerId_1,
            res_model: "res.partner",
        },
    ]);
    await start();
    await openFormView("res.partner", partnerId_1);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor("button[title='Add Followers']:text('Add'):count(1)");
    await mailContains(":nth-child(1 of .o-mail-Follower)", {
        contains: [["[title='Edit Notification Preferences']"], ["[title='Remove this follower']"]],
    });
});

test('Show "No Followers" if there are no followers and user does not have write access', async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ hasWriteAccess: false });
    await start();
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(".o-mail-FollowerList-list :text('No Followers'):count(1)");
});
