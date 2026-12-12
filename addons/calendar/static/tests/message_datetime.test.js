import { defineCalendarModels } from "@calendar/../tests/calendar_test_helpers";
import "@calendar/core/web/message_datetime/message_datetime_processor";
import {
    CalendarEventQuickCreateFormViewDialog,
} from "@calendar/views/calendar_form/calendar_event_quick_create";
import { click, openDiscuss, start, startServer } from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { defineParams, getService, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { formatDateTime } from "@web/core/l10n/dates";

describe.current.tags("desktop");
defineCalendarModels();

async function openMessage(body, timezone = "Europe/Brussels", { authorLoaded = false } = {}) {
    const pyEnv = await startServer();
    const authorId = pyEnv["res.partner"].create({ name: "Author", tz: timezone });
    const channelId = pyEnv["discuss.channel"].create({
        name: "Planning", channel_type: "channel",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: authorId,
        body,
        date: "2026-11-26 10:00:00",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    if (authorLoaded) {
        // as when the author was loaded as a channel member or follower
        getService("mail.store")["res.partner"].insert({ id: authorId, tz: timezone });
    }
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message");
    return getService("mail.store")["mail.message"].get({ id: messageId });
}

/** Clicks the button and checks the quick create opens with "start / stop / allday". */
async function expectEvent(expected, selector = ".o_calendar_message_datetime:eq(0)") {
    patchWithCleanup(getService("dialog"), {
        add(Component, { context }) {
            expect(Component).toBe(CalendarEventQuickCreateFormViewDialog);
            const { default_start, default_stop, default_allday } = context;
            expect.step(`${default_start} / ${default_stop} / ${default_allday}`);
        },
    });
    await click(selector);
    await expect.waitForSteps([expected]);
}

test("loaded author timezone: text is kept; tooltip and event use the reader's", async () => {
    mockDate("2026-11-26 10:00:00", "Asia/Kolkata");
    defineParams({ lang_parameters: { date_format: "%d.%m.%Y" } });
    const message = await openMessage("11.12.2026 at 9pm", "Europe/Brussels", { authorLoaded: true });
    const button = await waitFor(".o_calendar_message_datetime");
    expect(message.author_id.tz).toBe("Europe/Brussels");
    expect(String(message.body)).toBe("11.12.2026 at 9pm");
    expect(button).toHaveText("11.12.2026 at 9pm");
    const readerStart = formatDateTime(luxon.DateTime.fromISO("2026-12-11T20:00Z"));
    const readerZone = luxon.DateTime.now().zoneName;
    expect(button).toHaveAttribute(
        "title",
        `Schedule a meeting: ${readerStart} in your timezone (${readerZone})`
    );
    await expectEvent("2026-12-11 20:00:00 / 2026-12-11 23:15:00 / false");
});

for (const timezone of ["Europe/Brussels", false]) {
    test(`same or missing author timezone (${timezone}); all-day dates do not shift`, async () => {
        mockDate("2026-11-26 10:00:00", "Europe/Brussels");
        await openMessage("Friday 4pm; 2026-11-28", timezone);
        await waitFor(".o_calendar_message_datetime:count(2)");
        expect(".o_calendar_message_datetime[title='Schedule a meeting']").toHaveCount(2);
        await expectEvent("2026-11-27 15:00:00 / 2026-11-27 18:15:00 / false");
        await expectEvent("2026-11-28 / 2026-11-28 / true", ".o_calendar_message_datetime:eq(1)");
    });
}

test("formatting is kept; links, code and quotes are skipped", async () => {
    mockDate("2026-11-26 10:00:00", "Etc/UTC");
    await openMessage(
        '<b>Friday</b> 4pm <a href="/">Saturday 5pm</a>' +
        '<code>Sunday 6pm</code><blockquote>Monday 9am</blockquote>' +
        '<fieldset>Saturday</fieldset> 5pm',
        "Etc/UTC"
    );
    await waitFor(".o_calendar_message_datetime:count(4)");
    expect("b .o_calendar_message_datetime").toHaveText("Friday");
    expect(queryAllTexts(".o_calendar_message_datetime")).toEqual(["Friday", "4pm", "Saturday", "5pm"]);
    await animationFrame();
    expect(
        "a .o_calendar_message_datetime, code .o_calendar_message_datetime, blockquote .o_calendar_message_datetime"
    ).toHaveCount(0);
    await expectEvent(
        "2026-11-26 17:00:00 / 2026-11-26 20:15:00 / false", ".o_calendar_message_datetime:eq(3)"
    );
});
