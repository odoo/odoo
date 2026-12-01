import { expect, test, describe } from "@odoo/hoot";
import { click, queryAllTexts } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { TimeOffCard } from "@hr_holidays/dashboard/time_off_card";
import { defineHrHolidaysModels } from "./hr_holidays_test_helpers";

function getHourProps(floatHour) {
    return {
        name: "Extra Hours",
        data: {
            accrual_bonus: 0,
            allows_negative: false,
            closest_allocation_duration: false,
            closest_allocation_expire: false,
            closest_allocation_remaining: 0,
            employee_company: 1,
            employee_country: false,
            exceeding_duration: 0,
            holds_changes: false,
            icon: "/hr_holidays/static/src/img/icons/Compensatory_Time_Off.svg",
            leaves_approved: 0,
            leaves_requested: 0,
            leaves_taken: 0,
            max_allowed_negative: 0,
            unit_of_measure: "hour",
            total_virtual_excess: 0,
            virtual_excess_data: {},
            max_leaves: floatHour,
            remaining_leaves: floatHour,
            virtual_remaining_leaves: floatHour,
            virtual_leaves_taken: floatHour,
        },
        requires_allocation: false,
        holidayStatusId: 6,
        employeeId: null,
    };
}

defineHrHolidaysModels();

describe('Test if card of "hour" unit is well formatted in TimeOffCard', () => {
    test("Basic hour format", async () => {
        // floatHour can be between 0 and +infinity
        const floatHour = 13 + 56 / 60;
        const props = getHourProps(floatHour);
        await mountWithCleanup(TimeOffCard, { props });
        await animationFrame();
        expect("span.o_timeoff_duration span").toHaveText("13h 56m");
    });

    test("Hour with need of zero padding", async () => {
        const floatHour = 1 + 5 / 60;
        const props = getHourProps(floatHour);
        await mountWithCleanup(TimeOffCard, { props });
        await animationFrame();
        // no need for zeroes for hour since the hour can be any positive number
        expect("span.o_timeoff_duration span").toHaveText("1h 5m");
    });

    test("Hour of value 0", async () => {
        const floatHour = 0 + 0 / 60;
        const props = getHourProps(floatHour);
        await mountWithCleanup(TimeOffCard, { props });
        await animationFrame();
        expect("span.o_timeoff_duration span").toHaveText("0h");
    });
});

describe("Test if the popover of the TimeOffCard displays hours and minutes", () => {
    test("Popover amounts of 'hour' unit", async () => {
        const props = getHourProps(17 + 22 / 60);
        props.requires_allocation = true;
        Object.assign(props.data, {
            leaves_approved: 2.5,
            leaves_requested: 0,
            virtual_remaining_leaves: 14 + 52 / 60,
        });
        await mountWithCleanup(TimeOffCard, { props });
        await click(".o_timeoff_card_inner");
        await animationFrame();
        expect(queryAllTexts(".popover li > span")).toEqual(["17h 22m", "2h 30m", "0h", "14h 52m"]);
    });

    test("Popover amounts of 'day' unit", async () => {
        const props = getHourProps(1.5);
        props.requires_allocation = true;
        props.data.unit_of_measure = "day";
        props.data.leaves_approved = 0.5;
        props.data.virtual_remaining_leaves = 1;
        await mountWithCleanup(TimeOffCard, { props });
        expect("span.o_timeoff_duration span").toHaveText("1");
        await click(".o_timeoff_card_inner");
        await animationFrame();
        expect(queryAllTexts(".popover li > span")).toEqual([
            "1.5 days",
            "0.5 days",
            "0 days",
            "1 days",
        ]);
    });
});
