import { defineMailModels, startServer } from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";

import { expect, test } from "@odoo/hoot";

import { serverState } from "@web/../tests/web_test_helpers";

defineMailModels();

test("fields for internal users depend on the target of the store", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ email: "demo@example.com", name: "Demo" });
    const portalUserId = pyEnv["res.users"].create({ partner_id: partnerId, share: true });
    const partner = pyEnv["res.partner"].browse(partnerId);
    const fields = (res) => {
        res.attr("name");
        res.for_internal_users(["email"]);
    };
    const internalGroup = pyEnv["res.groups"].browse(serverState.groupId);
    expect(new Store(internalGroup).add(partner, fields).as_dict()).toEqual({
        "res.partner": [{ email: "demo@example.com", id: partnerId, name: "Demo" }],
    });
    const portalUser = pyEnv["res.users"].browse(portalUserId);
    expect(new Store(portalUser).add(partner, fields).as_dict()).toEqual({
        "res.partner": [{ id: partnerId, name: "Demo" }],
    });
});
