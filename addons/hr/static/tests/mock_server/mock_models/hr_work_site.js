import { models, fields } from "@web/../tests/web_test_helpers";

export class HrWorkSite extends models.ServerModel {
    _name = "hr.work.site";

    name = fields.Char();
    latitude = fields.Float();
    longitude = fields.Float();
}
