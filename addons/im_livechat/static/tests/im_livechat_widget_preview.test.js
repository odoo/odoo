import { defineLivechatModels } from "./livechat_test_helpers";
import { openFormView, setupChatHub, start, startServer } from "@mail/../tests/mail_test_helpers";
import { expect, mockUserAgent, test, waitFor, waitForNone } from "@odoo/hoot";
import { contains, getService } from "@web/../tests/web_test_helpers";

defineLivechatModels();

function getPreviewRecords(modelName) {
    return [...getService("mail.store")[modelName].records.values()].filter(({ id }) => id < 0);
}

async function openDesignTab(livechatChannelId) {
    await openFormView("im_livechat.channel", livechatChannelId, {
        arch: `
            <form>
                <notebook>
                    <page string="Options" name="options"/>
                    <page string="Design" name="design">
                        <field name="widget_background_color" widget="color"/>
                        <field name="widget_text_color" widget="color"/>
                        <field name="default_message"/>
                        <widget name="im_livechat_widget_preview"/>
                    </page>
                </notebook>
            </form>`,
    });
    await contains(".o_notebook .nav-link[name='design']").click();
}

test.tags("desktop");
test("preview follows design edits and is cleaned up when leaving the Design tab", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = pyEnv["im_livechat.channel"].create({
        default_message: "Hello there",
    });
    await start();
    await openDesignTab(livechatChannelId);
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
    expect(getPreviewRecords("discuss.channel")).toHaveLength(1);
    expect(getPreviewRecords("mail.message")).toHaveLength(1);
    await contains(".o_notebook .nav-link[name='options']").click();
    await waitForNone(".o_im_livechat_preview");
    expect(getPreviewRecords("discuss.channel")).toHaveLength(0);
    expect(getPreviewRecords("mail.message")).toHaveLength(0);
});

test.tags("mobile");
test("preview registers no back button, unlike chat windows of the chat hub", async () => {
    mockUserAgent("android");
    const pyEnv = await startServer();
    setupChatHub({ folded: [pyEnv["discuss.channel"].create({})] });
    await start();
    await openDesignTab();
    await waitFor(".o_im_livechat_preview .o-mail-ChatWindow:count(1)");
    expect(history.state.trapState).toBe(undefined);
    await contains(".o-mail-ChatBubble:count(1)").click();
    await waitFor(".o-mail-ChatHub .o-mail-ChatWindow:count(1)");
    expect(history.state.trapState).toBe(true);
    history.back();
    await waitForNone(".o-mail-ChatHub .o-mail-ChatWindow");
});
