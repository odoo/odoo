/** Finds dates and times in a text: "Friday 4:30 pm", "tomorrow 9am", "4-5 pm", "Nov 26-28". */

const { DateTime, Info } = luxon;

/** Between an abbreviated weekday and its time, blanks only: "Fri 5pm", not "I sat at 5pm". */
const TIGHT_SEPARATOR_REGEX = /^[.,]?\s+$/;
/** Range words: "4 to 5 pm", "14 bis 16 Uhr", "desde las 14:00 hasta las 16:00". */
const RANGE_WORDS = String.raw`to|till|until|through|bis|tot|hasta(?:\s+las)?|até`;
/** Range words also meaning "at": "de 14h à 16h", "du lundi au mercredi". */
const AT_RANGE_WORDS = String.raw`à|a(?:\s+las)?|às|au|al|alle`;
const SEPARATOR_REGEX = new RegExp(
    String.raw`^\s*[.,]?\s+(?:(?:${AT_RANGE_WORDS}|at|from|around|about|vers|um|om|on)\s+|@\s*){0,2}$`,
    "iu"
);
/** Between the first and the last day of a range: "Monday - Wednesday", "26.11. bis 28.11." */
const DAY_RANGE_REGEX = new RegExp(
    String.raw`^\.?\s*[-\u2013]\s*$|^\.?\s+(?:${RANGE_WORDS}|${AT_RANGE_WORDS})\s+$`,
    "iu"
);
/** Accents and Arabic vowel marks, often not typed: "miercoles", "غدا". */
const DIACRITICS_REGEX = /[\u0300-\u036f\u064b-\u065f]/g;
const OTHER_MERIDIEM = { am: "pm", pm: "am" };
const grammars = {};

function normalize(name) {
    return name.toLowerCase().replaceAll("\u2019", "'").replace(/\.$/, "");
}

/** Regex alternation of the names. Not `escapeRegExp`: its "\-" is invalid in a unicode regex. */
function alternation(names) {
    return Array.from(names.keys(), (name) =>
        name.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&").replaceAll("'", "['\\u2019]")
    ).join("|");
}

/** One regex for every token: a time or a range, a date, a relative day, a weekday. */
function buildGrammar(locales, dateFormat) {
    const weekdays = new Map();
    const months = new Map();
    const relativeDays = new Map();
    const meridiems = new Map([
        ["a.m.", "am"],
        ["p.m.", "pm"],
    ]);
    const add = (names, name, value) => {
        const bare = name.normalize("NFD").replace(DIACRITICS_REGEX, "").normalize("NFC");
        names.set(normalize(name), value).set(normalize(bare), value);
    };
    for (const locale of locales) {
        for (const length of ["long", "short"]) {
            // short weekdays are words too ("sat", "mer": sea in French): days only next to a time
            const short = length === "short";
            Info.weekdays(length, { locale }).forEach((name, i) => {
                if (!short || (normalize(name).length >= 3 && !weekdays.has(normalize(name)))) {
                    add(weekdays, name, { weekday: i + 1, alone: !short, short });
                }
            });
            Info.months(length, { locale }).forEach((name, i) => {
                // Short abbreviations are common words; full names can be short in CJK locales.
                if (length === "long" || normalize(name).length >= 3) {
                    add(months, name, i + 1);
                }
            });
        }
        const [am, pm] = Info.meridiems({ locale });
        meridiems.set(am.toLowerCase(), "am").set(pm.toLowerCase(), "pm");
        const relativeTimeFormat = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
        [0, 1].forEach((days) => add(relativeDays, relativeTimeFormat.format(days, "day"), days));
    }
    const [weekday, month, meridiem] = [weekdays, months, meridiems].map(alternation);
    // "16h", "16 Uhr", "16 uur" are 24-hour times
    const clock = String.raw`\s?(?:h|uhr|uur)(?![\p{L}\p{N}])`;
    // Dotted times need a clock word to distinguish them from dates and amounts.
    const minuteSeparator = String.raw`(?::|\s?h\s?|\.(?=\d{2}${clock}))`;
    const time = (n) =>
        String.raw`(?<value${n}>(?<hour${n}>\d{1,2})(?:${minuteSeparator}(?<minute${n}>\d{2}))?(?:\s?(?<meridiem${n}>${meridiem})(?![\p{L}\p{N}])|${clock})?)`;
    // a bare number is no time: it needs minutes, am/pm or a clock word
    const marked = String.raw`(?=\d{1,2}(?:${minuteSeparator}\d{2}|\s?(?:${meridiem})(?![\p{L}\p{N}])|${clock}))`;
    // the words also meaning "at" need a marked start: "de 14h à 16h", not "le 12 à 16h"
    const range = String.raw`\s?[-\u2013]\s?|\s+(?:${RANGE_WORDS})\s+|(?<=[:.h]\s?\d{2}|\p{L}\.?)\s+(?:${AT_RANGE_WORDS})\s+`;
    const lastDay = (n) =>
        String.raw`(?:\s?[-\u2013]\s?(?<lastDay${n}>\d{1,2})(?:st|nd|rd|th|er)?\.?)?`;
    const separator = dateFormat.match(/[/.-]/)?.[0] ?? "/";
    const [first, second] = /d.*M/.test(dateFormat) ? ["day", "month"] : ["month", "day"];
    const dayMonth = String.raw`(?<${first}>\d{1,2})[${separator}](?<${second}>\d{1,2})`;
    const numeric = dateFormat.startsWith("y")
        ? String.raw`(?<year>\d{4})[${separator}]${dayMonth}`
        : String.raw`${dayMonth}(?:[${separator}](?<year>\d{4}))?`;
    // the order decides between tokens starting at the same place: "4 pm November" is a time
    const tokens = [
        `(?<time>(?:${time(0)}(?:${range}))?${marked}${time(1)})|(?<namedTime>noon|midnight)`,
        String.raw`(?:(?:${weekday}),?\s+)?(?:(?<monthName1>${month})\.?\s+(?<day1>\d{1,2})(?:st|nd|rd|th)?${lastDay(1)}|(?:the\s+)?(?<day2>\d{1,2})(?:st|nd|rd|th|er)?\.?${lastDay(2)}\s+(?:\p{L}{1,2}\s+)?(?<monthName2>${month})\.?)(?:,?\s+(?<namedYear>\d{4}))?`,
        String.raw`(?<isoYear>\d{4})-(?<isoMonth>\d{2})-(?<isoDay>\d{2})`,
        numeric,
        `(?<relative>${alternation(relativeDays)})`,
        `(?<weekday>${weekday})`,
    ];
    const regex = new RegExp(
        String.raw`(?<![\p{L}\p{N}:/.])(?:${tokens.join("|")})(?![\p{L}\p{N}]|[:/.-]\d)`,
        "giu"
    );
    return { meridiems, months, relativeDays, weekdays, regex };
}

/** Unmarked hours are business hours: "4:30" is pm, "9:00" am. */
function toTime({ hour, minute, meridiem }, clock) {
    if (!meridiem && !clock && hour >= 1 && hour <= 12) {
        meridiem = hour < 7 || hour === 12 ? "pm" : "am";
    }
    if (minute > 59 || hour > (meridiem ? 12 : 23) || (meridiem && hour < 1)) {
        return null;
    }
    return { hour: meridiem ? (hour % 12) + (meridiem === "pm" ? 12 : 0) : hour, minute };
}

function parseTime(groups, { meridiems }) {
    if (groups.namedTime) {
        // midnight ends the day: "Friday midnight" is the night from Friday to Saturday
        const hour = normalize(groups.namedTime) === "noon" ? 12 : 24;
        return { start: { hour, minute: 0 } };
    }
    const readTime = (n) => ({
        hour: Number(groups[`hour${n}`]),
        minute: Number(groups[`minute${n}`] ?? 0),
        meridiem: meridiems.get(groups[`meridiem${n}`]?.toLowerCase()),
        clock: /^0|\d\s?h|uhr|uur/i.test(groups[`value${n}`]) || Number(groups[`hour${n}`]) > 12,
    });
    const from = readTime(groups.hour0 ? 0 : 1);
    const to = groups.hour0 && readTime(1);
    if (to && Boolean(from.meridiem) !== Boolean(to.meridiem)) {
        // "4-5 pm" is in the afternoon, "11-1 pm" from 11 am
        const [bare, marked] = from.meridiem ? [to, from] : [from, to];
        if (!bare.clock) {
            const [start, stop] = [from, to].map(({ hour, minute }) => (hour % 12) * 60 + minute);
            bare.meridiem = start > stop ? OTHER_MERIDIEM[marked.meridiem] : marked.meridiem;
        }
    }
    const clock = from.clock || to?.clock;
    const start = toTime(from, clock);
    const stop = to && toTime(to, clock);
    return start && stop !== null ? { start, stop } : null;
}

/** The day of a token, `alone` when it is a day even without a time. */
function parseDay(groups, { months, relativeDays, weekdays }) {
    if (groups.relative) {
        // not "morgen", "mañana" which also mean "morning"
        return { offset: relativeDays.get(normalize(groups.relative)), alone: false };
    }
    if (groups.weekday) {
        return weekdays.get(normalize(groups.weekday));
    }
    const monthName = groups.monthName1 ?? groups.monthName2;
    const date = {
        day: Number(groups.isoDay ?? groups.day ?? groups.day1 ?? groups.day2),
        month: Number(groups.isoMonth ?? groups.month ?? months.get(normalize(monthName))),
        year: Number(groups.isoYear ?? groups.year ?? groups.namedYear) || undefined,
    };
    const lastDay = groups.lastDay1 ?? groups.lastDay2;
    return { date, lastDay, alone: Boolean(date.year || !groups.day) };
}

/** Start of the day at the time (midnight without one), undefined when the date does not exist. */
function resolveStart(day, anchor, time = {}) {
    const today = anchor.startOf("day");
    if (day?.weekday) {
        const start = today.plus({ days: (day.weekday - anchor.weekday + 7) % 7 }).set(time);
        // the weekday of the anchor is next week's once its time is past
        return start > anchor ? start : start.plus({ weeks: 1 });
    }
    if (!day?.date) {
        return today.plus({ days: day?.offset ?? 0 }).set(time);
    }
    // without a year, the nearest date: "Jan 5" written on Dec 20 is next year's
    const [date] = (day.date.year ? [day.date.year] : [-1, 0, 1].map((n) => anchor.year + n))
        .map((year) => DateTime.fromObject({ ...day.date, year }, { zone: anchor.zone }))
        .filter((date) => date.isValid)
        .sort((a, b) => Math.abs(a - today) - Math.abs(b - today));
    if (day.lastDay && (day.lastDay <= date?.day || day.lastDay > date?.daysInMonth)) {
        return;
    }
    return date?.set(time);
}

/**
 * @param {string} text
 * @param {Object} options
 * @param {DateTime} options.anchor when the text was written: "Friday" is the next one after it
 * @param {string[]} options.locales locales of the names of days and months, English included
 * @param {string} options.dateFormat luxon format giving the order of numeric dates
 * @returns {{ index, length, start: DateTime, stop?: DateTime, allDay: boolean }[]} the slots
 */
export function findDatetimes(text, { anchor, locales, dateFormat }) {
    const grammar = (grammars[`${locales}|${dateFormat}`] ??= buildGrammar(locales, dateFormat));
    const tokens = [];
    for (const match of text.matchAll(grammar.regex)) {
        const { groups, index } = match;
        const time = (groups.time || groups.namedTime) && parseTime(groups, grammar);
        if (time !== null) {
            const day = time ? undefined : parseDay(groups, grammar);
            tokens.push({ index, end: index + match[0].length, time, day });
        }
    }
    const slots = [];
    for (let i = 0; i < tokens.length; i++) {
        let { index, end, day, time } = tokens[i];
        const next = tokens[i + 1];
        const gap = next && text.slice(end, next.index);
        const separator = (day ?? next?.day)?.short ? TIGHT_SEPARATOR_REGEX : SEPARATOR_REGEX;
        if (next && Boolean(time) !== Boolean(next.time) && separator.test(gap)) {
            day = day ?? next.day;
            time = time ?? next.time;
            end = next.end;
            i++;
        } else if (day && next?.time && /^[\s.,:'\u2019\p{L}@]+$/u.test(gap)) {
            i++;
            continue;
        }
        const start = resolveStart(day, anchor, time?.start);
        if (!start) {
            continue;
        }
        let stop = time?.stop && start.set(time.stop);
        if (stop && stop <= start) {
            stop = stop.plus({ days: 1 });
        }
        if (day?.lastDay) {
            const endTime = time?.stop ?? time?.start;
            stop = start.set({ month: day.date.month, day: Number(day.lastDay), ...endTime });
        }
        const previous = slots.at(-1);
        if (
            previous &&
            !previous.stop &&
            !stop &&
            previous.allDay === !time &&
            DAY_RANGE_REGEX.test(text.slice(previous.index + previous.length, index))
        ) {
            // the last day comes after the first: "Monday to Wednesday" written on Monday
            const last =
                start > previous.start ? start : resolveStart(day, previous.start, time?.start);
            if (last > previous.start) {
                Object.assign(previous, { length: end - previous.index, stop: last, alone: true });
                continue;
            }
        }
        const alone = Boolean(time) || day.alone;
        slots.push({ index, length: end - index, start, stop, allDay: !time, alone });
    }
    // a numeric date without year is a day only in a range: "11/26 - 11/28", not "24/7"
    return slots.filter((slot) => slot.alone);
}
