declare module "models" {
    export interface HrEmployee {
        leave_back_datetime: import("luxon").DateTime;
        leave_back_in_afternoon: boolean;
        leave_date_to: import("luxon").DateTime;
        leave_next_datetime: import("luxon").DateTime;
        outOfOfficePeriods: () => import("@mail/core/common/out_of_office").OutOfOfficePeriod[];
        outOfOfficeText: () => string;
    }
}
