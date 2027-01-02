import { waitForEndOfOperation } from "@html_builder/../tests/helpers";
import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { insertText, redo, undo } from "@html_editor/../tests/_helpers/user_actions";
import { expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

async function selectTemplate(name) {
    await contains("[data-label='Template'] .dropdown-toggle").click();
    await contains(`.o-dropdown-item:contains(${name} Subscription)`).click();
    await waitForEndOfOperation();
}

test("switching the newsletter template keeps the edits", async () => {
    const templates = {
        "website_mass_mailing.s_newsletter_block_default_template": "<p>Email</p>",
        "website_mass_mailing.s_newsletter_block_form_template": "<p>Form</p>",
    };
    onRpc("ir.ui.view", "render_public_asset", ({ args: [key] }) => templates[key]);
    const { getEditor } = await setupWebsiteBuilder(
        `<section class="s_newsletter_block"><div class="container"><p>Email</p></div></section>`
    );
    const editor = getEditor();
    const emailEl = queryOne(":iframe p");
    await contains(emailEl).click();
    setSelection({ anchorNode: emailEl, anchorOffset: 1 });
    await insertText(editor, "1");

    await selectTemplate("Form");
    expect(":iframe p").toHaveText("Form");
    await selectTemplate("Email");
    expect(":iframe p").toHaveText("Email1");
    expect(queryOne(":iframe p")).toBe(emailEl);

    undo(editor);
    expect(":iframe p").toHaveText("Form");
    redo(editor);
    expect(":iframe p").toHaveText("Email1");

    await selectTemplate("Email");
    expect(":iframe p").toHaveText("Email");
});
