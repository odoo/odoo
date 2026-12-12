import { hrModels } from "@hr/../tests/hr_test_helpers";
import { fields } from "@web/../tests/web_test_helpers";

export class ResUsers extends hrModels.ResUsers {
    leave_back_datetime = fields.Datetime({ related: false });
    leave_back_in_afternoon = fields.Boolean({ related: false });
    leave_date_to = fields.Date({ related: false });
    leave_next_datetime = fields.Datetime({ related: false });

    _store_main_user_fields(res) {
        super._store_main_user_fields(res);
        res.many(
            "all_employee_ids",
            [
                "leave_back_datetime",
                "leave_back_in_afternoon",
                "leave_date_to",
                "leave_next_datetime",
            ],
            { internal: true }
        );
    }
}
