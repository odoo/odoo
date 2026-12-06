import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import {
    contains,
    defineActions,
    defineModels,
    fields,
    getService,
    models,
    mountWebClient,
    onRpc,
    toggleActionMenu,
} from "@web/../tests/web_test_helpers";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

class HrJob extends models.Model {
    _name = "hr.job";

    name = fields.Char();

    _records = [{ id: 1, name: "Developer" }];
}

class HrApplicant extends models.Model {
    _name = "hr.applicant";

    name = fields.Char();

    _records = [{ id: 1, name: "John Doe" }];
    _views = {
        list: `<list class="o_search_matching_applicant"><field name="name"/></list>`,
    };
}

class JobAddApplicants extends models.Model {
    _name = "job.add.applicants";

    _views = {
        form: `<form><div class="o_job_add_applicants_wizard"/></form>`,
    };
}

defineMailModels();
defineModels([HrJob, HrApplicant, JobAddApplicants]);
defineActions([
    {
        id: 1,
        res_model: "hr.applicant",
        type: "ir.actions.act_window",
        views: [[false, "list"]],
        context: { active_id: 1, allow_search_matching_applicants: 1 },
    },
]);

test.tags("desktop");
test("Matching Talents opens the wizard once the menu is closed", async () => {
    const rpcDone = Promise.withResolvers();
    onRpc("hr.job", "action_job_add_applicants", async ({ args }) => {
        expect.step(`action_job_add_applicants: ${args[0]}`);
        await rpcDone.promise;
        return {
            name: "Matching Talents",
            type: "ir.actions.act_window",
            res_model: "job.add.applicants",
            target: "new",
            views: [[false, "form"]],
        };
    });
    await mountWebClient();
    await getService(ActionPlugin).doAction(1);

    await toggleActionMenu();
    await contains(".o-dropdown-item:contains(Matching Talents)").click();
    expect.verifySteps(["action_job_add_applicants: 1"]);
    // The dropdown closes on click and destroys the menu item before the
    // server answers: the result must not be dropped with it.
    expect(".o-dropdown--menu").toHaveCount(0);

    rpcDone.resolve();
    await animationFrame();
    expect(".modal .o_job_add_applicants_wizard").toHaveCount(1);
});
