import { t, useProps } from '@odoo/owl';
import { patch } from '@web/core/utils/patch';

import { Location } from '@website/components/location_selector/location/location';
import { ClosingDates } from '../closing_dates/closing_dates';

patch(Location, {
    components: { ...Location.components, ClosingDates },
});

patch(Location.prototype, {
    setup() {
        super.setup();
        this.websiteSaleCollectProps = useProps({
            closingDates: t.array().optional([]),
        });
    },
});
