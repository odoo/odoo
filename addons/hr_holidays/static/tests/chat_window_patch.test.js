import { describe, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { Command, defineModels, serverState } from "@web/../tests/web_test_helpers";
import { serializeDateTime } from "@web/core/l10n/dates";
import { click, openMessagingMenu, start, startServer } from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";
import { calendarModels } from "@calendar/../tests/calendar_test_helpers";
import { hrHolidaysModels } from "@hr_holidays/../tests/hr_holidays_test_helpers";

describe.current.tags("desktop");
// Calendar and hr_holidays both mock res.partner, and a test can only use one of the two.
// Use calendar's: it is the one that sends the partner's meetings.
defineModels({ ...calendarModels, ...hrHolidaysModels, ResPartner: calendarModels.ResPartner });

const { DateTime } = luxon;

test("shows 'Back on' in chat window header of dm chat", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    const employee = pyEnv["hr.employee"].create({
        user_id: userId,
        leave_date_to: DateTime.now().plus({ days: 3 }).toISODate(),
    });
    pyEnv["res.users"].write([userId], {
        employee_ids: [Command.link(employee)],
    });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openMessagingMenu();
    await click(".o-mail-NotificationItem");
    await waitFor(
        ".o-mail-ChatWindow-header .o-mail-ChatWindow-statusSubtitle:text('Back on Apr 11'):count(1)"
    );
});

test("shows both 'Back on' and the status message in chat window header", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({
        im_status: "online",
        partner_id: partnerId,
        status_message: "Ask Mitchell meanwhile",
    });
    const employee = pyEnv["hr.employee"].create({
        user_id: userId,
        leave_date_to: DateTime.now().plus({ days: 3 }).toISODate(),
    });
    pyEnv["res.users"].write([userId], {
        employee_ids: [Command.link(employee)],
    });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openMessagingMenu();
    await click(".o-mail-NotificationItem");
    await waitFor(
        ".o-mail-ChatWindow-header .o-mail-ChatWindow-statusSubtitle:text('Back on Apr 11 · Ask Mitchell meanwhile'):count(1)"
    );
    await waitFor(
        ".o-mail-ChatWindow-statusSubtitle .text-warning:text('Back on Apr 11') +.text-muted:text('Ask Mitchell meanwhile')"
    );
});

test("'in a meeting' status takes precedence over 'Back on' in chat window header", async () => {
    mockDate("2025-04-08 12:00:00");
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const userId = pyEnv["res.users"].create({ partner_id: partnerId, im_status: "online" });
    const employee = pyEnv["hr.employee"].create({
        user_id: userId,
        leave_date_to: DateTime.now().plus({ days: 3 }).toISODate(),
    });
    pyEnv["res.users"].write([userId], {
        employee_ids: [Command.link(employee)],
    });
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openMessagingMenu();
    await click(".o-mail-NotificationItem");
    await waitFor(".o-mail-ChatWindow-statusSubtitle:text('Back on Apr 11')");
    // Simulate the server sending that the partner is in a meeting
    const meetingUntil = DateTime.now().plus({ hours: 1 });
    const eventId = pyEnv["calendar.event"].create({
        start: serializeDateTime(DateTime.now()),
        stop: serializeDateTime(meetingUntil),
        show_as: "busy",
    });
    pyEnv["calendar.attendee"].create({
        event_id: eventId,
        partner_id: partnerId,
        state: "accepted",
    });
    const [selfPartner] = pyEnv["res.partner"].read(serverState.partnerId);
    pyEnv["bus.bus"]._sendone(
        selfPartner,
        "mail.record/insert",
        new Store().add(pyEnv["res.partner"].browse(partnerId), "_store_partner_fields").as_dict()
    );
    const time = meetingUntil.toLocaleString(DateTime.TIME_SIMPLE);
    // the whole subtitle is the 'in a meeting' status: 'Back on' is hidden
    await waitFor(`.o-mail-ChatWindow-statusSubtitle:text('In a meeting until ${time}')`);
});
