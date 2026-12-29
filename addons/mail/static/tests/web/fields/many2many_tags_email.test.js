import { beforeEach, describe, expect, test } from "@odoo/hoot";
import {
    defineMailModels,
    hover,
    insertText,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import {
    clickFieldDropdown,
    clickFieldDropdownItem,
    contains,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { advanceTime, queryAll, waitFor, waitForNone } from "@odoo/hoot-dom";
import { OPEN_DELAY } from "@web/core/tooltip/tooltip_plugin";
import { patch } from "@web/core/utils/patch";
import { ResPartner } from "../../mock_server/mock_models/res_partner";

defineMailModels();
describe.current.tags("desktop");

beforeEach(() => {
    ResPartner._views.form = /* xml */ `
        <form>
            <field name="name"/>
            <field name="email"/>
        </form>
    `;
});

test("fieldmany2many tags email (edition)", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "gold", email: "coucou@petite.perruche" },
        { name: "", email: "", type: "invoice" },
    ]);
    pyEnv["res.partner"].write([partnerId_2], { parent_id: partnerId_1 });
    const messageId = pyEnv["mail.message"].create({ partner_ids: [partnerId_1] });
    onRpc("res.partner", "web_read", (params) => {
        expect(params.kwargs.specification).toInclude("email");
        expect.step(`web_read ${JSON.stringify(params.args[0])}`);
    });
    onRpc("res.partner", "web_save", (params) => {
        expect(params.kwargs.specification).toInclude("email");
        expect.step(`web_save ${JSON.stringify(params.args[0])}`);
    });
    onRpc("res.partner", "get_formview_id", () => false);
    await start();
    await openFormView("mail.message", messageId, {
        arch: `
            <form>
                <field name="body"/>
                <field name="partner_ids" widget="many2many_tags_email"/>
            </form>
        `,
    });
    await expect.waitForSteps([]);
    await waitFor(
        '.o_field_many2many_tags_email[name="partner_ids"] .badge.o_tag_color_0:count(1)'
    );
    await clickFieldDropdown("partner_ids");
    await clickFieldDropdownItem("partner_ids", "gold, Invoice");
    const tags = queryAll('.o_field_many2many_tags_email[name="partner_ids"] .badge.o_tag_color_0');
    expect(tags[1].innerText).toBe("gold, Invoice");
    await waitFor(".o-mail-RecipientsInputTagsListPopover:count(1)");
    // set the email
    await insertText(".o-mail-RecipientsInputTagsListPopover input", "coucou@petite.perruche");
    await contains(".o-mail-RecipientsInputTagsListPopover .btn-primary:count(1)").click();
    await waitFor(
        '.o_field_many2many_tags_email[name="partner_ids"] .badge.o_tag_color_0:count(2)'
    );
    expect(tags[0].innerText).toBe("gold");
    expect(tags[0]).toHaveAttribute("aria-label", "coucou@petite.perruche");
    // should have read Partner_2 2 times: when opening the dropdown and when saving the new email.
    await expect.waitForSteps([`web_read [${partnerId_2}]`, `web_save [${partnerId_2}]`]);
});

test("fieldmany2many tags email popup close without filling", async () => {
    const pyEnv = await startServer();
    pyEnv["res.partner"].create([
        { name: "Valid Valeria", email: "normal_valid_email@test.com" },
        { name: "Deficient Denise", email: "" },
    ]);
    onRpc("res.partner", "get_formview_id", () => false);
    await start();
    await openFormView("mail.message", undefined, {
        arch: `
            <form>
                <field name="body"/>
                <field name="partner_ids" widget="many2many_tags_email"/>
            </form>
        `,
    });
    // add an other existing tag
    await clickFieldDropdown("partner_ids");
    await clickFieldDropdownItem("partner_ids", "Deficient Denise");
    await waitFor(".o-mail-RecipientsInputTagsListPopover:count(1)");
    // set the email
    await insertText(".o-mail-RecipientsInputTagsListPopover input", "coucou@petite.perruche");
    // Close the modal dialog without saving (should remove partner from invalid records)
    await contains(".o-mail-RecipientsInputTagsListPopover .btn-secondary:count(1)").click();
    // Selecting a partner with a valid email shouldn't open the modal dialog for the previous partner
    await waitForNone(".o_field_widget[name='partner_ids'] .badge");
    await clickFieldDropdown("partner_ids");
    await clickFieldDropdownItem("partner_ids", "Valid Valeria");
    await waitForNone(".o-mail-RecipientsInputTagsListPopover");
});

test("many2many_tags_email expands to show all tags when focused", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create([
        { name: "1", email: "1" },
        { name: "2", email: "2" },
        { name: "3", email: "3" },
        { name: "4", email: "" },
    ]);
    const messageId = pyEnv["mail.message"].create({ partner_ids: partnerIds.slice(0, 3) });
    await start();
    await openFormView("mail.message", messageId, {
        arch: `
            <form>
                <field name="partner_ids" widget="many2many_tags_email" options="{'tag_limit': 2}"/>
            </form>
        `,
    });
    await waitFor(".o_field_widget[name='partner_ids'] .badge:count(2)");
    await contains(
        ".o_field_widget[name='partner_ids'] .o_field_many2many_selection input:count(1)"
    ).click(); // Editing tags should show all
    await waitFor(".o_field_widget[name='partner_ids'] .badge:count(3)");

    // Adding tags should also keep showing all tags even if the mail popover appears
    await clickFieldDropdownItem("partner_ids", "4");
    await waitFor(".o-mail-RecipientsInputTagsListPopover:count(1)");
    await waitFor(".o_field_widget[name='partner_ids'] .badge:count(4)"); // 1 new record, even if not valid email yet

    await insertText(".o-mail-RecipientsInputTagsListPopover input", "coucou@petite.perruche");
    await contains(".o-mail-RecipientsInputTagsListPopover .btn-primary:count(1)").click();
    await waitFor(".o_field_widget[name='partner_ids'] .badge:count(4)"); // 1 new record, email validated

    // Deleting tags should also keep showing all tags
    await contains(".o_tags_input .o_tag:first-child .o_delete:count(1)").click();
    await waitFor(".o_field_widget[name='partner_ids'] .badge:count(3)");
});

test("many2many_tags_email widget can load more than 40 records", async () => {
    const pyEnv = await startServer();
    const partnerData = [];
    for (let i = 100; i < 200; i++) {
        partnerData.push({ display_name: `partner${i}`, email: `${i}@j.com` });
    }
    const partnerIds = pyEnv["res.partner"].create(partnerData);
    const messageId = pyEnv["mail.message"].create({ partner_ids: partnerIds });
    await start();
    await openFormView("mail.message", messageId, {
        arch: `
            <form>
            <field name='partner_ids' widget='many2many_tags_email' options="{'tag_limit': 0}"/>
            </form>`,
    });
    await waitFor('.o_field_widget[name="partner_ids"] .badge:count(100)');
    await waitFor(".o_form_editable:count(1)");
    await clickFieldDropdown("partner_ids");
    await clickFieldDropdownItem("partner_ids", "Public user");
    await waitFor('.o_field_widget[name="partner_ids"] .badge:count(101)');
});

test("many2many_tags_email avatar card shows the name and normalized email", async () => {
    // mock: the full composer reads its recipients with the `show_email` context.
    patch(ResPartner.prototype, {
        _compute_display_name() {
            super._compute_display_name();
            for (const partner of this) {
                partner.display_name = `${partner.name} <${partner.email}>`;
            }
        },
    });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "Willie Burke",
        email: '"Willie Burke" <Willie.Burke80@example.com>',
        email_normalized: "willie.burke80@example.com",
    });
    const messageId = pyEnv["mail.message"].create({ partner_ids: [partnerId] });
    await start();
    await openFormView("mail.message", messageId, {
        arch: `
            <form>
                <field name="partner_ids" widget="many2many_tags_email"/>
            </form>
        `,
    });
    await hover(".o_field_widget[name='partner_ids'] .o_tag:text('Willie Burke')");
    await advanceTime(OPEN_DELAY);
    await waitFor(".o-mail-avatar-card-name:text('Willie Burke'):count(1)");
    await waitFor(
        ".o_card_user_infos a[href='mailto:willie.burke80@example.com']:text('willie.burke80@example.com'):count(1)"
    );
});
