/** @odoo-module **/

import { click, getFixture, patchDate, patchWithCleanup, makeDeferred, nextTick} from "@web/../tests/helpers/utils";
import { makeView, setupViewRegistries } from "@web/../tests/views/helpers";
import { patchUserWithCleanup } from "@web/../tests/helpers/mock_services";
import { createWebClient, doAction } from "@web/../tests/webclient/helpers";
import { changeScale, clickEvent } from "@web/../tests/views/calendar/helpers";
import { browser } from "@web/core/browser/browser";

let target;
let serverData;
const uid = -1;

QUnit.module('Microsoft Calendar', {
    beforeEach: function () {
        patchDate(2016, 11, 12, 8, 0, 0);
        serverData = {
            models: {
                'calendar.event': {
                    fields: {
                        id: {string: "ID", type: "integer"},
                        user_id: {string: "user", type: "many2one", relation: 'user'},
                        partner_id: {string: "user", type: "many2one", relation: 'partner', related: 'user_id.partner_id'},
                        name: {string: "name", type: "char"},
                        start: {string: "start datetime", type: "datetime"},
                        stop: {string: "stop datetime", type: "datetime"},
                        partner_ids: {string: "attendees", type: "one2many", relation: 'partner'},
                    },
                },
                'appointment.type': {
                    fields: {},
                    records: [],
                },
                user: {
                    fields: {
                        id: {string: "ID", type: "integer"},
                        display_name: {string: "Displayed name", type: "char"},
                        partner_id: {string: "partner", type: "many2one", relation: 'partner'},
                        image_1920: {string: "image", type: "integer"},
                    },
                    records: [
                        {id: 4, display_name: "user 4", partner_id: 4},
                    ]
                },
                partner: {
                    fields: {
                        id: {string: "ID", type: "integer"},
                        display_name: {string: "Displayed name", type: "char"},
                        image_1920: {string: "image", type: "integer"},
                    },
                    records: [
                        {id: 4, display_name: "partner 4", image_1920: 'DDD'},
                        {id: 5, display_name: "partner 5", image_1920: 'DDD'},
                    ]
                },
                filter_partner: {
                    fields: {
                        id: {string: "ID", type: "integer"},
                        user_id: {string: "user", type: "many2one", relation: 'user'},
                        partner_id: {string: "partner", type: "many2one", relation: 'partner'},
                        partner_checked: {string: "checked", type: "boolean"},
                    },
                    records: [
                        {id: 3, user_id: uid, partner_id: 4, partner_checked: true}
                    ]
                },
            },
            views: {},
        };
        target = getFixture();
        setupViewRegistries();
        patchUserWithCleanup({
            get userId() {
                return uid;
            },
        });
    }
}, function () {

    QUnit.test("component is destroyed while sync microsoft calendar", async function (assert) {
        assert.expect(4);
        const def = makeDeferred();
        serverData.actions = {
            1: {
                id: 1,
                name: "Partners",
                res_model: "calendar.event",
                type: "ir.actions.act_window",
                views: [
                    [false, "list"],
                    [false, "calendar"],
                ],
            },
        };

        serverData.views = {
            "calendar.event,false,calendar": `
                <calendar class="o_calendar_test" js_class="attendee_calendar" date_start="start" date_stop="stop">
                    <field name="name"/>
                    <field name="partner_ids" write_model="filter_partner" write_field="partner_id"/>
                </calendar>`,
            "calendar.event,false,list": `<list sample="1" />`,
            "calendar.event,false,search": `<search />`,
        };

        const webClient = await createWebClient({
            serverData,
            async mockRPC(route, args) {
                if (route === '/microsoft_calendar/sync_data') {
                    assert.step(route);
                    return def;
                } else if (route === '/web/dataset/call_kw/calendar.event/search_read') {
                    assert.step(route);
                } else if (route === '/web/dataset/call_kw/res.partner/get_attendee_detail') {
                    return Promise.resolve([]);
                } else if (route === '/web/dataset/call_kw/res.users/has_group') {
                    return Promise.resolve(true);
                } else if (route === '/calendar/check_credentials') {
                    return Promise.resolve({
                        microsoft_calendar: true,
                    });
                } else if (route === "/web/dataset/call_kw/res.users/check_synchronization_status") {
                    return Promise.resolve({
                        microsoft_calendar: 'sync_active',
                    });
                } else if (route === "/web/dataset/call_kw/calendar.event/get_default_duration") {
                    return 3.25;
                }
            },
        });

        await doAction(webClient, 1);

        click(target.querySelector(".o_cp_switch_buttons .o_calendar"));
        await nextTick();

        click(target.querySelector(".o_cp_switch_buttons .o_calendar"));
        await nextTick();

        def.resolve();
        await nextTick();

        assert.verifySteps([
            "/microsoft_calendar/sync_data",
            "/microsoft_calendar/sync_data",
            "/web/dataset/call_kw/calendar.event/search_read"
        ], "Correct RPC calls were made");
    });

    QUnit.test("popover explains why an Outlook event cannot be edited", async function (assert) {
        // The current user (partner 4) attends the three events: only the Outlook one they cannot
        // edit gets the message, in place of the Edit button, and they can still answer it.
        patchUserWithCleanup({ partnerId: 4 });
        // The calendar waits for a possible double click before opening the popover.
        patchWithCleanup(browser, { setTimeout: (fn) => fn(), clearTimeout: () => {} });
        Object.assign(serverData.models["calendar.event"].fields, {
            microsoft_id: { string: "Outlook id", type: "char" },
            user_can_edit: { string: "can edit", type: "boolean" },
            privacy: { string: "privacy", type: "char" },
        });
        const event = { user_id: 4, partner_id: 5, partner_ids: [4, 5], privacy: "public" };
        serverData.models["calendar.event"].records = [
            { ...event, id: 1, name: "read only Outlook", start: "2016-12-12 09:00:00", stop: "2016-12-12 10:00:00", microsoft_id: "A_1", user_can_edit: false },
            { ...event, id: 2, name: "editable Outlook", start: "2016-12-13 09:00:00", stop: "2016-12-13 10:00:00", microsoft_id: "A_2", user_can_edit: true },
            { ...event, id: 3, name: "read only Odoo", start: "2016-12-14 09:00:00", stop: "2016-12-14 10:00:00", microsoft_id: false, user_can_edit: false },
        ];
        await makeView({
            type: "calendar",
            resModel: "calendar.event",
            serverData,
            arch: `
                <calendar js_class="attendee_calendar" date_start="start" date_stop="stop" mode="week">
                    <field name="name"/>
                    <field name="partner_ids" write_model="filter_partner" write_field="partner_id" filter_field="partner_checked"/>
                    <field name="partner_id"/>
                    <field name="user_can_edit" invisible="1"/>
                    <field name="microsoft_id" invisible="1"/>
                    <field name="privacy" invisible="1"/>
                </calendar>`,
            mockRPC(route) {
                if (route === "/web/dataset/call_kw/res.partner/get_attendee_detail") {
                    // The current user can answer the two Outlook events.
                    return Promise.resolve(
                        [1, 2].map((eventId) => ({
                            id: 4,
                            name: "partner 4",
                            status: "needsAction",
                            event_id: eventId,
                            attendee_id: eventId,
                            is_alone: false,
                        }))
                    );
                } else if (route === "/web/dataset/call_kw/res.users/has_group") {
                    return Promise.resolve(true);
                } else if (route === "/calendar/check_credentials") {
                    return Promise.resolve({ microsoft_calendar: true });
                } else if (route === "/web/dataset/call_kw/res.users/check_synchronization_status") {
                    return Promise.resolve({ microsoft_calendar: "sync_active" });
                } else if (route === "/web/dataset/call_kw/calendar.event/get_default_duration") {
                    return 1;
                } else if (route === "/web/dataset/call_kw/calendar.event/get_state_selections") {
                    return Promise.resolve([
                        ["accepted", "Yes"],
                        ["declined", "No"],
                        ["tentative", "Maybe"],
                        ["needsAction", "Needs Action"],
                    ]);
                }
            },
        });
        await changeScale(target, "week");
        for (const [eventId, hasMessage] of [[1, true], [2, false], [3, false]]) {
            await clickEvent(target, eventId);
            const popover = target.querySelector(".o_cw_popover");
            assert.strictEqual(
                Boolean(popover.querySelector(".o_microsoft_organizer_only")),
                hasMessage,
                `message on event ${eventId}`
            );
            const editButtons = [...popover.querySelectorAll(".o_cw_popover_edit")].map((button) => button.textContent);
            assert.deepEqual(editButtons, eventId === 2 ? ["Edit"] : ["View"], `buttons of event ${eventId}`);
            if (eventId !== 3) {
                // The attendee still answers an Outlook event they cannot edit.
                assert.containsN(popover, ".btn-group button", 3, `answers of event ${eventId}`);
            }
            click(popover, ".o_cw_popover_close");
            await nextTick();
        }
    });
});
