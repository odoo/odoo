import { describe, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { Command, serverState } from "@web/../tests/web_test_helpers";
import { startServer, start, openDiscuss } from "@mail/../tests/mail_test_helpers";
import { defineHrHolidaysModels } from "@hr_holidays/../tests/hr_holidays_test_helpers";

describe.current.tags("desktop");
defineHrHolidaysModels();

const { DateTime } = luxon;

test("on leave & online", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    pyEnv["hr.employee"].create({
        leave_date_to: DateTime.now().plus({ days: 3 }).toISODate(),
        is_absent: true,
        user_id: userId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='travel'][title^='User is on leave and online ·']:count(1)"
    );
});

test("on leave & away", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "away" });
    pyEnv["hr.employee"].create({
        leave_date_to: DateTime.now().plus({ days: 3 }).toISODate(),
        is_absent: true,
        user_id: userId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='travel'][title^='User is on leave and idle ·']:count(1)"
    );
});

test("on leave & offline", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "offline" });
    pyEnv["hr.employee"].create({
        leave_date_to: DateTime.now().plus({ days: 3 }).toISODate(),
        is_absent: true,
        user_id: userId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='travel'][title^='User is on leave ·']:count(1)"
    );
});

test("on public holiday & online", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    pyEnv["hr.employee"].create({
        leave_date_to: DateTime.now().plus({ days: 1 }).toISODate(),
        is_on_public_holiday: true,
        user_id: userId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='travel'][title^='User is on leave and online ·']:count(1)"
    );
});

test("on leave with a working-time entry type & online", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    pyEnv["hr.employee"].create({ leave_date_to: "2023-01-01", is_absent: false, user_id: userId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='circle'][title='User is online']"
    );
});

test("on leave with a working-time entry type & homeworking", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    pyEnv["hr.employee"].create({
        leave_date_to: "2023-01-01",
        is_absent: false,
        work_location_type: "home",
        user_id: userId,
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='home'][title='User is at home and online']"
    );
});

async function openChatWithCallingUser(employeeValues) {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    pyEnv["hr.employee"].create({ ...employeeValues, user_id: userId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", partnerId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId,
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
}

test("on leave takes precedence over a call", async () => {
    await openChatWithCallingUser({ is_absent: true, is_off_hours: true });
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='travel'][title^='User is on leave and online']"
    );
});

test("a call takes precedence over off hours", async () => {
    await openChatWithCallingUser({ is_absent: false, is_off_hours: true });
    await waitFor(
        ".o-mail-DiscussContent-header .o-mail-ImStatus[data-icon='videocam'][title='User is on a call']"
    );
});
