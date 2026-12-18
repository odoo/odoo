import { models } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

patch(models.ServerModel.prototype, {
    /**
     * @override
     * @type {typeof models.ServerModel["prototype"]["get_views"]}
     */
    get_views() {
        const result = super.get_views(...arguments);
        for (const modelName of Object.keys(result.models)) {
            if (this.has_activities) {
                result.models[modelName].has_activities = true;
            }
        }
        return result;
    },
});

export class Base extends models.ServerModel {
    _name = "base";
}
