import {
    defineMailModels,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { beforeEach, describe, test, waitFor } from "@odoo/hoot";
import { contains, serverState } from "@web/../tests/web_test_helpers";
import { ResUsers } from "@mail/../tests/mock_server/mock_models/res_users";

defineMailModels();
describe.current.tags("mobile");

beforeEach(() => {
    ResUsers._views.kanban = /* xml */ `
        <kanban default_order="name">
            <templates>
                <t t-name="card">
                    <field name="name"/>
                </t>
            </templates>
        </kanban>
    `;
});

test("avatar user fields show the current user first in the select dialog", async () => {
    const pyEnv = await startServer();
    pyEnv["res.users"].create({ partner_id: pyEnv["res.partner"].create({ name: "Aaron" }) });
    const avatarUserId = pyEnv["m2x.avatar.user"].create({});
    await start();
    await openFormView("m2x.avatar.user", avatarUserId, {
        arch: `
            <form>
                <field name="user_id" widget="many2one_avatar_user"/>
                <field name="user_ids" widget="many2many_avatar_user"/>
            </form>`,
    });
    const firstCard = `.o_dialog .o_kanban_record:first:text(${serverState.partnerName})`;
    await contains(".o_field_many2one_avatar_user input").click();
    await waitFor(firstCard);
    await contains(".o_dialog .modal-footer button:contains(Close)").click();
    await contains(".o_field_many2many_avatar_user input").click();
    await waitFor(firstCard);
});
