import { expect, test } from "@odoo/hoot";
import {
    clickSave,
    contains,
    defineModels,
    fields,
    makeMockServer,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";
import { defineHrModels } from "@hr/../tests/hr_test_helpers";

class HrSkillType extends models.Model {
    _name = "hr.skill.type";
    name = fields.Char();
    skill_level_ids = fields.One2many({
        relation: "hr.skill.level",
        relation_field: "skill_type_id",
    });
}

class HrSkillLevel extends models.Model {
    _name = "hr.skill.level";
    name = fields.Char();
    skill_type_id = fields.Many2one({ relation: "hr.skill.type" });
    default_level = fields.Boolean();
    technical_is_new_default = fields.Boolean();
}

defineHrModels();
defineModels([HrSkillType, HrSkillLevel]);

test("boolean_toggle_load sets technical_is_new_default alongside default_level", async () => {
    const { env } = await makeMockServer();
    const level1 = env["hr.skill.level"].create({
        name: "Beginner",
        default_level: true,
    });
    const level2 = env["hr.skill.level"].create({
        name: "Intermediate",
        default_level: false,
    });
    const typeId = env["hr.skill.type"].create({
        name: "Cooking Skill",
        skill_level_ids: [level1, level2],
    });
    env["hr.skill.level"].write([level1, level2], { skill_type_id: typeId });

    onRpc("hr.skill.type", "web_save", ({ args }) => {
        const vals = args[1];
        const updated = (vals.skill_level_ids || []).find((cmd) => cmd[0] === 1 && cmd[1] === level2);
        expect(Boolean(updated)).toBe(true);
        expect(updated[2]).toEqual({
            default_level: true,
            technical_is_new_default: true,
        });
        expect.step(`saved_default:${level2}`);
    });

    await mountView({
        type: "form",
        resModel: "hr.skill.type",
        resId: typeId,
        arch: `
            <form>
                <field name="name"/>
                <field name="skill_level_ids">
                    <list editable="bottom">
                        <field name="name"/>
                        <field name="default_level" widget="boolean_toggle_load"/>
                        <field name="technical_is_new_default" column_invisible="1"/>
                    </list>
                </field>
            </form>`,
    });

    expect("tr.o_data_row").toHaveCount(2);
    await contains("tr.o_data_row:nth-child(2) [name='default_level'] .o_boolean_toggle input").click();
    await clickSave();
    expect.verifySteps([`saved_default:${level2}`]);
});
