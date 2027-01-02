import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList("mail_group.mail_group");

describe.current.tags("interaction_dev");

test("mail_group pre-fills email on standard s_group snippet", async () => {
    onRpc("/group/is_member", () => ({
        is_member: false,
        email: "member@test.com",
    }));
    const { core } = await startInteractions(`
        <div class="s_group o_mail_group d-none" data-id="1" data-object="mail.group" data-follow="off">
            <div class="o_mg_subscribe_form">
                <div class="d-flex justify-content-end">
                    <button href="#" class="d-none btn btn-outline-primary o_mg_subscribe_btn o_mg_unsubscribe_btn">Unsubscribe</button>
                </div>
                <div class="o_mg_email_input_group input-group">
                    <input type="email" name="email" class="o_mg_subscribe_email form-control" placeholder="your email..."/>
                    <button href="#" class="btn btn-primary o_mg_subscribe_btn">Subscribe</button>
                </div>
            </div>
        </div>
    `);
    expect(core.interactions).toHaveLength(1);
    expect(".s_group").not.toHaveClass("d-none");
    expect(queryOne(".o_mg_subscribe_email").value).toBe("member@test.com");
    expect(".o_mg_subscribe_email").toHaveClass("d-none");
});

test("mail_group does not crash on legacy s_group snippet without .o_mg_email_input_group", async () => {
    onRpc("/group/is_member", () => ({
        is_member: false,
        email: "member@test.com",
    }));
    const { core } = await startInteractions(`
        <div class="s_group o_mail_group d-none" data-id="1" data-object="mail.group" data-follow="off">
            <div class="input-group o_mg_subscribe_form">
                <input class="o_mg_subscribe_email form-control" type="email" name="email" placeholder="your email..."/>
                <button href="#" class="btn btn-primary o_mg_subscribe_btn">Subscribe</button>
            </div>
        </div>
    `);
    expect(core.interactions).toHaveLength(1);
    expect(".s_group").not.toHaveClass("d-none");
    expect(queryOne(".o_mg_subscribe_email").value).toBe("member@test.com");
});

test("mail_group does not crash on closed group without email input", async () => {
    onRpc("/group/is_member", () => ({
        is_member: true,
        email: "member@test.com",
    }));
    const { core } = await startInteractions(`
        <div class="row mb-4 o_mail_group" data-id="1">
            <div class="col-lg-4">
                <div class="ms-2 float-end text-center text-muted">Closed</div>
            </div>
        </div>
    `);
    expect(core.interactions).toHaveLength(1);
    expect(".o_mail_group").toHaveText("Closed");
});
