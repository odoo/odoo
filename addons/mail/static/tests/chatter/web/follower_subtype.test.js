import {
    defineMailModels,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, test, waitFor, waitForNone } from "@odoo/hoot";
import { contains, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("simplest layout of a followed subtype", async () => {
    const pyEnv = await startServer();
    const subtypeId = pyEnv["mail.message.subtype"].create({
        default: true,
        name: "TestSubtype",
    });
    pyEnv["mail.followers"].create({
        display_name: "François Perusse",
        partner_id: serverState.partnerId,
        res_model: "res.partner",
        res_id: serverState.partnerId,
        subtype_ids: [subtypeId],
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains("[title='Edit Notification Preferences']:count(1)").click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] label:text('TestSubtype'):count(1)`
    );
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:checked:count(1)`
    );
});

test("toggle follower subtype checkbox", async () => {
    const pyEnv = await startServer();
    const subtypeId = pyEnv["mail.message.subtype"].create({
        default: true,
        name: "TestSubtype",
    });
    pyEnv["mail.followers"].create({
        display_name: "François Perusse",
        partner_id: serverState.partnerId,
        res_model: "res.partner",
        res_id: serverState.partnerId,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains("[title='Edit Notification Preferences']:count(1)").click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:not(:checked):count(1)`
    );
    await contains(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:count(1)`
    ).click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:checked:count(1)`
    );
    await contains(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:count(1)`
    ).click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:not(:checked):count(1)`
    );
});

test("follower subtype apply", async () => {
    const pyEnv = await startServer();
    const subtypeId1 = pyEnv["mail.message.subtype"].create({
        default: true,
        name: "TestSubtype1",
    });
    const subtypeId2 = pyEnv["mail.message.subtype"].create({
        default: true,
        name: "TestSubtype2",
    });
    pyEnv["mail.followers"].create({
        display_name: "François Perusse",
        partner_id: serverState.partnerId,
        res_model: "res.partner",
        res_id: serverState.partnerId,
        subtype_ids: [subtypeId1],
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains("[title='Edit Notification Preferences']:count(1)").click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId1}'] input[type='checkbox']:checked:count(1)`
    );
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId2}'] input[type='checkbox']:not(:checked):count(1)`
    );
    await contains(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId1}'] input[type='checkbox']:count(1)`
    ).click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId1}'] input[type='checkbox']:not(:checked):count(1)`
    );
    await contains(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId2}'] input[type='checkbox']:count(1)`
    ).click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId2}'] input[type='checkbox']:checked:count(1)`
    );
    await contains(".modal-footer button:text('Update'):count(1)").click();
    await waitFor(".o_notification:text('Notification preferences updated.'):count(1)");
    await waitFor(".o-mail-Followers-dropdown:count(1)");
});

test("unselecting all follower subtypes removes the follower", async () => {
    const pyEnv = await startServer();
    const subtypeId = pyEnv["mail.message.subtype"].create({
        default: true,
        name: "TestSubtype",
    });
    pyEnv["mail.followers"].create({
        display_name: "Jace Beleren",
        partner_id: serverState.partnerId,
        res_model: "res.partner",
        res_id: serverState.partnerId,
        subtype_ids: [subtypeId],
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await waitFor(".o-mail-Followers-counter:text('1'):count(1)");
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains("[title='Edit Notification Preferences']:count(1)").click();
    await contains(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:count(1)`
    ).click();
    await waitFor(
        `.o-mail-FollowerSubtypeDialog-subtype[data-follower-subtype-id='${subtypeId}'] input[type='checkbox']:not(:checked):count(1)`
    );
    await contains(".modal-footer button:text('Update'):count(1)").click();
    await waitFor(".o_notification:text('You are no longer following this record.'):count(1)");
    await waitFor(".o-mail-Followers-counter:text('0'):count(1)");
});

test("internal subtypes are only listed for internal followers", async () => {
    const pyEnv = await startServer();
    const [threadId, customerId, employeeId] = pyEnv["res.partner"].create([
        { name: "Thread" },
        { name: "Customer", partner_share: true },
        { name: "Employee", partner_share: false },
    ]);
    pyEnv["mail.followers"].create([
        {
            partner_id: employeeId,
            res_model: "res.partner",
            res_id: threadId,
        },
        {
            partner_id: customerId,
            res_model: "res.partner",
            res_id: threadId,
        },
    ]);
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains(
        ".o-mail-Follower:has(:text('Employee')) [title='Edit Notification Preferences']:count(1)",
        { visible: false }
    ).click();
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:count(3)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(0) label:text('Messages'):count(1)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(1) label:text('Notes'):count(1)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(2) label:text('Activities'):count(1)");
    await contains(".o-mail-FollowerSubtypeDialog button:text('Discard'):count(1)").click();
    await waitFor(".o-mail-Followers-dropdown:count(1)");
    await contains(
        ".o-mail-Follower:has(:text('Customer')) [title='Edit Notification Preferences']:count(1)",
        { visible: false }
    ).click();
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:count(1)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(0) label:text('Messages'):count(1)");
});

test("'All Notifications' checkbox toggles every subtype and reflects partial selection", async () => {
    const pyEnv = await startServer();
    pyEnv["mail.followers"].create({
        display_name: "François Perusse",
        partner_id: serverState.partnerId,
        res_model: "res.partner",
        res_id: serverState.partnerId,
    });
    const all = ".o-mail-FollowerSubtypeDialog-allSubtypes input[type='checkbox']";
    const subtype = (index) =>
        `.o-mail-FollowerSubtypeDialog-subtype:eq(${index}) input[type='checkbox']`;
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains("[title='Edit Notification Preferences']:count(1)").click();
    // internal follower of a res.partner: the 3 default subtypes, none followed
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:count(3)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(0) label:text('Messages'):count(1)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(1) label:text('Notes'):count(1)");
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype:eq(2) label:text('Activities'):count(1)");
    await waitFor(`${all}:not(:checked):not(:indeterminate):count(1)`);
    // checking it selects every subtype
    await contains(all).click();
    await waitFor(`${all}:checked:not(:indeterminate):count(1)`);
    await waitFor(".o-mail-FollowerSubtypeDialog-subtype input[type='checkbox']:checked:count(3)");
    // unchecking it unselects every subtype
    await contains(all).click();
    await waitFor(`${all}:not(:checked):not(:indeterminate):count(1)`);
    await waitFor(
        ".o-mail-FollowerSubtypeDialog-subtype input[type='checkbox']:not(:checked):count(3)"
    );
    // selecting only some subtypes shows the intermediate state
    await contains(subtype(0)).click();
    await waitFor(`${all}:indeterminate:not(:checked):count(1)`);
    await contains(subtype(1)).click();
    await waitFor(`${all}:indeterminate:not(:checked):count(1)`);
    // selecting the last one checks it
    await contains(subtype(2)).click();
    await waitFor(`${all}:checked:not(:indeterminate):count(1)`);
});

test("header shows the name and email of the follower", async () => {
    const pyEnv = await startServer();
    const [threadId, annaId, bobId] = pyEnv["res.partner"].create([
        { name: "Armstrong" },
        { name: "Anna", email: '"Anna" <anna@example.com>' },
        { name: "Bob", email: false },
    ]);
    pyEnv["mail.followers"].create([
        { partner_id: annaId, res_model: "res.partner", res_id: threadId },
        { partner_id: bobId, res_model: "res.partner", res_id: threadId },
    ]);
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await waitFor(
        ".o-mail-Follower small[title='anna@example.com']:text('anna@example.com'):count(1)"
    );
    await contains(
        ".o-mail-Follower:has(:text('Anna')) [title='Edit Notification Preferences']:count(1)",
        { visible: false }
    ).click();
    await waitFor(
        ".o-mail-FollowerSubtypeDialog .modal-header .modal-title:text('Notification Preferences'):count(1)"
    );
    await waitFor(
        ".o-mail-FollowerSubtypeDialog-follower:text('Anna (anna@example.com)'):count(1)"
    );
    await contains(".o-mail-FollowerSubtypeDialog .modal-header .btn-close:count(1)").click();
    await waitForNone(".o-mail-FollowerSubtypeDialog");
    await waitFor(".o-mail-Followers-dropdown:count(1)");
    await contains(
        ".o-mail-Follower:has(:text('Bob')) [title='Edit Notification Preferences']:count(1)",
        { visible: false }
    ).click();
    await waitFor(".o-mail-FollowerSubtypeDialog-follower:text('Bob'):count(1)");
});

test("'Update All' is only offered on one's own subscription", async () => {
    const pyEnv = await startServer();
    const childSubtypeId = pyEnv["mail.message.subtype"].create({
        name: "Child Subtype",
        res_model: "res.partner",
    });
    pyEnv["mail.message.subtype"].create({
        name: "Parent Subtype",
        parent_id: childSubtypeId,
        relation_field: "parent_id",
        res_model: "res.partner",
    });
    const parentId = pyEnv["res.partner"].create({ name: "Parent" });
    const [threadId, otherId] = pyEnv["res.partner"].create([
        { name: "Thread", parent_id: parentId },
        { name: "Other" },
    ]);
    pyEnv["mail.followers"].create([
        { partner_id: serverState.partnerId, res_model: "res.partner", res_id: threadId },
        { partner_id: otherId, res_model: "res.partner", res_id: threadId },
    ]);
    await start();
    await openFormView("res.partner", threadId);
    await contains(".o-mail-Followers-button:enabled:count(1)").click();
    await contains(
        ".o-mail-FollowerList-self [title='Edit Notification Preferences']:count(1)"
    ).click();
    await waitFor(".o-mail-FollowerSubtypeDialog a:text('Parent'):count(1)");
    await waitFor(".modal-footer button:text('Update All'):count(1)");
    await contains(".o-mail-FollowerSubtypeDialog button:text('Discard'):count(1)").click();
    await waitFor(".o-mail-Followers-dropdown:count(1)");
    await contains(
        ".o-mail-Follower:has(:text('Other')) [title='Edit Notification Preferences']:count(1)",
        { visible: false }
    ).click();
    await waitFor(".o-mail-FollowerSubtypeDialog a:text('Parent'):count(1)");
    await waitForNone(".modal-footer button:text('Update All')");
});
