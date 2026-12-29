import { defineLivechatModels } from "@im_livechat/../tests/livechat_test_helpers";
import { startServer } from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";

import { contains, mountView } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineLivechatModels();

test("color fields show the default colors until a custom one is set, then reset them", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["im_livechat.channel"].create({
        name: "Support",
        primary_color: "#112233",
        default_primary_color: "#71639e",
        default_secondary_color: "#4ea7f2",
        default_colors_source: "default",
    });
    await mountView({
        type: "form",
        resModel: "im_livechat.channel",
        resId: channelId,
        arch: `
            <form>
                <field name="primary_color" widget="livechat_color"/>
                <field name="secondary_color" widget="livechat_color"/>
                <widget name="livechat_colors_source"/>
            </form>`,
    });
    expect("[name=primary_color] input").toHaveValue("#112233");
    expect("[name=secondary_color] input").toHaveValue("#4ea7f2");
    await contains("button:contains('Reset to the default colors')").click();
    expect("[name=primary_color] input").toHaveValue("#71639e");
    expect(".o_widget_livechat_colors_source").toHaveText("Using the default colors");
});
