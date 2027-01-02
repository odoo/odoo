import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("add fields to the rows of the signup form, its only savable part", async () => {
    onRpc("get_authorized_fields", () => ({
        zip: { name: "zip", type: "char", string: "Zip" },
    }));
    // As rendered in edit mode: the fields of `auth_signup` are not savable,
    // only the rows injected by the website view are (the only branded part).
    await setupWebsiteBuilder("", {
        headerContent: `
            <section class="o_signup_section s_website_form oe_unremovable o_no_save" data-vcss="001" data-snippet="s_website_form" data-name="Form">
                <form id="o_signup_form" class="oe_signup_form s_website_form_no_recaptcha" method="post" enctype="multipart/form-data" data-model_name="res.partner" hide-change-model="true">
                    <input type="text" name="name" id="name" class="form-control" required="required"/>
                    <input type="password" name="password" id="password" class="form-control" required="required" minlength="8"/>
                    <div class="s_website_form_rows row s_col_no_bgcolor" data-oe-model="ir.ui.view" data-oe-id="1" data-oe-field="arch" data-oe-xpath="/data/xpath/div"></div>
                    <div class="text-center oe_login_buttons d-grid pt-3">
                        <button type="submit" class="btn btn-primary s_website_form_send oe_unremovable">Sign up</button>
                        <span id="s_website_form_result"></span>
                    </div>
                </form>
            </section>
        `,
        loadIframeBuilderTemplates: true,
    });

    await contains(":iframe input#name").click();
    await contains("div[data-container-title='Form'] button.btn-success").click();
    await contains("[data-container-title='Field'] [data-label='Type'] .dropdown-toggle").click();
    await contains(".o_popover [data-action-value='zip']").click();
    await animationFrame();
    expect(":iframe .s_website_form_rows > .s_website_form_field input[name='zip']").toHaveCount(1);
    expect(":iframe form > .s_website_form_field").toHaveCount(0);
    expect(":iframe .s_website_form_rows").toHaveClass("o_dirty");
    // The fields of `auth_signup` are left as rendered by it (e.g. their names
    // are not changed to their labels, which would break the signup).
    expect(":iframe input#name").toHaveAttribute("name", "name");
    expect(":iframe input#password").toHaveAttribute("minlength", "8");
});
