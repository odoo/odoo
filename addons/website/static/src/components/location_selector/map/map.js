/*global L*/

import { Component, signal, t, useOnChange, useProps } from "@odoo/owl";
import { renderToString } from "@web/core/utils/render";
import { isMacOS } from "@web/core/browser/feature_detection";
import { useThrottleForAnimation } from "@web/core/utils/timing";
import { _t } from "@web/core/l10n/translation";
import { getFullAddress, LOCATION_LIST } from "../utils";

const OSM_MAX_ZOOM = 19;

export class Map extends Component {
    static template = "website.locationSelector.map";
    props = useProps({
        locations: LOCATION_LIST,
        selectedLocationId: t.or([t.string(), t.literal(false)]),
        setSelectedLocation: t.function(),
        pressControlToZoom: t.boolean().optional(),
        setVisibleLocations: t.function().optional(),
        showDetailsTooltip: t.boolean(),
        showIndexes: t.boolean(),
        showEmail: t.boolean().optional(),
        showPhone: t.boolean().optional(),
        showWebsite: t.boolean().optional(),
        showLocationNameOnMarkerHover: t.boolean().optional(),
        singleLineAddress: t.boolean().optional(false),
        mapZoom: t.string(),
    });

    mapRef = signal.ref();

    setup() {
        this.leafletMap = null;
        this.markers = [];

        const boundWheelHandler = useThrottleForAnimation(this.wheelEventHandler.bind(this));

        // Create the map.
        useOnChange(
            () => [this.mapRef()],
            (mapEl) => {
                if (!mapEl) {
                    return;
                }
                this.leafletMap = L.map(mapEl, {
                    zoom: parseInt(this.props.mapZoom),
                });

                this.leafletMapContainer = this.leafletMap.getContainer();

                this.leafletMap.attributionControl.setPrefix(
                    '<a href="https://leafletjs.com" title="A JavaScript library for interactive maps">Leaflet</a>'
                );

                L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
                    maxZoom: OSM_MAX_ZOOM,
                    attribution:
                        "&copy; <a href='http://www.openstreetmap.org/copyright'>OpenStreetMap</a>",
                }).addTo(this.leafletMap);

                this.leafletMap.addEventListener("moveend", () => {
                    this.props.setVisibleLocations?.(this.getVisibleMarks(this.leafletMap));
                });

                if (this.props.pressControlToZoom) {
                    mapEl.dataset.zoomDisabledText = isMacOS()
                        ? _t("Hold ⌘ and scroll to zoom")
                        : _t("Hold Ctrl and scroll to zoom");
                    this.leafletMap.scrollWheelZoom.disable();
                    this.leafletMapContainer.addEventListener("wheel", boundWheelHandler);
                }

                this.resizeObserver = new ResizeObserver(() => {
                    this.leafletMap.invalidateSize();
                });
                this.resizeObserver.observe(this.leafletMapContainer);

                return () => {
                    this.resizeObserver.disconnect();
                    this.leafletMapContainer.removeEventListener("wheel", boundWheelHandler);
                    clearTimeout(this.zoomDisabledWarning);
                    // `remove` destroys the map and clears all related event listeners
                    this.leafletMap.remove();
                };
            }
        );

        // Update the size of the map.
        useOnChange(
            () => [this.mapRef(), this.props.locations],
            (mapEl) => {
                if (mapEl) {
                    this.leafletMap.invalidateSize();
                }
            }
        );

        // Update the markers and center the map on the selected location.
        useOnChange(
            () => [this.mapRef(), this.props.locations, this.props.selectedLocationId],
            (mapEl, locations, selectedLocationId) => {
                if (!mapEl) {
                    return;
                }
                this.addMarkers(locations);
                const selectedLocation = locations.find((l) => String(l.id) === selectedLocationId);
                if (selectedLocation) {
                    // Center the Map.
                    this.leafletMap.panTo([selectedLocation.latitude, selectedLocation.longitude], {
                        animate: true,
                    });
                }
                return () => {
                    this.removeMarkers();
                };
            }
        );
    }

    wheelEventHandler(e) {
        if (e.metaKey || e.ctrlKey) {
            e.preventDefault();
            this.mapRef().classList.remove("map_zoom_disabled");
            this.leafletMap.scrollWheelZoom.enable();
            clearTimeout(this.zoomDisabledWarning);
        } else {
            this.leafletMap.scrollWheelZoom.disable();
            this.mapRef().classList.add("map_zoom_disabled");
            if (!this.zoomDisabledWarning) {
                this.zoomDisabledWarning = setTimeout(() => {
                    this.mapRef().classList.remove("map_zoom_disabled");
                    this.zoomDisabledWarning = null;
                }, 3000);
            }
        }
    }

    /**
     * Add the markers of the closest locations on the map.
     * Binds events to the created markers.
     *
     * @param {Array} locations - The list of locations to display on the map.
     * @return {void}
     */
    addMarkers(locations) {
        for (const loc of locations) {
            const isSelected = String(loc.id) === this.props.selectedLocationId;
            // Icon creation
            const iconInfo = {
                className: isSelected
                    ? "o_location_selector_marker_icon_selected"
                    : "o_location_selector_marker_icon",
                html: renderToString("website.locationSelector.map.marker", {
                    number: this.props.showIndexes && locations.indexOf(loc) + 1,
                }),
                iconSize: [30, 40],
                iconAnchor: [15, 40],
            };

            const marker = L.marker([loc.latitude, loc.longitude], {
                icon: L.divIcon(iconInfo),
                title: this.props.showLocationNameOnMarkerHover
                    ? loc.name
                    : locations.indexOf(loc) + 1,
            });
            marker.id = locations.indexOf(loc) + 1;

            // By default, the marker's zIndex is based on its latitude. This ensures the selected
            // marker is always displayed on top of all others.
            if (isSelected) {
                marker.setZIndexOffset(100);
                if (this.props.showDetailsTooltip) {
                    marker.bindTooltip(
                        renderToString("website.locationSelector.map.tooltip", {
                            location: loc,
                            fullAddress: getFullAddress(loc),
                            singleLineAddress: this.props.singleLineAddress,
                            showEmail: this.props.showEmail,
                            showPhone: this.props.showPhone,
                            showWebsite: this.props.showWebsite,
                        }),
                        {
                            direction: "bottom",
                            interactive: "true",
                            permanent: "true",
                        }
                    );
                }
            }

            marker.addTo(this.leafletMap);
            marker.addEventListener("click", () => {
                this.props.setSelectedLocation(loc.id);
            });

            this.markers.push(marker);
        }
    }

    /**
     * Remove the markers from the map and empty the markers array.
     *
     * @return {void}
     */
    removeMarkers() {
        for (const marker of this.markers) {
            marker.removeEventListener();
            marker.unbindTooltip();
            this.leafletMap.removeLayer(marker);
        }
        this.markers = [];
    }

    /**
     * Find the selected location based on its id.
     *
     * @return {Object} The selected location.
     */
    get selectedLocation() {
        return this.props.locations.find((l) => String(l.id) === this.props.selectedLocationId);
    }

    /**
     * Find the locations placed outside the portion of the map currently in view.
     *
     * @return {Array} The list of hidden markers
     */
    getVisibleMarks() {
        const map = this.leafletMap;
        const visibleMarks = [];
        map.eachLayer(function (layer) {
            if (layer instanceof L.Marker) {
                if (map.getBounds().contains(layer.getLatLng())) {
                    visibleMarks.push(String(layer.id));
                }
            }
        });
        return visibleMarks;
    }
}
