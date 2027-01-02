import { describe, expect, test } from "@odoo/hoot";
import { queryAll } from "@odoo/hoot-dom";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { session } from "@web/session";
import { startInteractionsWithSnippet } from "@website/../tests/interactions/helpers";
import { patchTurnStile } from "@website_cf_turnstile/../tests/helpers";

patchTurnStile();

setupInteractionWhiteList(["website.form", "website.signup_form"]);
describe.current.tags("interaction_dev");

test("turnstile captcha gets added to form snippets", async () => {
    session.turnstile_site_key = "test";
    const { core } = await startInteractionsWithSnippet("s_website_form");
    expect(core.interactions).toHaveLength(1);
    expect(queryAll("form script.s_turnstile")).toHaveLength(1);
    core.stopInteractions();
    // Make sure element interactions are stopped.
    expect(core.interactions).toHaveLength(0);
    expect(queryAll("form script.s_turnstile")).toHaveLength(0);
});

test("turnstile captcha of the signup form is left to the captcha interaction", async () => {
    session.turnstile_site_key = "test";
    // As rendered by the captcha interaction of `form[data-captcha]`, which may
    // start before the one of the signup form.
    const { core } = await startInteractions(`
        <section class="s_website_form">
            <form class="oe_signup_form s_website_form_no_recaptcha" data-captcha="signup">
                <input name="login"/>
                <div class="oe_login_buttons">
                    <script class="s_turnstile"></script>
                    <button type="submit" class="s_website_form_send">Sign up</button>
                    <span id="s_website_form_result"></span>
                </div>
            </form>
        </section>
    `);
    expect(core.interactions).toHaveLength(1);
    expect(queryAll("form script.s_turnstile")).toHaveLength(1);
    core.stopInteractions();
    expect(queryAll("form script.s_turnstile")).toHaveLength(1);
});
