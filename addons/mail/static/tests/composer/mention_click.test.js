import {
    click,
    contains as mailContains,
    defineMailModels,
    focus,
    hover,
    openDiscuss,
    openFormView,
    scroll,
    setupChatHub,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import {
    containsTextInComposer,
    insertTextInComposer,
} from "@mail/../tests/mail_test_helpers_composer";
import { ROLE_MEMBERS_LIMIT } from "@mail/core/web/role_card";
import { describe, expect, test } from "@odoo/hoot";
import { press, waitFor, waitForNone } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { Command, contains, onRpc, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

async function setupRole() {
    const pyEnv = await startServer();
    const roleId = pyEnv["res.role"].create({ name: "rd-Discuss" });
    const [partnerId1, partnerId2] = pyEnv["res.partner"].create([
        { name: "Zoe" },
        { name: "Alice" },
    ]);
    pyEnv["res.users"].create([
        { partner_id: partnerId1, role_ids: [roleId] },
        { partner_id: partnerId2, role_ids: [roleId] },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        channel_type: "channel",
        name: "General",
    });
    return { channelId, pyEnv, roleId };
}

async function insertRoleMention() {
    await insertTextInComposer(".o-mail-Composer", "@discuss");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@rd-Discuss\uFEFF\u00a0");
}

test("clicking a partner mention in the draft opens its avatar card", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Test Partner" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click("button:text('Log note')");
    await insertTextInComposer(".o-mail-Composer", "@Te");
    await click(".o-mail-Composer-suggestion strong:text('Test Partner')");
    await click(".o-mail-Composer-html a.o_mail_redirect:text('@Test Partner')");
    await waitFor(".o_avatar_card:contains('Test Partner'):count(1)");
    // still on the draft of the record
    await waitFor(".o-mail-Composer-html a.o_mail_redirect:text('@Test Partner'):count(1)");
    await waitFor(".o_form_view .o-mail-Chatter:count(1)");
});

test("clicking a role mention in the draft shows its members", async () => {
    const { channelId } = await setupRole();
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (params.fetch_params.some((param) => param[0] === "/mail/role/members")) {
            expect.step("fetch members");
        }
    });
    await start();
    await openDiscuss(channelId);
    await focus(".o-mail-Composer-html");
    await insertRoleMention();
    await click(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(".o-mail-RoleCard .o-mail-RoleCard-name:text('rd-Discuss'):count(1)");
    await mailContains(".o-mail-RoleCard-member:text('Alice')", {
        before: [".o-mail-RoleCard-member:text('Zoe')"],
    });
    await expect.waitForSteps(["fetch members"]);
    // fetched again on each opening: no version tells that the members changed
    await press("Escape");
    await waitForNone(".o-mail-RoleCard");
    await click(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await expect.waitForSteps(["fetch members"]);
});

test("escape closes the mention preview but not the chat window", async () => {
    const { channelId } = await setupRole();
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow");
    await focus(".o-mail-ChatWindow .o-mail-Composer-html");
    await insertRoleMention();
    await click(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await press("Escape");
    await waitForNone(".o-mail-RoleCard");
    await animationFrame();
    await waitFor(".o-mail-ChatWindow .o-mail-Composer-html:count(1)");
});

test("escape closes the mention preview but not the message being edited", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p>Hello <a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Edit')");
    await click(".o-mail-Message .o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await press("Escape");
    await waitForNone(".o-mail-RoleCard");
    await animationFrame();
    await waitFor(".o-mail-Message .o-mail-Composer-html:count(1)");
});

test("clicking a mention of a role archived or deleted warns that it might not exist", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    const [emptyRoleId, archivedRoleId, deletedRoleId] = pyEnv["res.role"].create([
        { name: "rd-Empty" },
        { name: "rd-Archived" },
        { name: "rd-Deleted" },
    ]);
    pyEnv["res.users"].write(pyEnv["res.users"].search([["role_ids", "in", [roleId]]]), {
        role_ids: [Command.link(archivedRoleId), Command.link(deletedRoleId), Command.link(roleId)],
    });
    pyEnv["res.role"].write([archivedRoleId], { active: false });
    pyEnv["res.role"].unlink([deletedRoleId]);
    const mention = (id, name) =>
        `<a class="o-discuss-mention" data-oe-id="${id}" data-oe-model="res.role">@${name}</a>`;
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p>${mention(emptyRoleId, "rd-Empty")} ${mention(
            archivedRoleId,
            "rd-Archived"
        )} ${mention(deletedRoleId, "rd-Deleted")} ${mention(roleId, "rd-Discuss")}</p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (params.fetch_params.some((param) => param[0] === "/mail/role/members")) {
            expect.step("fetch members");
        }
    });
    await start();
    await openDiscuss(channelId);
    for (const name of ["rd-Empty", "rd-Archived", "rd-Deleted"]) {
        await click(`.o-mail-Message a.o-discuss-mention:text('@${name}')`);
        await expect.waitForSteps(["fetch members"]);
        await waitFor(
            `.o_notification:text('The role "${name}" might not exist anymore.'):count(1)`
        );
        await waitForNone(".o-mail-RoleCard");
        await click(".o_notification_close");
        await waitForNone(".o_notification");
    }
    await click(".o-mail-Message a.o-discuss-mention:text('@rd-Discuss')");
    await expect.waitForSteps(["fetch members"]);
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await animationFrame();
    await waitForNone(".o_notification");
});

test("clicking a mention again keeps its preview instead of opening another one", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    const [partnerId] = pyEnv["res.partner"].search([["name", "=", "Zoe"]]);
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p><a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zoe</a> <a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (params.fetch_params.some((param) => param[0] === "/mail/role/members")) {
            expect.step("fetch members");
        }
    });
    await start();
    await openDiscuss(channelId);
    // posted message
    for (let i = 0; i < 2; i++) {
        await click(".o-mail-Message a.o_mail_redirect:text('@Zoe')");
        await animationFrame();
        await waitFor(".o_avatar_card:count(1)");
    }
    // another mention: the open preview closes on the click away
    for (let i = 0; i < 2; i++) {
        await click(".o-mail-Message a.o-discuss-mention:text('@rd-Discuss')");
        await animationFrame();
        await waitFor(".o-mail-RoleCard-member:count(2)");
    }
    await expect.waitForSteps(["fetch members"]);
    await waitForNone(".o_avatar_card");
    await press("Escape");
    await waitForNone(".o-mail-RoleCard");
    // draft
    await focus(".o-mail-Composer-html");
    await insertRoleMention();
    for (let i = 0; i < 2; i++) {
        await click(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')");
        await animationFrame();
        await waitFor(".o-mail-RoleCard-member:count(2)");
    }
    await expect.waitForSteps(["fetch members"]);
});

test("clicking a mention in an activity note opens its preview", async () => {
    const { pyEnv, roleId } = await setupRole();
    const [partnerId] = pyEnv["res.partner"].search([["name", "=", "Zoe"]]);
    pyEnv["mail.activity"].create({
        note: `<p><a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zoe</a> <a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a></p>`,
        res_id: serverState.partnerId,
        res_model: "res.partner",
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await click(".o-mail-Activity-note a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await click(".o-mail-Activity-note a.o_mail_redirect:text('@Zoe')");
    await waitFor(".o_avatar_card:contains('Zoe'):count(1)");
    await waitForNone(".o-mail-RoleCard");
    // still on the record
    await waitFor(".o_form_view .o-mail-Chatter:count(1)");
});

test("clicking a mention in a scheduled message opens its preview", async () => {
    const { pyEnv, roleId } = await setupRole();
    const [partnerId] = pyEnv["res.partner"].search([["name", "=", "Zoe"]]);
    pyEnv["mail.scheduled.message"].create({
        body: `<p><a class="o_mail_redirect" data-oe-id="${partnerId}" data-oe-model="res.partner">@Zoe</a> <a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a></p>`,
        model: "res.partner",
        res_id: serverState.partnerId,
        scheduled_date: "2099-01-01 10:00:00",
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    for (let i = 0; i < 2; i++) {
        await click(".o-mail-Scheduled-Message a.o-discuss-mention:text('@rd-Discuss')");
        await animationFrame();
        await waitFor(".o-mail-RoleCard-member:count(2)");
    }
    await click(".o-mail-Scheduled-Message a.o_mail_redirect:text('@Zoe')");
    await waitFor(".o_avatar_card:contains('Zoe'):count(1)");
    await waitForNone(".o-mail-RoleCard");
    // still on the record
    await waitFor(".o_form_view .o-mail-Chatter:count(1)");
});

test("escape closes the role card of a posted mention but not the chat window", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p>Hello <a href="/odoo/res.role/${roleId}" class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role" target="_blank">@rd-Discuss</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await click(".o-mail-ChatWindow .o-mail-Message a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await press("Escape");
    await waitForNone(".o-mail-RoleCard");
    await animationFrame();
    await waitFor(".o-mail-ChatWindow:count(1)");
});

test("the role card loads its members by batch, on scroll or click", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    // with Alice and Zoe, a last batch one member short: no request after it
    const partnerIds = pyEnv["res.partner"].create(
        Array.from({ length: 3 * ROLE_MEMBERS_LIMIT - 3 }, (_, i) => ({
            name: `Member ${String(i).padStart(2, "0")}`,
        }))
    );
    pyEnv["res.users"].create(
        partnerIds.map((partnerId) => ({ partner_id: partnerId, role_ids: [roleId] }))
    );
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p>Hello <a href="/odoo/res.role/${roleId}" class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role" target="_blank">@rd-Discuss</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        for (const [name, args] of params.fetch_params) {
            if (name === "/mail/role/members") {
                expect.step(`limit ${args.limit}, ${args.exclude_ids?.length ?? 0} excluded`);
            }
        }
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message a.o-discuss-mention:text('@rd-Discuss')");
    await waitFor(`.o-mail-RoleCard-member:count(${ROLE_MEMBERS_LIMIT})`);
    await waitFor(".o-mail-RoleCard-member:first:text('Alice')");
    await expect.waitForSteps([`limit ${ROLE_MEMBERS_LIMIT}, 0 excluded`]);
    await scroll(".o-mail-RoleCard-list", "bottom");
    await waitFor(`.o-mail-RoleCard-member:count(${2 * ROLE_MEMBERS_LIMIT})`);
    await expect.waitForSteps([`limit ${ROLE_MEMBERS_LIMIT}, ${ROLE_MEMBERS_LIMIT} excluded`]);
    // also reachable without scrolling, e.g. with the keyboard
    await click(".o-mail-RoleCard-loadMore:text('Load more')");
    await waitFor(`.o-mail-RoleCard-member:count(${3 * ROLE_MEMBERS_LIMIT - 1})`);
    await waitFor(".o-mail-RoleCard-member:last:text('Zoe')");
    await waitForNone(".o-mail-RoleCard-loadMore");
    await expect.waitForSteps([`limit ${ROLE_MEMBERS_LIMIT}, ${2 * ROLE_MEMBERS_LIMIT} excluded`]);
    await animationFrame();
    expect.verifySteps([]);
});
