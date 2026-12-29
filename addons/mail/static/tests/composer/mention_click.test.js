import {
    defineMailModels,
    focus,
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

import { describe, test } from "@odoo/hoot";
import { press, waitFor, waitForNone } from "@odoo/hoot-dom";

import { Command, contains, serverState } from "@web/../tests/web_test_helpers";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

async function setupRole() {
    const pyEnv = await startServer();
    const roleId = pyEnv["res.role"].create({ name: "rd-Discuss" });
    const partnerIds = pyEnv["res.partner"].create([{ name: "Zoe" }, { name: "Alice" }]);
    pyEnv["res.users"].create(partnerIds.map((partner_id) => ({ partner_id, role_ids: [roleId] })));
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "General",
    });
    return { channelId, pyEnv, roleId };
}

test("clicking a mention in the draft opens the partner's avatar card or the role's members", async () => {
    await setupRole();
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains("button:text('Log note'):enabled:count(1)").click();
    await insertTextInComposer(".o-mail-Composer", "@Zoe");
    await contains(".o-mail-Composer-suggestion strong:text('Zoe')").click();
    await insertTextInComposer(".o-mail-Composer", "@discuss");
    await contains(".o-mail-Composer-suggestion:contains('rd-Discuss')").click();
    await contains(".o-mail-Composer-html a.o_mail_redirect:text('@Zoe')").click();
    await waitFor(".o_avatar_card:contains('Zoe'):count(1)");
    await contains(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')").click();
    await waitForNone(".o_avatar_card");
    await waitFor(".o-mail-RoleCard-name:text('rd-Discuss')");
    await waitFor(".o-mail-RoleCard-member:first:text('Alice')");
    await waitFor(".o-mail-RoleCard-member:last:text('Zoe')");
});

test("clicking a role mention in an activity note shows its members", async () => {
    const { pyEnv, roleId } = await setupRole();
    pyEnv["mail.activity"].create({
        note: `<p><a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a></p>`,
        res_id: serverState.partnerId,
        res_model: "res.partner",
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Activity-note a.o-discuss-mention:text('@rd-Discuss')").click();
    await waitFor(".o-mail-RoleCard-member:count(2)");
});

test("escape closes the mention preview but not the chat window", async () => {
    const { channelId } = await setupRole();
    setupChatHub({ opened: [channelId] });
    await start();
    await waitFor(".o-mail-ChatWindow");
    await focus(".o-mail-ChatWindow .o-mail-Composer-html");
    await insertTextInComposer(".o-mail-Composer", "@discuss");
    await contains(".o-mail-Composer-suggestion:count(1)").click();
    await containsTextInComposer(".o-mail-Composer", "\uFEFF@rd-Discuss\uFEFF\u00a0");
    await contains(".o-mail-Composer-html a.o-discuss-mention:text('@rd-Discuss')").click();
    await waitFor(".o-mail-RoleCard-member:count(2)");
    await press("Escape");
    await waitForNone(".o-mail-RoleCard");
    await waitFor(".o-mail-ChatWindow .o-mail-Composer-html:count(1)");
});

test("closing the mention preview gives the focus back to the draft", async () => {
    await setupRole();
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains("button:text('Log note'):enabled:count(1)").click();
    await insertTextInComposer(".o-mail-Composer", "@Zoe");
    await contains(".o-mail-Composer-suggestion strong:text('Zoe')").click();
    await contains(".o-mail-Composer-html a.o_mail_redirect:text('@Zoe')").click();
    await waitFor(".o_avatar_card");
    await press("Escape");
    await waitForNone(".o_avatar_card");
    await waitFor(".o-mail-Composer-html:focus");
});

test("a deleted role, or one whose members are all archived, warns instead of showing its card", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    pyEnv["res.users"].write(pyEnv["res.users"].search([["role_ids", "in", [roleId]]]), {
        active: false,
    });
    const deletedRoleId = pyEnv["res.role"].create({ name: "rd-Deleted" });
    pyEnv["res.role"].unlink([deletedRoleId]);
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p><a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a> <a class="o-discuss-mention" data-oe-id="${deletedRoleId}" data-oe-model="res.role">@rd-Deleted</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message a.o-discuss-mention:text('@rd-Discuss')").click();
    await waitFor(`.o_notification:text('The role "rd-Discuss" has no members.')`);
    await contains(".o-mail-Message a.o-discuss-mention:text('@rd-Deleted')").click();
    await waitFor(`.o_notification:text('The role "rd-Deleted" no longer exists.')`);
    await waitForNone(".o-mail-RoleCard");
});

test("the role card loads its members by batch, on scroll or click", async () => {
    const { channelId, pyEnv, roleId } = await setupRole();
    const partnerIds = pyEnv["res.partner"].create(range(43).map((i) => ({ name: `Member${i}` })));
    pyEnv["res.users"].create(partnerIds.map((partner_id) => ({ partner_id, role_ids: [roleId] })));
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: `<p><a class="o-discuss-mention" data-oe-id="${roleId}" data-oe-model="res.role">@rd-Discuss</a></p>`,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message a.o-discuss-mention:text('@rd-Discuss')").click();
    await waitFor(".o-mail-RoleCard-member:count(20)");
    await scroll(".o-mail-RoleCard-list", "bottom");
    await waitFor(".o-mail-RoleCard-member:count(40)");
    await contains(".o-mail-RoleCard-loadMore:text('Load more')").click();
    await waitFor(".o-mail-RoleCard-member:count(45)");
    await waitForNone(".o-mail-RoleCard-loadMore");
});
