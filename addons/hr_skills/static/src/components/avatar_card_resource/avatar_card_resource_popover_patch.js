import { serializeDate } from "@web/core/l10n/dates";
import { groupBy } from "@web/core/utils/arrays";
import { patch } from "@web/core/utils/patch";
import { AvatarCardResourcePopover } from "@resource_mail/components/avatar_card_resource/avatar_card_resource_popover";

const { DateTime } = luxon;

export const patchAvatarCardResourcePopover = {
    loadAdditionalData() {
        const promises = super.loadAdditionalData();
        this.skills = false;
        if (this.record.employee_skill_ids?.length) {
            promises.push(
                this.orm
                    .read("hr.employee.skill", this.record.employee_skill_ids, [
                        "display_name",
                        "color",
                        "skill_id",
                        "valid_to",
                        "is_certification",
                    ])
                    .then((skills) => {
                        this.skills = this.getCurrentSkills(skills);
                    })
            );
        }
        return promises;
    },
    getCurrentSkills(skills) {
        // Match hr.employee.skill.get_current_skills_by_employee, which uses the server's UTC date.
        const today = serializeDate(DateTime.utc());
        const isValid = ({ valid_to }) => !valid_to || valid_to >= today;
        const currentSkillIds = new Set();
        for (const versions of Object.values(groupBy(skills, ({ skill_id }) => skill_id[0]))) {
            let currentVersions = versions.filter(isValid);
            if (!currentVersions.length && versions[0].is_certification) {
                const lastValidTo = versions.map(({ valid_to }) => valid_to).sort().at(-1);
                currentVersions = versions.filter(({ valid_to }) => valid_to === lastValidTo);
            }
            for (const { id } of currentVersions) {
                currentSkillIds.add(id);
            }
        }
        return skills.filter(({ id }) => currentSkillIds.has(id));
    },
    get fieldNames() {
        return [
            ...super.fieldNames,
            "employee_skill_ids",
        ];
    },
    get hasFooter() {
        return this.skills?.length > 0 || super.hasFooter;
    },
    get skillTags() {
        return this.skills.map(({ id, display_name, color }) => ({
            id,
            text: display_name,
            colorIndex: color,
        }));
    },
};

export const unpatchAvatarCardResourcePopover = patch(AvatarCardResourcePopover.prototype, patchAvatarCardResourcePopover);
