import { Location } from "../location/location";
import { Component, onMounted, onPatched, shallowEqual, t, useProps } from "@odoo/owl";
import { LOCATION_LIST } from "../utils";

export class LocationList extends Component {
    static components = { Location };
    static template = "website.locationSelector.locationList";
    props = useProps({
        hideOffscreenLocations: t.boolean().optional(false),
        locations: LOCATION_LIST,
        selectedLocationId: t.string(),
        setSelectedLocation: t.function(),
        showImage: t.boolean().optional(false),
        showIndexes: t.boolean().optional(true),
        showPinIndicator: t.boolean().optional(true),
        validateSelection: t.function().optional(),
        visibleLocations: t.instanceOf(Set).optional(new Set()),
    });

    setup() {
        // Focus on the location on the list on mount and when clicking on the map marker.
        let lastDeps;
        const focusSelectedLocation = () => {
            const currentDeps = [this.props.locations, this.props.selectedLocationId];
            if (shallowEqual(currentDeps, lastDeps)) {
                return;
            }
            lastDeps = currentDeps;
            const selectedLocation = this.props.locations.find(
                (l) => String(l.id) === this.props.selectedLocationId
            );
            if (selectedLocation) {
                document
                    .getElementById(`location-${selectedLocation.id}`)
                    ?.focus({ preventScroll: true });
            }
        };
        onMounted(focusSelectedLocation);
        onPatched(focusSelectedLocation);
    }
}
