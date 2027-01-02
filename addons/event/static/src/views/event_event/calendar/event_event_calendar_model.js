import { _t } from "@web/core/l10n/translation";
import { CalendarModel } from "@web/views/calendar/calendar_model";

export class EventEventCalendarModel extends CalendarModel {
    /**
     * @override
     * Venue section: rename the empty value to "Online" and count events per venue
     * (computed on all records of the range, before inactive filters are applied)
     */
    async loadDynamicFilterSection(data, fieldName, filterInfo, previousSection) {
        const section = await super.loadDynamicFilterSection(data, fieldName, filterInfo, previousSection);
        if (fieldName !== "address_id") {
            return section;
        }
        const counts = {};
        for (const { rawRecord } of Object.values(data.records)) {
            const venueId = rawRecord.address_id ? rawRecord.address_id[0] : false;
            counts[venueId] = (counts[venueId] || 0) + 1;
        }
        for (const filter of section.filters) {
            filter.count = counts[filter.value] || 0;
            if (filter.value === false) {
                filter.label = _t("Online");
            }
        }
        return section;
    }
}
