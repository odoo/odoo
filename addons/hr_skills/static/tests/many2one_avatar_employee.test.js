import { click, contains, start, startServer } from "@mail/../tests/mail_test_helpers";
import { mountView, onRpc } from "@web/../tests/web_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { queryAllTexts, queryAttribute } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";
import { defineHrSkillModels } from "@hr_skills/../tests/hr_skills_test_helpers";

describe.current.tags("desktop");
defineHrSkillModels();

test("many2one_avatar_employee widget in kanban view with skills on avatar card", async () => {
    mockDate("2025-02-02T00:30:00", -8);
    const pyEnv = await startServer();
    const [regular, expiredCert, renewedCert, expiresToday] = pyEnv["hr.skill"].create(
        ["Regular", "Expired certification", "Renewed certification", "Expires today"].map(
            (name) => ({ name })
        )
    );
    const pierrePid = pyEnv["res.partner"].create({ name: "Pierre" });
    const pierreUid = pyEnv["res.users"].create({ name: "Pierre", partner_id: pierrePid });
    const pierreEid = pyEnv["hr.employee"].create({
        name: "Pierre",
        user_id: pierreUid,
        user_partner_id: pierrePid,
    });
    const skillVersions = [
        [regular, false, "2025-02-01", "Regular old version"],
        [expiredCert, true, "2025-01-20", "Latest expired certification A"],
        [renewedCert, true, "2025-02-01", "Renewed certification old version"],
        [expiresToday, false, "2025-02-02", "Expires today"],
        [expiredCert, true, "2024-12-31", "Older expired certification"],
        [regular, false, false, "Regular current version"],
        [renewedCert, true, "2025-03-01", "Renewed certification current version"],
        [expiredCert, true, "2025-01-20", "Latest expired certification B"],
    ];
    const skillIds = pyEnv["hr.employee.skill"].create(
        skillVersions.map(([skill_id]) => ({ employee_id: pierreEid, skill_id }))
    );
    pyEnv["hr.employee.public"].create({
        name: "Pierre",
        employee_skill_ids: skillIds,
    });
    pyEnv["m2o.avatar.employee"].create([{ employee_id: pierreEid }]);
    await start();

    onRpc("hr.employee", "get_avatar_card_data", (params) => {
        const resourceIdArray = params.args[0];
        const resourceId = resourceIdArray[0];
        const resources = pyEnv['hr.employee.public'].read([resourceId]);
        const result = resources.map(resource => ({
            name: resource.name,
            role_ids: resource.role_ids,
            email:resource.email,
            phone: resource.phone,
            user_id: resource.user_id,
            employee_skill_ids: resource.employee_skill_ids
        }));
        return result;
    });
    onRpc("hr.employee.skill", "read", ({ args: [ids, fields] }) =>
        ids.map((id) => {
            const [skill, is_certification, valid_to, display_name] =
                skillVersions[skillIds.indexOf(id)];
            const row = {
                id,
                skill_id: [skill, "Skill"],
                is_certification,
                valid_to,
                display_name,
                color: 0,
            };
            return Object.fromEntries(["id", ...fields].map((field) => [field, row[field]]));
        })
    );
    await mountView({
        type: "kanban",
        resModel: "m2o.avatar.employee",
        arch: `<kanban>
            <templates>
                <t t-name="card">
                    <field name="employee_id" widget="many2one_avatar_employee"/>
                </t>
            </templates>
        </kanban>`,
    });
    await contains(".o_m2o_avatar", { count: 1 });
    await contains(".o_field_many2one_avatar_employee img", { count: 1 });
    expect(
        queryAttribute(".o_kanban_record .o_field_many2one_avatar_employee img", "data-src")
    ).toBe(`/web/image/hr.employee/${pierreEid}/avatar_128`);
    await click(".o_kanban_record .o_m2o_avatar > img");
    await contains(".o_avatar_card");
    const tags = ".o_avatar_card .o_employee_skills_tags > .o_tag";
    await contains(tags, { count: 5 });
    expect(queryAllTexts(tags)).toEqual([
        "Latest expired certification A",
        "Expires today",
        "Regular current version",
        "Renewed certification current version",
        "Latest expired certification B",
    ]);
});
