import { useLayoutEffect } from "@web/owl2/utils";
import { Location } from "../location/location";
import { Component, onMounted, t, useProps } from "@odoo/owl";
import { LOCATION_LIST } from "../utils";

export class LocationList extends Component {
    static components = { Location };
    static template = "website.locationSelector.locationList";
    props = useProps({
        hideOffscreenLocations: t.boolean().optional(false),
        hoveredLocationId: t.function().optional(),
        locations: LOCATION_LIST,
        selectedLocationId: t.string(),
        readonly: t.boolean().optional(false),
        setSelectedLocation: t.function(),
        showDetails: t.boolean().optional(false),
        showEmail: t.boolean().optional(false),
        showImage: t.boolean().optional(false),
        showIndexes: t.boolean().optional(true),
        showPhone: t.boolean().optional(false),
        showPinIndicator: t.boolean().optional(true),
        showWebsite: t.boolean().optional(false),
        validateSelection: t.function().optional(),
        viewOnMap: t.function().optional(),
        visibleLocations: t.instanceOf(Set).optional(new Set()),
    });

    /**
     * Move to the previous or next location with the arrow keys.
     *
     * @param {KeyboardEvent} ev
     * @return {void}
     */
    onKeydown(ev) {
        const offset = { ArrowUp: -1, ArrowDown: 1 }[ev.key];
        if (!offset || ev.target.name !== "location_name") {
            return;
        }
        ev.preventDefault();
        const names = [...ev.currentTarget.querySelectorAll("[name='location_name']")];
        const next = names[names.indexOf(ev.target) + offset];
        next?.focus();
        next?.click();
    }

    setup() {
        onMounted(() => {
            document.getElementById(`location-${this.props.selectedLocationId}`)?.focus({ preventScroll: true });
        });

        // Focus on the location on the list when clicking on the map marker.
        useLayoutEffect(
            (locations, selectedLocationId) => {
                const selectedLocation = locations.find((l) => String(l.id) === selectedLocationId);
                if (selectedLocation) {
                    document.getElementById(`location-${selectedLocation.id}`)?.focus({ preventScroll: true });
                }
            },
            () => [this.props.locations, this.props.selectedLocationId]
        );
    }
}
