import { defineCalendarModels, togglePartnerFilter } from "@calendar/../tests/calendar_test_helpers";
import { beforeEach, expect, queryAllTexts, test } from "@odoo/hoot";
import { queryRect, waitFor, waitForNone } from "@odoo/hoot-dom";
import { animationFrame, mockDate } from "@odoo/hoot-mock";
import {
    contains,
    makeMockServer,
    MockServer,
    mountView,
    onRpc,
    preloadBundle,
    serverState,
    toggleMenuItem,
    toggleSearchBarMenu,
} from "@web/../tests/web_test_helpers";
import {
    changeScale,
    clickEvent,
    expandCalendarView,
    findDateColumn,
    findTimeGridColumn,
    findTimeRow,
    toggleFilter,
} from "@web/../tests/views/calendar/calendar_test_helpers";
import { getColor } from "@web/views/calendar/utils";
import { user } from "@web/core/user";

defineCalendarModels();
preloadBundle("web.fullcalendar_lib");

const serverData = {};

const arch = /*xml*/ `
    <calendar js_class="attendee_calendar"
        event_open_popup="1"
        date_start="start"
        date_stop="stop"
        all_day="allday"
        mode="month"
        color="partner_ids"
    >
        <field name="partner_ids" options="{'block': True, 'icon': 'group', 'icon_class': 'oi-filled'}"
            filters="1" widget="many2manyattendeeexpandable" write_model="calendar.filters"
            write_field="partner_id" filter_field="active" avatar_field="avatar_128"/>
        <field name="calendar_id" write_model="calendar.user" write_field="calendar_id" filters="1" filter_field="is_filter_checked"/>
        <field name="partner_id" string="Organizer" options="{'icon': 'person'}"/>
        <field name="user_id"/>
        <field name="start"/>
        <field name="stop"/>
        <field name="allday"/>
        <field name="res_model_name" invisible="not res_model_name"
            options="{'icon': 'link'}" widget="calendar_open_event"/>
    </calendar>
`;

async function selectTimeStart(startDateTime) {
    const [startDate, startTime] = startDateTime.split(" ");
    const startCol = findDateColumn(startDate);
    const startRow = findTimeRow(startTime);
    await scrollTo(startRow);

    const startColRect = startCol.getBoundingClientRect();
    const startRowRect = startRow.getBoundingClientRect();
    await contains(findTimeGridColumn(startDate)).click({
        position: {
            x: startColRect.x + startColRect.width / 2,
            y: startRowRect.y + 1,
        },
    });
}

beforeEach(async () => {
    mockDate("2016-12-12 08:00:00", 0);
    const { env: pyEnv } = await makeMockServer();
    user.updateUserSettings("calendar_show_activities", true); // init show activities in calendar setting
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Partner 1" },
        { name: "Partner 2" },
    ]);
    serverData.partnerId_1 = partnerId_1;
    serverData.partnerId_2 = partnerId_2;
    serverData.userId = pyEnv["res.users"].create({ name: "User 1", partner_id: partnerId_1 });
    serverData.attendeeIds = pyEnv["calendar.attendee"].create([
        { partner_id: serverState.partnerId },
        { partner_id: partnerId_1 },
        { partner_id: partnerId_2 },
    ]);
    serverData.calendarIds = pyEnv["calendar.calendar"].create([
        { name: "Primary Calendar" },
        { name: "Secondary Calendar" },
    ])
    pyEnv["calendar.user"].create([
        { calendar_id: serverData.calendarIds[0], user_id: serverState.userId, is_filter_checked: true, is_filter_active: true, is_primary: true },
        { calendar_id: serverData.calendarIds[1], user_id: serverState.userId, is_filter_checked: true, is_filter_active: true, is_primary: false },
    ])
    pyEnv["calendar.filters"].create([
        { active: true, partner_id: partnerId_1, user_id: serverState.userId },
        { active: true, partner_id: partnerId_2, user_id: serverData.userId },
    ]);
    pyEnv["calendar.event"].create([
        {
            name: "event 1",
            start: "2016-12-11 00:00:00",
            stop: "2016-12-11 01:00:00",
            attendee_ids: serverData.attendeeIds,
            partner_ids: [serverState.partnerId, partnerId_1, partnerId_2],
            calendar_id: serverData.calendarIds[0],
        },
        {
            name: "event 2",
            start: "2016-12-12 10:55:05",
            stop: "2016-12-12 14:55:05",
            attendee_ids: [serverData.attendeeIds[0], serverData.attendeeIds[1]],
            partner_ids: [serverState.partnerId, partnerId_1],
        },
        {
            name: "secondary calendar event",
            start: "2016-12-13 10:55:05",
            stop: "2016-12-13 14:55:05",
            attendee_ids: [serverData.attendeeIds[0]],
            partner_ids: [serverState.partnerId],
            calendar_id: serverData.calendarIds[1],
        }
    ]);
    // Create activities on different models
    pyEnv["mail.activity"].create([
        {
            can_write: true,
            date_deadline: "2016-12-11 00:00:00",
            state: "overdue",
            summary: "Activity 1",
            user_id: user.userId,
        },
        {
            can_write: true,
            date_deadline: "2016-12-12 10:55:05",
            state: "today",
            summary: "Activity 2",
            user_id: user.userId,
        },
        {
            // Should have a res record link
            can_write: true,
            date_deadline: "2016-12-12 10:55:05",
            res_id: partnerId_2,
            res_model: "res.partner",
            res_name: "Partner 2",
            state: "today",
            summary: "Activity 3",
            user_id: user.userId,
        },
        {
            // User id is not the current user, shouldn't appear
            can_write: true,
            date_deadline: "2016-12-12 10:55:05",
            state: "today",
            summary: "Activity 4",
            user_id: user.userId + 1,
        },
        {
            can_write: true,
            date_deadline: "2016-12-13 00:00:00",
            state: "planned",
            summary: "Activity 5",
            user_id: user.userId,
        },
        {
            // Activity done (automatically archived), shouldn't appear
            active: false,
            can_write: true,
            date_deadline: "2016-12-13 00:00:00",
            state: "done",
            summary: "Activity 6",
            user_id: user.userId,
        },
    ]);
});

test("Linked record rendering", async () => {
    const pyEnv = MockServer.current.env;
    onRpc("res.users", "has_group", () => true);
    onRpc("res.partner", "get_attendee_detail", () => []);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    const { id: modelId, display_name } = pyEnv["ir.model"].search_read(
        [["model", "=", "res.partner"]],
        ["display_name"]
    )[0];
    const eventId = pyEnv["calendar.event"].create({
        user_id: serverData.userId,
        name: "event With record",
        start: "2016-12-11 09:00:00",
        stop: "2016-12-11 10:00:00",
        attendee_ids: serverData.attendeeIds,
        partner_ids: [serverState.partnerId, serverData.partnerId_1, serverData.partnerId_2],
        res_model_id: modelId,
    });
    await mountView({ type: "calendar", resModel: "calendar.event", arch });
    expect(".o_calendar_renderer .o_calendar_current .o_calendar_fc_view").toHaveCount(1);

    await changeScale("week");
    await clickEvent(eventId);
    expect("[data-icon='link']").toHaveCount(1, { message: "A link icon should be present" });
    expect(".o_field_widget[name=res_model_name] a[href='#']").toHaveText(display_name);
});

test.tags("desktop");
test("New button is disabled until the calendar is loaded", async () => {
    const def = Promise.withResolvers();
    onRpc("calendar.filters", "init_partner_filters", () => def.promise);
    onRpc("res.users", "has_group", () => true);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    onRpc("res.partner", "get_attendee_detail", () => []);
    await mountView({ type: "calendar", resModel: "calendar.event", arch });
    expect(".o_control_panel .o_searchview").toHaveCount(1);
    expect(".o-calendar-button-new").not.toBeEnabled();

    def.resolve();
    await waitFor(".o_calendar_renderer");
    expect(".o-calendar-button-new").toBeEnabled();
});

test.tags("desktop");
test("search while the attendee filters are being initialized", async () => {
    const def = Promise.withResolvers();
    let lastDomain;
    onRpc("calendar.filters", "init_partner_filters", () => {
        expect.step("init_partner_filters");
        return def.promise;
    });
    onRpc("calendar.event", "search_read", ({ kwargs }) => {
        lastDomain = kwargs.domain;
    });
    onRpc("res.users", "has_group", () => true);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    onRpc("res.partner", "get_attendee_detail", () => []);
    await mountView({
        type: "calendar",
        resModel: "calendar.event",
        arch,
        searchViewArch: `<search><filter name="test" string="Test" domain="[['name', '=', 'test']]"/></search>`,
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Test");

    def.resolve();
    await animationFrame();
    await waitFor(".o_calendar_renderer");
    expect(JSON.stringify(lastDomain)).toInclude(`["name","=","test"]`);
    expect.verifySteps(["init_partner_filters"]);
});

test("Default duration rendering", async () => {
    onRpc("res.users", "has_group", () => true);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 3.25,
    }));
    onRpc("res.partner", "get_attendee_detail", () => []);
    await mountView({ type: "calendar", resModel: "calendar.event", arch });
    expandCalendarView();
    await changeScale("week");
    await selectTimeStart("2016-12-15 15:00:00");
    await contains(".o-calendar-quick-create--input").edit("Event with new duration", {
        confirm: false,
    });
    await contains(".o-calendar-quick-create--create-btn").click();
    // This new event is the fourth
    await clickEvent(4);
    expect("div[name='start'] div").toHaveText("Dec 15, 3:00 PM");
    expect("div[name='stop'] div").toHaveText("Dec 15, 6:15 PM", {
        message: "The duration should be 3.25 hours",
    });
});

test.tags("desktop");
test("Activity events rendering and popover", async () => {
    const pyEnv = MockServer.current.env;
    onRpc("mail.activity", "action_reschedule_tomorrow", () => {
        expect.step("action_reschedule_tomorrow");
    });
    onRpc("res.partner", "get_attendee_detail", () => []);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    onRpc("set_res_users_settings", (args) => {
        if ("calendar_show_activities" in args.kwargs.new_settings) {
            if (args.kwargs.new_settings.calendar_show_activities) {
                expect.step("calendar_show_activities");
            } else {
                expect.step("calendar_hide_activities");
            }
        }
        return args.kwargs.new_settings;
    });
    onRpc("mail.activity", "web_search_read", () => {
        expect.step("calendar_fetch_activities");
    });
    await mountView({ type: "calendar", resModel: "calendar.event", arch });
    expect.verifySteps(["calendar_fetch_activities"]);

    // Check activity events rendering (3 activity events: overdue, today and planned)
    // Done activities and other users activities are not displayed.
    expect(".o_calendar_event.o_activity_event").toHaveCount(3);
    expect(
        ".o_calendar_day[data-date='2016-12-11'] .o_activity_event:contains('Activity 1')"
    ).toHaveCount(1);
    expect(
        ".o_calendar_day[data-date='2016-12-12'] .o_activity_event:contains('2 pending activities')"
    ).toHaveCount(1);
    expect(
        ".o_calendar_day[data-date='2016-12-13'] .o_activity_event:contains('Activity 5')"
    ).toHaveCount(1);
    // Check activity calendar side panel filter
    expect(".o_calendar_sidepanel input#show_activities_checkbox").toHaveProperty("checked", true);
    await contains(".o_calendar_sidepanel input#show_activities_checkbox").click(); // Hide activities
    expect.verifySteps(["calendar_hide_activities"]); // Does not fetch activities
    expect(".o_calendar_event.o_activity_event").toHaveCount(0);
    await contains(".o_calendar_sidepanel input#show_activities_checkbox").click(); // Show activities
    expect.verifySteps(["calendar_show_activities", "calendar_fetch_activities"]);
    expect(".o_calendar_event.o_activity_event").toHaveCount(3);
    // Check activity popover rendering
    await clickEvent("activity-event-2016-12-12");
    await waitFor(".o_calendar_activity_popover .o-mail-ActivityListPopoverItem");
    expect(queryAllTexts(".o-mail-ActivityListPopoverItem-name")).toEqual([
        "Activity 2",
        "Activity 3",
    ]);
    const a2_selector = ".o-mail-ActivityListPopoverItem:contains(Activity 2) ";
    const a3_selector = ".o-mail-ActivityListPopoverItem:contains(Activity 3) ";
    expect(a2_selector + ".text-action").toHaveCount(0); // no res record link
    expect(a3_selector + ".text-action").toHaveText("Partner 2"); // res record link
    // Check activity popover done and reschedule actions
    await contains(a2_selector + ".o-mail-ActivityListPopoverItem-markAsDone").click();
    expect(a2_selector + ".o-mail-ActivityMarkAsDone").toHaveCount(1);
    await contains(a2_selector + "button:text(Done)").click(); // Activity 2 marked done
    expect(a2_selector).toHaveCount(0);
    expect.verifySteps(["calendar_fetch_activities"]);
    await contains(a3_selector + ".o-mail-ActivityListPopoverItem-reschedulebtn").click();
    await contains(".o_popover .o-dropdown-item:contains(Tomorrow)").click(); // Activity 3 rescheduled
    expect.verifySteps(["action_reschedule_tomorrow", "calendar_fetch_activities"]);
    expect(a3_selector).toHaveCount(0);
    // Check activity popover auto closing (no activity left for the day) and calendar view update
    expect(".o_calendar_activity_popover").toHaveCount(0);
    expect(".o_calendar_event.o_activity_event").toHaveCount(2);
    // Check activity records have been updated
    // Activity 2: Archived and set done
    // Activity 3: Rescheduled
    const a2 = pyEnv["mail.activity"].browse(2)[0];
    expect(a2.active).toBe(false);
    expect(a2.state).toBe("done");
    const a3 = pyEnv["mail.activity"].browse(3)[0];
    expect(a3.date_deadline).toBe("2016-12-13");
});

test.tags("mobile");
test("Activity popover is displayed in a bottom sheet on mobile", async () => {
    onRpc("res.partner", "get_attendee_detail", () => []);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    await mountView({ type: "calendar", resModel: "calendar.event", arch });
    await clickEvent("activity-event-2016-12-12");
    await waitFor(".o_bottom_sheet .o-mail-ActivityListPopoverItem");
    // The bottom sheet already acts as the mobile container: no nested dialog,
    // otherwise its fixed modal collapses the sheet and hides the activities.
    expect(".o_bottom_sheet .modal").toHaveCount(0);
    expect(queryRect(".o_bottom_sheet_body").height).toBeGreaterThan(0);
    expect(queryAllTexts(".o_bottom_sheet .o-mail-ActivityListPopoverItem-name")).toEqual([
        "Activity 2",
        "Activity 3",
    ]);
    const a2_selector = ".o-mail-ActivityListPopoverItem:contains(Activity 2) ";
    await contains(a2_selector + ".o-mail-ActivityListPopoverItem-markAsDone").click();
    await contains(a2_selector + "button:text(Done)").click();
    expect(queryAllTexts(".o_bottom_sheet .o-mail-ActivityListPopoverItem-name")).toEqual([
        "Activity 3",
    ]);
});

test.tags("desktop");
test("Filter events by primary/secondary calendar", async () => {
    onRpc("res.users", "has_group", () => true);
    onRpc("res.partner", "get_attendee_detail", () => []);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    onRpc("res.users", "read", ({ args, kwargs }) => {
        if (args[0][0] === user.userId && (args[1]).includes("calendar_ids")) {
            return [{ id: user.userId, calendar_ids: serverData.calendarIds }];
        }
    });

    await mountView({ type: "calendar", resModel: "calendar.event", arch });
    // Uncheck every filter
    await toggleFilter("calendar_id", serverData.calendarIds[0]);
    await toggleFilter("calendar_id", serverData.calendarIds[1]);

    expect(".o_event:not(.o_activity_event)").toHaveCount(0, {
        message: "no events should be displayed when all filters are unchecked",
    });

    // Check the primary calendar filter only.
    await toggleFilter("calendar_id", serverData.calendarIds[0]);
    expect(".o_event:not(.o_activity_event)").toHaveCount(2, {
        message: "should show events in the primary calendar plus events attended by the user that are not in their calendars",
    });
    expect(queryAllTexts(".o_event .o_event_title")).toEqual(["event 1", "event 2"]);

    // Check the secondary calendar filter.
    await toggleFilter("calendar_id", serverData.calendarIds[1]);
    expect(".o_event:not(.o_activity_event)").toHaveCount(3, {
        message: "the event in the secondary calendar should now also be displayed",
    });
    expect(queryAllTexts(".o_event:not(.o_activity_event) .o_event_title")).toEqual([
        "event 1",
        "event 2",
        "secondary calendar event",
    ]);
});

test.tags("desktop");
test("Attendee filters: 'Meet with' calendar filters + 'My calendar' filter", async () => {
    const pyEnv = MockServer.current.env;
    onRpc("res.users", "has_group", () => true);
    onRpc("res.partner", "get_attendee_detail", () => []);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    await mountView({ type: "calendar", resModel: "calendar.event", arch });

    // "Meet with" resets on every load.
    expect(".o_calendar_filter[data-name=partner_ids] .o_tag").toHaveCount(0);
    // deactivate calendars + no partner filters => no events.
    await toggleFilter("calendar_id", serverData.calendarIds[0]);
    await toggleFilter("calendar_id", serverData.calendarIds[1]);
    expect(".o_calendar_event:not(.o_activity_event)").toHaveCount(0);

    // Check that "Partner 1" already has an inactive calendar.filter record.
    const [filter1Id] = pyEnv["calendar.filters"].search([
        ["active", "in", [true, false]],
        ["user_id", "=", serverState.userId],
        ["partner_id", "=", serverData.partnerId_1],
    ]);
    const filter1 = pyEnv["calendar.filters"].browse(filter1Id)[0];
    expect(filter1.active).toBe(false);

    // Activating an existing partner filter.
    await togglePartnerFilter("partner_ids", "Partner 1");
    await waitFor(".o_calendar_filter[data-name=partner_ids] .o_tag");
    expect(".o_calendar_filter[data-name=partner_ids] .o_tag").toHaveText("Partner 1");
    expect(".o_calendar_filter[data-name=partner_ids] .o_tag").toHaveClass(
        `o_tag_color_${getColor(serverData.partnerId_1)}`  // tag color should match partner's.
    );
    expect(filter1.active).toBe(true);
    expect(".o_calendar_event:not(.o_activity_event)").toHaveCount(2);

    // Deactivating an existing partner filter.
    await togglePartnerFilter("partner_ids", "Partner 1");
    await waitForNone(".o_calendar_filter[data-name=partner_ids] .o_tag");
    expect(filter1.active).toBe(false);
    expect(".o_calendar_event:not(.o_activity_event)").toHaveCount(0);

    // Activating a new partner filter (calendar.filter record to create).
    const [filter2Id] = pyEnv["calendar.filters"].search([
        ["user_id", "=", serverState.userId],
        ["partner_id", "=", serverData.partnerId_2],
    ]);
    expect(filter2Id).toBe(undefined);
    await togglePartnerFilter("partner_ids", "Partner 2");
    await waitFor(".o_calendar_filter[data-name=partner_ids] .o_tag");
    expect(".o_calendar_filter[data-name=partner_ids] .o_tag").toHaveText("Partner 2");
    expect(".o_calendar_filter[data-name=partner_ids] .o_tag").toHaveClass(
        `o_tag_color_${getColor(serverData.partnerId_2)}`  // tag color should match partner's.
    );
    const [filter2] = pyEnv["calendar.filters"].search_read([
        ["user_id", "=", serverState.userId],
        ["partner_id", "=", serverData.partnerId_2],
    ]);
    expect(filter2.active).toBe(true);
    expect(".o_calendar_event:not(.o_activity_event)").toHaveCount(1);
});

test.tags("desktop");
test("Attendee filters: events of a 'Meet with' partner take the partner's color", async () => {
    onRpc("res.users", "has_group", () => true);
    onRpc("res.partner", "get_attendee_detail", () => []);
    onRpc("res.users", "get_calendar_model_data", () => ({
        credential_status: {},
        sync_status: {},
        sync_email: false,
        default_duration: 1,
    }));
    await mountView({
        type: "calendar",
        resModel: "calendar.event",
        arch: arch.replace('color="partner_ids"', 'color="calendar_color"'),
    });
    await toggleFilter("calendar_id", serverData.calendarIds[0]);
    await toggleFilter("calendar_id", serverData.calendarIds[1]);
    await togglePartnerFilter("partner_ids", "Partner 1");
    await waitFor(".o_calendar_filter[data-name=partner_ids] .o_tag");
    expect(".o_calendar_event:not(.o_activity_event)").toHaveCount(2);
    // The color comes from the id of the partner, not from the badge of the calendar color
    expect(".o_calendar_event:not(.o_activity_event).o_badge_color_0").toHaveCount(0);
});
