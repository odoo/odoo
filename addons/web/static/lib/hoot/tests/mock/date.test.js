/** @odoo-module */

import { advanceTime, describe, expect, freezeTime, mockDate, test } from "@odoo/hoot";
import { parseUrl } from "../local_helpers";

/**
 * Mocked dates are given in UTC, while hours are read in the time zone of the browser.
 *
 * @param {Date} date
 * @param {number} hours
 */
function utcToLocalHours(date, hours) {
    const utcTimestamp = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate(), hours);
    return new Date(utcTimestamp).getHours();
}

describe(parseUrl(import.meta.url), () => {
    test("mock date constructor with no arguments", async () => {
        const date = new Date();
        expect(date.getFullYear()).toBe(2019);
        expect(date.getMonth()).toBe(2);
        expect(date.getDate()).toBe(11);
        expect(date.getHours()).toBe(utcToLocalHours(date, 9));
        expect(date.getMinutes()).toBe(30);
        expect(date.getSeconds()).toBe(0);
        // Do not test milliseconds as they can vary
    });

    test("mock date constructor with no arguments and with time frozen", async () => {
        freezeTime();
        mockDate("2019-03-11 10:30:28.030"); // add milliseconds to mock date

        const date = new Date();
        expect(date.getFullYear()).toBe(2019);
        expect(date.getMonth()).toBe(2);
        expect(date.getDate()).toBe(11);
        expect(date.getHours()).toBe(utcToLocalHours(date, 10));
        expect(date.getMinutes()).toBe(30);
        expect(date.getSeconds()).toBe(28);
        expect(date.getMilliseconds()).toBe(30);
    });

    test("mock date constructor with a single timestamp argument", async () => {
        const date = new Date(/* 2026-07-09 10:55:00 UTC */ 1783594500000);
        expect(date.getFullYear()).toBe(2026);
        expect(date.getMonth()).toBe(6);
        expect(date.getDate()).toBe(9);
        expect(date.getHours()).toBe(utcToLocalHours(date, 10));
        expect(date.getMinutes()).toBe(55);
        expect(date.getSeconds()).toBe(0);
        expect(date.getMilliseconds()).toBe(0);
    });

    test("mock date constructor with date argument", async () => {
        const date = new Date(2026, 6, 9);
        expect(date.getFullYear()).toBe(2026);
        expect(date.getMonth()).toBe(6);
        expect(date.getDate()).toBe(9);
        expect(date.getHours()).toBe(utcToLocalHours(date, 9));
        expect(date.getMinutes()).toBe(30);
        expect(date.getSeconds()).toBe(0);
    });

    test("mock date constructor with hour argument", async () => {
        freezeTime();

        const date = new Date(2026, 6, 9, 12);
        expect(date.getFullYear()).toBe(2026);
        expect(date.getMonth()).toBe(6);
        expect(date.getDate()).toBe(9);
        expect(date.getHours()).toBe(12);
        expect(date.getMinutes()).toBe(30);
        expect(date.getSeconds()).toBe(0);

        // Add 1 hour
        await advanceTime(60 * 60 * 1000);

        expect(new Date(2026, 6, 9, 12)).toEqual(date, {
            message: "given hour shouldn't be offset",
        });
    });

    test("mock date constructor: offset does not affect given arguments", async () => {
        freezeTime();

        const dateOnly = new Date(2026, 6, 9);
        const withMinutes = new Date(2026, 6, 9, 12, 45);

        await advanceTime(2 * 60 * 60 * 1000 + 20 * 60 * 1000); // 2 hours and 20 minutes

        // Omitted arguments follow the mocked time...
        expect(new Date(2026, 6, 9) - dateOnly).toBe(2 * 60 * 60 * 1000 + 20 * 60 * 1000);

        // ... while given ones stay the same
        expect(withMinutes.getHours()).toBe(12);
        expect(withMinutes.getMinutes()).toBe(45);

        const otherWithMinutes = new Date(2026, 6, 9, 12, 45);
        expect(otherWithMinutes.getHours()).toBe(12);
        expect(otherWithMinutes.getMinutes()).toBe(45);
    });

    test("mock date constructor: offset can change the day", async () => {
        freezeTime();

        const date = new Date();
        const offset = 24 * 60 * 60 * 1000;
        await advanceTime(offset);

        expect(new Date() - date).toBe(offset);
    });

    test("mock date constructor with all arguments", async () => {
        const date = new Date(2026, 6, 9, 12, 25, 0, 420);
        expect(date.getFullYear()).toBe(2026);
        expect(date.getMonth()).toBe(6);
        expect(date.getDate()).toBe(9);
        expect(date.getHours()).toBe(12);
        expect(date.getMinutes()).toBe(25);
        expect(date.getSeconds()).toBe(0);
        expect(date.getMilliseconds()).toBe(420);

        // Add 1 hour
        await advanceTime(60 * 60 * 1000);

        expect(date).toEqual(new Date(2026, 6, 9, 12, 25, 0, 420), {
            message: "date with all 7 arguments shouldn't be offset",
        });
    });
});
