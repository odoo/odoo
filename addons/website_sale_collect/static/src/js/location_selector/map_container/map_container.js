import { patch } from '@web/core/utils/patch';

import { MapContainer } from '@website/components/location_selector/map_container/map_container';
import { ClosingDates } from '../closing_dates/closing_dates';

patch(MapContainer, {
    components: { ...MapContainer.components, ClosingDates },
});
