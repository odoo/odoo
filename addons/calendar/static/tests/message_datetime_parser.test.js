import { findDatetimes } from "@calendar/core/web/message_datetime/message_datetime_parser";
import { expect, test } from "@odoo/hoot";

const { DateTime } = luxon;
const ANCHOR = DateTime.fromISO("2026-11-26T10:00", { zone: "Europe/Brussels" });

for (const [text, expected, options] of [
    // unmarked hours are business hours
    ["4:30", "2026-11-26 16:30"],
    ["6:00", "2026-11-26 18:00"],
    ["7:00", "2026-11-26 07:00"],
    ["12:00", "2026-11-26 12:00"],
    ["04:30", "2026-11-26 04:30"],
    ["4h30", "2026-11-26 04:30"],
    ["4 Uhr", "2026-11-26 04:00"],
    ["4 uur", "2026-11-26 04:00"],
    ["4.30 Uhr", "2026-11-26 04:30"],
    ["16:30", "2026-11-26 16:30"],
    ["4am", "2026-11-26 04:00"],
    ["12am", "2026-11-26 00:00"],
    ["12pm", "2026-11-26 12:00"],
    // connectors join a day and its time; other words do not
    ["Friday 4pm", "2026-11-27 16:00"],
    ["Friday around 4:30pm", "2026-11-27 16:30"],
    ["Friday at 4:30pm", "2026-11-27 16:30"],
    ["vendredi à 16h30", "2026-11-27 16:30", { locale: "fr-FR" }],
    ["Freitag um 16:30 Uhr", "2026-11-27 16:30", { locale: "de-DE" }],
    ["vrijdag om 16:30", "2026-11-27 16:30", { locale: "nl-NL" }],
    ["viernes a las 16:30", "2026-11-27 16:30", { locale: "es-ES" }],
    ["Friday not 4pm", null],
    ["Friday and 4pm", null],
    ["Friday sometime after 4pm", null],
    ["le 12 à 16h", "16h: 2026-11-26 16:00", { locale: "fr-FR" }],
    ["de 14h à 16h", "14h à 16h: 2026-11-26 14:00 - 2026-11-26 16:00", { locale: "fr-FR" }],
    ["4 not 5pm", "5pm: 2026-11-26 17:00"],
    // ranges keep explicit clocks, inherit am/pm and end overnight
    ["4 through 5pm", "2026-11-26 16:00 - 2026-11-26 17:00"],
    ["11-1pm", "2026-11-26 11:00 - 2026-11-26 13:00"],
    ["11pm-1:00", "2026-11-26 23:00 - 2026-11-27 01:00"],
    ["4h30-5h30", "2026-11-26 04:30 - 2026-11-26 05:30"],
    ["04:30-05:30", "2026-11-26 04:30 - 2026-11-26 05:30"],
    ["4h30-5pm", "2026-11-26 04:30 - 2026-11-26 17:00"],
    ["4h30-5:30", "2026-11-26 04:30 - 2026-11-26 05:30"],
    ["16:00-1:00", "2026-11-26 16:00 - 2026-11-27 01:00"],
    ["Friday noon", "2026-11-27 12:00"],
    ["Friday midnight", "2026-11-28 00:00"],
    ["Nov 26-28", "2026-11-26 - 2026-11-28"],
    ["Nov 26-28 at 4pm", "2026-11-26 16:00 - 2026-11-28 16:00"],
    ["Nov 26-28 at 11pm-1am", "2026-11-26 23:00 - 2026-11-28 01:00"],
    ["Nov 26-28 midnight", "2026-11-27 00:00 - 2026-11-29 00:00"],
    ["Nov 26-99 at 4pm", null],
    ["Nov 26-31", null],
    ["Nov 30-31 midnight", null],
    ["Feb 27-29, 2027 at 4pm", null],
    ["Nov 26-00 at 4pm", null],
    ["Nov 26-25 at 4pm", null],
    ["11/26 - 11/28", "2026-11-26 - 2026-11-28"],
    ["Monday to Wednesday", "2026-11-30 - 2026-12-02"],
    // numeric dates follow the date format; invalid dates drop their time
    ["11.12.2026 at 9pm", "2026-12-11 21:00", { dateFormat: "dd.MM.yyyy" }],
    ["16.12.2026 at 9pm", "2026-12-16 21:00", { dateFormat: "dd.MM.yyyy" }],
    ["13.04.2027 4pm", "2027-04-13 16:00", { dateFormat: "dd.MM.yyyy" }],
    ["2027-04-13 4pm", "2027-04-13 16:00", { dateFormat: "dd.MM.yyyy" }],
    ["03/04/2027 4pm", "2027-04-03 16:00", { dateFormat: "dd/MM/yyyy" }],
    ["13/04/2027 4pm", "2027-04-13 16:00", { dateFormat: "dd/MM/yyyy" }],
    ["03-04-2027 4pm", "2027-04-03 16:00", { dateFormat: "dd-MM-yyyy" }],
    ["2027/04/03 4pm", "2027-04-03 16:00", { dateFormat: "yyyy/MM/dd" }],
    ["03/04/2027 4pm", "2027-03-04 16:00"],
    ["04/13/2027 4pm", "2027-04-13 16:00"],
    ["03/04 4pm", "2027-03-04 16:00"],
    ["02/30/2027 4pm", null],
    ["2027-02-30 9am", null],
    ["the 28th", null],
    ["24/7", null],
    // relative days follow the anchor's zone across midnight
    ["tomorrow 4pm", "2026-11-27 16:00", {
        anchor: DateTime.fromISO("2026-11-26T23:30Z").setZone("America/New_York"),
    }],
]) {
    const { locale = "en-US", dateFormat = "MM/dd/yyyy", anchor = ANCHOR } = options ?? {};
    test(`${text} (${locale}, ${dateFormat})`, () => {
        const actual = findDatetimes(text, { anchor, locales: [locale, "en"], dateFormat }).map(
            ({ index, length, start, stop, allDay }) => {
                const format = allDay ? "yyyy-MM-dd" : "yyyy-MM-dd HH:mm";
                const dates = [start, stop].filter(Boolean).map((d) => d.toFormat(format)).join(" - ");
                const slotText = text.slice(index, index + length);
                return slotText === text ? dates : `${slotText}: ${dates}`;
            }
        );
        expect(actual).toEqual(expected ? [expected] : []);
    });
}
