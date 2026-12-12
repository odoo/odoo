import { localization } from "@web/core/l10n/localization";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { DateTimeField } from "@web/views/fields/datetime/datetime_field";
import { getDateWarningTooltip, hasDateWarning } from "@web/views/fields/formatters";
import { markup, signal } from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { useService } from "@web/core/utils/hooks";
import { adToBs, bsToAd, formatBsDate } from "@l10n_np_calendar/bikram_sambat";
import { NpBsCalendar } from "./np_bs_calendar";

const { DateTime } = luxon;

export function isNepalCompany() {
    return user.activeCompany?.country_code === "NP";
}

function formatInBs(value) {
    const bsDate = value ? adToBs(value) : null;
    return bsDate ? formatBsDate(bsDate, localization.dateFormat) : null;
}

patch(DateTimeField.prototype, {
    setup() {
        super.setup(...arguments);
        if (this.isBsCalendar) {
            this.isBsCalendarOpen = signal(false);
            this.bsPopover = usePopover(NpBsCalendar, {
                useBottomSheet: useService("ui").isSmall && hasTouch(),
                onClose: () => this.isBsCalendarOpen.set(false),
            });
        }
    },

    get isBsCalendar() {
        return isNepalCompany() && this.field.type === "date" && !this.relatedField;
    },

    getFormattedValue(valueIndex) {
        return (
            (this.isBsCalendar && formatInBs(this.values[valueIndex])) ||
            super.getFormattedValue(...arguments)
        );
    },

    onBsClick(ev) {
        if (this.bsPopover.isOpen()) {
            this.bsPopover.close();
            return;
        }
        const value = this.values[0];
        this.bsPopover.open(ev.currentTarget, {
            value: (value && adToBs(value)) || undefined,
            onSelect: (bsDate) => this.onBsSelect(bsDate),
        });
        this.isBsCalendarOpen.set(true);
    },

    onBsKeydown(ev) {
        if (["Backspace", "Delete"].includes(ev.key) && this.values[0] && !this.props.required) {
            ev.preventDefault();
            this.onBsSelect(null);
        }
    },

    onBsSelect(bsDate) {
        const value = bsDate ? DateTime.fromObject(bsToAd(bsDate)) : false;
        this.props.record.update({ [this.props.name]: value });
        this.bsPopover.close();
    },
});

const formatters = registry.category("formatters");
const standardFormatDate = formatters.get("date");

function formatDateInBs(value, options = {}) {
    const formattedValue = isNepalCompany() && formatInBs(value);
    if (!formattedValue) {
        return standardFormatDate(value, options);
    }
    return hasDateWarning(value, "date", options.warning)
        ? markup`<span class="text-danger" data-tooltip="${getDateWarningTooltip(
              formattedValue,
              options.warning
          )}">${formattedValue}</span>`
        : formattedValue;
}
Object.assign(formatDateInBs, standardFormatDate);

formatters.add("date", formatDateInBs, { force: true });
