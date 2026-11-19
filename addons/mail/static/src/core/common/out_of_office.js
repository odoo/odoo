import { toLocaleDateString } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";

const { DateTime } = luxon;

/**
 * @typedef {Object} OutOfOfficePeriod
 * @property {import("luxon").DateTime} [start] none when the period is in progress
 * @property {import("luxon").DateTime} [back] none when the return is unknown
 * @property {boolean} [backInAfternoon] no return time to show
 * @property {boolean} [wholeDay] no start time to show: it starts with a whole day off
 */

/**
 * When the user is back from the period in progress that ends last, else when the next period
 * starts; empty when there is none.
 *
 * @param {OutOfOfficePeriod[]} periods
 * @param {import("luxon").DateTime} today start of the current day
 */
export function formatOutOfOffice(periods, today) {
    const now = DateTime.now();
    const current = periods.filter((p) => !p.wholeDay && (!p.start || p.start <= now));
    if (current.length) {
        const period =
            current.find((p) => !p.back) ?? current.reduce((a, b) => (b.back > a.back ? b : a));
        if (!period.back) {
            return _t("Out of office");
        }
        if (!period.back.hasSame(today, "day")) {
            return _t("Back on %(date)s", { date: toLocaleDateString(period.back) });
        }
        if (period.backInAfternoon) {
            return _t("Back in the afternoon");
        }
        return _t("Back at %(time)s", {
            time: period.back.toLocaleString(DateTime.TIME_SIMPLE, { locale: user.lang }),
        });
    }
    if (!periods.length) {
        return "";
    }
    const period = periods.reduce((a, b) => (b.start < a.start ? b : a));
    const days = Math.round(period.start.startOf("day").diff(today, "days").days);
    const weekday = period.start.toLocaleString({ weekday: "long" }, { locale: user.lang });
    if (period.wholeDay) {
        if (days <= 0) {
            return _t("Out of office today");
        }
        if (days === 1) {
            return _t("Out of office tomorrow");
        }
        return _t("Out of office on %(weekday)s", { weekday });
    }
    const time = period.start.toLocaleString(DateTime.TIME_SIMPLE, { locale: user.lang });
    if (days <= 0) {
        return _t("Out of office from %(time)s", { time });
    }
    if (days === 1) {
        return _t("Out of office tomorrow from %(time)s", { time });
    }
    return _t("Out of office on %(weekday)s from %(time)s", { weekday, time });
}
