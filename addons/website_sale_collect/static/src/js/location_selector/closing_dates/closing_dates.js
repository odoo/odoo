import { Component, t, useProps } from '@odoo/owl';
import { deserializeDate, toLocaleDateString } from '@web/core/l10n/dates';

export class ClosingDates extends Component {
    static template = 'website_sale_collect.locationSelector.closingDates';
    props = useProps({
        closingDates: t.array(),
    });

    /**
     * Format an ISO date string into a more human-readable format
     *
     * @param {String} isoDate - The date to format
     * @return {String} The formatted date.
     */
    formatClosingDate(isoDate) {
        return toLocaleDateString(deserializeDate(isoDate));
    }
}
