/**
 * Bikram Sambat (BS), the official calendar of Nepal.
 *
 * Mirror of tools/bikram_sambat.py, which holds the same table for the server
 * (test_js_table_matches_python checks that both stay identical).
 * Days are counted in UTC so that the browser timezone never shifts a date.
 */

// BS dates are shown in Nepali, so that they cannot be mistaken for AD dates
export const BS_MONTH_NAMES = [
    "बैशाख",
    "जेठ",
    "असार",
    "साउन",
    "भदौ",
    "असोज",
    "कार्तिक",
    "मंसिर",
    "पुस",
    "माघ",
    "फागुन",
    "चैत",
];

// Sunday first, like the Nepali week: [short, long, narrow]
export const BS_WEEKDAY_NAMES = [
    ["आइत", "आइतबार", "आ"],
    ["सोम", "सोमबार", "सो"],
    ["मंगल", "मंगलबार", "मं"],
    ["बुध", "बुधबार", "बु"],
    ["बिही", "बिहीबार", "बि"],
    ["शुक्र", "शुक्रबार", "शु"],
    ["शनि", "शनिबार", "श"],
];

const NEPALI_DIGITS = "०१२३४५६७८९";

// "2" -> "२"
function toNepaliDigit(digit) {
    return NEPALI_DIGITS[digit];
}

export function toNepaliDigits(value) {
    return String(value).replace(/\d/g, toNepaliDigit);
}

// Days in each month of each BS year
const BS_YEAR_TO_MONTHS = {
    2000: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2001: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2002: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2003: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2004: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2005: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2006: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2007: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2008: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31],
    2009: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2010: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2011: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2012: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2013: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2014: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2015: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2016: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2017: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2018: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2019: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2020: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2021: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2022: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2023: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2024: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2025: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2026: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2027: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2028: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2029: [31, 31, 32, 31, 32, 30, 30, 29, 30, 29, 30, 30],
    2030: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2031: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2032: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2033: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2034: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2035: [30, 32, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31],
    2036: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2037: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2038: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2039: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2040: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2041: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2042: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2043: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2044: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2045: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2046: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2047: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2048: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2049: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2050: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2051: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2052: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2053: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2054: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2055: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2056: [31, 31, 32, 31, 32, 30, 30, 29, 30, 29, 30, 30],
    2057: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2058: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2059: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2060: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2061: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2062: [30, 32, 31, 32, 31, 31, 29, 30, 29, 30, 29, 31],
    2063: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2064: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2065: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2066: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 29, 31],
    2067: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2068: [31, 31, 32, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2069: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2070: [31, 31, 31, 32, 31, 31, 29, 30, 30, 29, 30, 30],
    2071: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2072: [31, 32, 31, 32, 31, 30, 30, 29, 30, 29, 30, 30],
    2073: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 31],
    2074: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2075: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2076: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2077: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2078: [31, 31, 31, 32, 31, 31, 30, 29, 30, 29, 30, 30],
    2079: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2080: [31, 32, 31, 32, 31, 30, 30, 30, 29, 29, 30, 30],
    2081: [31, 32, 31, 32, 31, 30, 30, 30, 29, 30, 29, 31],
    2082: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2083: [31, 31, 32, 31, 31, 31, 30, 29, 30, 29, 30, 30],
    2084: [31, 31, 32, 31, 31, 30, 30, 30, 29, 30, 30, 30],
    2085: [31, 32, 31, 32, 30, 31, 30, 30, 29, 30, 30, 30],
    2086: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
    2087: [31, 31, 32, 31, 31, 31, 30, 29, 30, 30, 30, 30],
    2088: [30, 31, 32, 32, 30, 31, 30, 30, 29, 30, 30, 30],
    2089: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
    2090: [30, 32, 31, 32, 31, 30, 30, 30, 29, 30, 30, 30],
};

const years = Object.keys(BS_YEAR_TO_MONTHS);
const START_YEAR = Math.min(...years);
const END_YEAR = Math.max(...years);

// 1 Baisakh 2000 BS, the first day of the table
const FIRST_DAY_AD = { year: 1943, month: 4, day: 14 };

// 24 hours * 60 minutes * 60 seconds * 1000 milliseconds = 86,400,000 ms
const DAY_MS = 24 * 60 * 60 * 1000;

// Days since 1970-01-01 of an AD date, and back
function toDayNumber({ year, month, day }) {
    return Date.UTC(year, month - 1, day) / DAY_MS;
}

function fromDayNumber(dayNumber) {
    const date = new Date(dayNumber * DAY_MS);
    return { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate() };
}

function monthIndex(year, month) {
    return (year - START_YEAR) * 12 + month - 1;
}

// Day (counted from 1 Baisakh START_YEAR) on which each BS month of the table starts,
// followed by the day after the last month: [0, 30, 62, 93, ...]
const MONTH_STARTS = [0];
for (let year = START_YEAR; year <= END_YEAR; year++) {
    for (const days of BS_YEAR_TO_MONTHS[year]) {
        MONTH_STARTS.push(MONTH_STARTS.at(-1) + days);
    }
}
const FIRST_DAY_NUMBER = toDayNumber(FIRST_DAY_AD);

// Same as Python's bisect.bisect
function bisect(array, value) {
    let low = 0;
    let high = array.length;
    while (low < high) {
        const middle = (low + high) >> 1;
        if (value < array[middle]) {
            high = middle;
        } else {
            low = middle + 1;
        }
    }
    return low;
}

function bsToDayNumber({ year, month, day }) {
    if (!(START_YEAR <= year && year <= END_YEAR)) {
        throw new Error(`BS year ${year} is outside the supported range ${START_YEAR}-${END_YEAR}`);
    }
    if (!(1 <= month && month <= 12)) {
        throw new Error(`BS month must be 1-12, got ${month}`);
    }
    if (!(1 <= day && day <= daysInMonth(year, month))) {
        throw new Error(`BS day ${day} is out of range for ${year}/${month}`);
    }
    return FIRST_DAY_NUMBER + MONTH_STARTS[monthIndex(year, month)] + day - 1;
}

export function getSupportedYears() {
    return { startYear: START_YEAR, endYear: END_YEAR };
}

export function daysInMonth(year, month) {
    return BS_YEAR_TO_MONTHS[year][month - 1];
}

/**
 * @param {{ year: number, month: number, day: number }} adDate e.g. a DateTime
 * @returns {{ year: number, month: number, day: number } | null} null outside the table
 */
export function adToBs(adDate) {
    const days = toDayNumber(adDate) - FIRST_DAY_NUMBER;
    if (days < 0 || days >= MONTH_STARTS.at(-1)) {
        return null;
    }
    const index = bisect(MONTH_STARTS, days) - 1;
    return {
        year: START_YEAR + Math.floor(index / 12),
        month: (index % 12) + 1,
        day: days - MONTH_STARTS[index] + 1,
    };
}

export function bsToAd(bsDate) {
    return fromDayNumber(bsToDayNumber(bsDate));
}

// 0 = Sunday, the first day of the Nepali week
export function bsWeekday(bsDate) {
    return new Date(bsToDayNumber(bsDate) * DAY_MS).getUTCDay();
}

// Week 1 is the week (Sunday to Saturday) containing 1 Baisakh
export function bsWeekOfYear(bsDate) {
    const newYear = { year: bsDate.year, month: 1, day: 1 };
    const dayOfYear = bsToDayNumber(bsDate) - bsToDayNumber(newYear);
    return Math.floor((dayOfYear + bsWeekday(newYear)) / 7) + 1;
}

export function formatBsDate(bsDate, dateFormat) {
    const pad = (n) => String(n).padStart(2, "0");
    return dateFormat
        .replace(/y+/, toNepaliDigits(bsDate.year))
        .replace(/M+/, toNepaliDigits(pad(bsDate.month)))
        .replace(/d+/, toNepaliDigits(pad(bsDate.day)));
}
