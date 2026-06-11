import { defineLivechatModels } from "./livechat_test_helpers";
import { openFormView, start, startServer } from "@mail/../tests/mail_test_helpers";
import { describe, expect, test, waitFor } from "@odoo/hoot";
import { contains } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineLivechatModels();

test("preview updates when editing the welcome message and colors", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = pyEnv["im_livechat.channel"].create({
        name: "Support",
        default_message: "Hello there",
    });
    await start();
    await openFormView("im_livechat.channel", livechatChannelId, {
        arch: `
            <form>
                <sheet>
                    <group>
                        <field name="widget_background_color" widget="color"/>
                        <field name="widget_text_color" widget="color"/>
                        <field name="default_message"/>
                    </group>
                    <widget name="im_livechat_widget_preview"/>
                </sheet>
            </form>`,
    });
    await waitFor(".o-mail-Message-content:text('Hello there'):count(1)");
    await contains(".o_field_char[name='default_message'] input:count(1)").edit("Welcome aboard");
    await waitFor(".o-mail-Message-content:text('Welcome aboard'):count(1)");
    expect(".o-mail-ChatWindow-header:count(1)").toHaveStyle({
        backgroundColor: "rgb(135, 90, 123)",
    });
    expect(".o-livechat-LivechatButton:count(1)").toHaveStyle({
        backgroundColor: "rgb(135, 90, 123)",
    });
    await contains(".o_field_color[name='widget_background_color'] input:count(1)", {
        visible: false,
    }).edit("#0000ff");
    expect(".o-mail-ChatWindow-header:count(1)").toHaveStyle({ backgroundColor: "rgb(0, 0, 255)" });
    expect(".o-livechat-LivechatButton:count(1)").toHaveStyle({
        backgroundColor: "rgb(0, 0, 255)",
    });
    expect(".o-mail-ChatWindow-header:count(1)").toHaveStyle({ color: "rgb(255, 255, 255)" });
    expect(".o-livechat-LivechatButton:count(1)").toHaveStyle({ color: "rgb(255, 255, 255)" });
    await contains(".o_field_color[name='widget_text_color'] input:count(1)", {
        visible: false,
    }).edit("#00ff00");
    expect(".o-mail-ChatWindow-header:count(1)").toHaveStyle({ color: "rgb(0, 255, 0)" });
    expect(".o-livechat-LivechatButton:count(1)").toHaveStyle({ color: "rgb(0, 255, 0)" });
});
