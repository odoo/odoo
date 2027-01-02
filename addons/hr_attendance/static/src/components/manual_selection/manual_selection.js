import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";

import { Domain } from "@web/core/domain";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { normalize } from "@web/core/l10n/utils";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { Pager } from "@web/core/pager/pager";
import { MEDIAS_BREAKPOINTS, SIZES } from "@web/core/ui/ui_utils";
import { useService } from "@web/core/utils/hooks";

export class KioskManualSelection extends Component {
    static template = "hr_attendance.public_kiosk_manual_selection";
    static components = {
        Dropdown,
        DropdownItem,
        Pager,
    };
    props = useProps({
        displayBackButton: t.boolean(),
        token: t.string(),
        departments: t.array(),
        onSelectEmployee: t.function(),
        onClickBack: t.function(),
        // the employees kept by the kiosk, to select them while offline
        getOfflineEmployees: t.function().optional(),
    });

    setup() {
        this.orm = useService("orm");
        this.uiService = useService("ui");
        const limit = this.calculateLimit();
        this.state = proxy({
            employeesData: {
                count: 0,
                records: [],
            },
            offset: 0,
            limit: limit,
            searchInput: "",
            searchDomain: [],
            departmentDomain: [],
            departmentId: false,
        });
        this.departmentName = _t("All departments");
        onWillStart(async () => {
            await this._fetchEmployeeData();
        });
    }

    calculateLimit() {
        // This function calculates the maximum number of employee cards that can fit on the screen based on his size,
        // font size, and the number of cards per row.
        let employeeCardPerLine = 1;
        let fontSizeMultiplication = 1;
        let searchBarHeight = 0;
        // for small screen the searchbar is higher
        if (screen.width <= MEDIAS_BREAKPOINTS[SIZES.SM].maxWidth) {
            searchBarHeight += 38;
        } else if (screen.width <= MEDIAS_BREAKPOINTS[SIZES.MD].maxWidth) {
            employeeCardPerLine = 2;
        } else if (screen.width <= MEDIAS_BREAKPOINTS[SIZES.LG].maxWidth) {
            fontSizeMultiplication *= 1.25;
            employeeCardPerLine = 2;
        } else if (screen.width <= MEDIAS_BREAKPOINTS[SIZES.XL].maxWidth) {
            fontSizeMultiplication *= 1.25;
            // grid breakpoint xxl
            if (screen.width < 1400) {
                employeeCardPerLine = 3;
            } else {
                employeeCardPerLine = 4;
            }
        } else {
            employeeCardPerLine = 4;
            if (screen.width <= 2560) {
                fontSizeMultiplication *= 1.35;
            } else {
                fontSizeMultiplication *= 2;
            }
        }
        const employeeCardHeight = 150 * fontSizeMultiplication;
        searchBarHeight += 62 * fontSizeMultiplication;
        const availableScreen = screen.height - searchBarHeight;
        return Math.trunc(availableScreen / employeeCardHeight) * employeeCardPerLine;
    }

    async _onPagerChanged({ offset, limit }) {
        this.state.offset = offset;
        this.state.limit = limit;
        await this._fetchEmployeeData();
    }

    async _fetchEmployeeData() {
        const domain = Domain.and([this.state.departmentDomain, this.state.searchDomain]).toList();
        let results;
        try {
            results = await rpc("/hr_attendance/employees_infos", {
                token: this.props.token,
                limit: this.state.limit,
                offset: this.state.offset,
                domain: domain,
            });
        } catch (error) {
            if (!(error instanceof ConnectionLostError) || !this.props.getOfflineEmployees) {
                throw error;
            }
            results = await this._searchOfflineEmployees();
        }
        this.state.employeesData.records = results.records;
        this.state.employeesData.count = results.length;
    }

    /**
     * The employees kept by the kiosk matching the department and the search, without their
     * avatar nor their status.
     */
    async _searchOfflineEmployees() {
        const { employees } = await this.props.getOfflineEmployees();
        const search = normalize(this.state.searchInput);
        const matching = employees.filter(
            (employee) =>
                (!this.state.departmentId || employee.department_id === this.state.departmentId) &&
                (!search || normalize(employee.display_name).includes(search))
        );
        return {
            records: matching.slice(this.state.offset, this.state.offset + this.state.limit),
            length: matching.length,
        };
    }

    async onDepartmentClick(departmentId = false) {
        if (this.uiService.isSmall) {
            if (departmentId) {
                const selectedDepartment = this.props.departments.find(
                    (department) => department.id === departmentId
                );
                this.departmentName = selectedDepartment.name;
            } else {
                this.departmentName = _t("All departments");
            }
        }
        this.state.departmentId = departmentId;
        if (departmentId) {
            this.state.departmentDomain = [["department_id", "=", departmentId]];
        } else {
            this.state.departmentDomain = [];
        }
        this.state.offset = 0;
        await this._fetchEmployeeData();
    }

    async onSearchInput(ev) {
        const searchInput = ev.target.value;
        this.state.searchInput = searchInput;
        if (searchInput.length) {
            this.state.searchDomain = [["name", "ilike", searchInput]];
        } else {
            this.state.searchDomain = [];
        }
        this.state.offset = 0;
        await this._fetchEmployeeData();
    }
}
