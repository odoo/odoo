import {
    click,
    defineMailModels,
    openDiscuss,
    openListView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";

import { describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { hover, queryAll, queryOne } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";

describe.current.tags("desktop");
defineMailModels();

test("Author names are colored according to the author's role.", async () => {
    const pyEnv = await startServer();
    /**
     * Create multiple roles to assert precedence rules.
     * The color of the author name is the color of the user's role that:
     * 1. has a color
     * 2. has the lowest sequence
     * 3. has the lowest id
     */
    const [roleId1, roleId2, roleId3, roleId4] = pyEnv["res.role"].create([
        { name: "no color", color: undefined, sequence: 1 },
        { name: "green", color: "008000", sequence: 1000 },
        { name: "red", color: "FF0000", sequence: 10 },
        { name: "blue", color: "0000FF", sequence: 10 },
    ]);
    const partnerId = pyEnv["res.partner"].create({ name: "COLOR ME" });
    pyEnv["res.users"].create([
        // Link several users to the author to test that the role is resolved from all associated users.
        { name: "Michel", role_ids: [roleId1, roleId2], partner_id: partnerId },
        { name: "michel93", role_ids: [roleId4, roleId3], partner_id: partnerId },
    ]);
    const channelId = pyEnv["discuss.channel"].create({ name: "some-channel" });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        res_id: channelId,
        model: "discuss.channel",
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message-author :text(COLOR ME)");
    const authorNameEl = queryOne(".o-mail-Message-author :text(COLOR ME)");
    expect(getComputedStyle(authorNameEl).color).toBe("rgb(255, 0, 0)");
});

test("RoleColorBadge previews the role's assigned color.", async () => {
    const pyEnv = await startServer();
    pyEnv["res.role"].create({ color: "008000" });
    await start();
    await openListView("res.role", {
        arch: `<list><field name="color" widget="mail_role_color_badge"/></list>`,
    });
    await waitFor(".o_field_mail_role_color_badge button");
    const buttonEl = queryOne(".o_field_mail_role_color_badge button");
    expect(getComputedStyle(buttonEl).backgroundColor).toBe("rgb(0, 128, 0)");
});

test("Selecting a color from the RoleColorBadge picker updates the role's color.", async () => {
    const targetColor = "#FF00FF";
    const pyEnv = await startServer();
    pyEnv["res.role"].create({});
    await start();
    await openListView("res.role", {
        arch: `<list><field name="color" widget="mail_role_color_badge"/></list>`,
    });
    await click(".o_field_mail_role_color_badge button");
    await click(`.o_color_picker_button[data-color="${targetColor}"]`);
    await waitFor(`.o_field_mail_role_color_badge button[data-color="${targetColor}"]`);
});

test("Reopening the RoleColorBadge picker shows the newly selected color.", async () => {
    const pyEnv = await startServer();
    pyEnv["res.role"].create({ color: "FF0000" });
    await start();
    await openListView("res.role", {
        arch: `<list><field name="color" widget="mail_role_color_badge"/></list>`,
    });
    await click(".o_field_mail_role_color_badge button");
    await waitFor(`.o_color_picker_button.selected[data-color="#FF0000"]`);
    await click(`.o_color_picker_button[data-color="#FF00FF"]`);
    await waitFor(`.o_field_mail_role_color_badge button[data-color="#FF00FF"]`);
    await click(".o_field_mail_role_color_badge button");
    await waitFor(`.o_color_picker_button.selected[data-color="#FF00FF"]`);
    await waitForNone(`.o_color_picker_button.selected[data-color="#FF0000"]`);
});

test("RoleColorBadge picker previews the current user's name in the color under the pointer.", async () => {
    const pyEnv = await startServer();
    pyEnv["res.role"].create({ color: "FF0000" });
    await start();
    await openListView("res.role", {
        arch: `<list><field name="color" widget="mail_role_color_badge"/></list>`,
    });
    await click(".o_field_mail_role_color_badge button");
    const getAuthorEls = async () => {
        await waitFor(".o-mail-RoleColorPreview-message:not(.invisible):count(2)");
        const authorEls = [
            ...queryAll(".o-mail-RoleColorPreview-message .o-mail-Message-author"),
            ...queryAll(".o-mail-RoleColorPreview-message:iframe .o-mail-Message-author"),
        ];
        expect(authorEls).toHaveLength(2); // light and dark themes
        return authorEls;
    };
    const expectAuthorColor = async (color) => {
        for (const authorEl of await getAuthorEls()) {
            expect(getComputedStyle(authorEl).color).toBe(color);
            expect(getComputedStyle(authorEl).opacity).toBe("1");
        }
    };
    await expectAuthorColor("rgb(255, 0, 0)");
    await hover(`.o_color_picker_button[data-color="#0000FF"]`);
    await animationFrame();
    await expectAuthorColor("rgb(0, 0, 255)");
    await hover(".o_color_picker_reset");
    await animationFrame();
    for (const authorEl of await getAuthorEls()) {
        expect(authorEl.style.color).toBe(""); // no role color
    }
    await hover(".o-mail-RoleColorPicker .solid-tab"); // no color under the pointer
    await animationFrame();
    await expectAuthorColor("rgb(255, 0, 0)");
    await click(`.o_color_picker_button[data-color="#FF00FF"]`);
    await waitFor(`.o_field_mail_role_color_badge button[data-color="#FF00FF"]`);
    await click(".o_field_mail_role_color_badge button");
    await expectAuthorColor("rgb(255, 0, 255)");
});

test("RoleColorBadge is disabled if the user can't write to the record.", async () => {
    const pyEnv = await startServer();
    pyEnv["res.role"].create({});
    await start();
    await openListView("res.role", {
        // readonly="True" to simulate insufficient access rights
        arch: `<list><field name="color" widget="mail_role_color_badge" readonly="True"/></list>`,
    });
    await waitFor(".o_field_mail_role_color_badge button:disabled");
});
