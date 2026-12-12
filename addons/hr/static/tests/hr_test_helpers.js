import { HrDepartment } from "@hr/../tests/mock_server/mock_models/hr_department";
import { HrEmployee } from "@hr/../tests/mock_server/mock_models/hr_employee";
import { HrEmployeePublic } from "@hr/../tests/mock_server/mock_models/hr_employee_public";
import { HrEmployeeSkill } from "@hr/../tests/mock_server/mock_models/hr_employee_skill";
import { HrSkill } from "@hr/../tests/mock_server/mock_models/hr_skill";
import { M2xAvatarEmployee } from "@hr/../tests/mock_server/mock_models/m2x_avatar_employee";
import { mailModels } from "@mail/../tests/mail_test_helpers";
import { defineModels } from "@web/../tests/web_test_helpers";
import { FakeUser } from "@hr/../tests/mock_server/mock_models/fake_user";
import { HrVersion } from "./mock_server/mock_models/hr_version";
import { HrJob } from "./mock_server/mock_models/hr_job";
import { HrWorkLocation } from "./mock_server/mock_models/hr_work_location";
import { HrWorkSite } from "./mock_server/mock_models/hr_work_site";
import { ResourceResource } from "@resource/../tests/mock_server/mock_models/resource_resource";
import { ResUsers } from "./mock_server/mock_models/res_users";
import { ResPartner } from "./mock_server/mock_models/res_partner";

export function createPublicEmployee(env, data_list) {
    const isList = Array.isArray(data_list);
    data_list = isList ? data_list : [data_list];
    const employeeIds = env["hr.employee"].create(data_list.map((data) => ({ ...data })));
    const publicEmployeeIds = env["hr.employee.public"].create(
        data_list.map((data, index) => ({ ...data, employee_id: employeeIds[index] }))
    );
    return isList ? publicEmployeeIds : publicEmployeeIds[0];
}

export function defineHrModels() {
    return defineModels(hrModels);
}

export const hrModels = {
    ...mailModels,
    M2xAvatarEmployee,
    HrDepartment,
    HrEmployee,
    HrVersion,
    HrEmployeePublic,
    HrEmployeeSkill,
    HrSkill,
    FakeUser,
    HrJob,
    HrWorkLocation,
    HrWorkSite,
    ResourceResource,
    ResUsers,
    ResPartner,
};
