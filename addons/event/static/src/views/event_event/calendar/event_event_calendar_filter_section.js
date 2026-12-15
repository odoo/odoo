import { proxy } from "@odoo/owl";
import { CalendarFilterSection } from "@web/views/calendar/calendar_filter_section/calendar_filter_section";

const VENUE_LIMIT = 5;

export class EventEventCalendarFilterSection extends CalendarFilterSection {
    static template = "event.EventEventCalendarFilterSection";

    setup() {
        super.setup();
        this.venueState = proxy({ expanded: false });
    }

    get isVenueSection() {
        return this.section.fieldName === "address_id";
    }

    get sortedVenues() {
        return this.section.filters
            .filter((filter) => filter.value !== false)
            .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
    }

    get hasMoreVenues() {
        return this.sortedVenues.length > VENUE_LIMIT;
    }

    /**
     * @override
     * Venue section: "Online" first, then venues sorted by number of events,
     * only the first ones being shown until "More" is clicked.
     */
    getSortedFilters() {
        if (!this.isVenueSection) {
            return super.getSortedFilters();
        }
        const online = this.section.filters.filter((filter) => filter.value === false);
        const venues = this.venueState.expanded
            ? this.sortedVenues
            : this.sortedVenues.slice(0, VENUE_LIMIT);
        return [...online, ...venues];
    }

    toggleMoreVenues() {
        this.venueState.expanded = !this.venueState.expanded;
    }
}
