import {
    LocationSchedule,
    getTodayStatus,
} from "@website/components/location_selector/location_schedule/location_schedule";
import { Component, t, useProps } from "@odoo/owl";
import { getFullAddress } from "../utils";

export class Location extends Component {
    static components = { LocationSchedule };
    static template = "website.locationSelector.location";
    props = useProps({
        additionalData: t.object().optional(),
        id: t.string(),
        number: t.or([t.number(), t.string()]),
        name: t.string(),
        street: t.string(),
        city: t.string(),
        zipCode: t.string(),
        showImage: t.boolean().optional(false),
        image: t.string().optional(),
        openingHours: t.record(t.array(t.string()).optional()).optional({}),
        phone: t.or([t.string(), t.literal(false)]).optional(),
        email: t.or([t.string(), t.literal(false)]).optional(),
        website: t.or([t.string(), t.literal(false)]).optional(),
        showDetails: t.boolean().optional(false),
        showPhone: t.boolean().optional(false),
        showEmail: t.boolean().optional(false),
        showWebsite: t.boolean().optional(false),
        isSelected: t.boolean(),
        showSelectedBorder: t.boolean().optional(true),
        hoveredLocationId: t.function().optional(),
        setSelectedLocation: t.function(),
        validateSelection: t.function().optional(),
        viewOnMap: t.function().optional(),
        readonly: t.boolean().optional(false),
        showPinIndicator: t.boolean().optional(true),
    });

    /**
     * Get the street, the zip code and the city on a single line.
     *
     * @return {String} The full address.
     */
    get fullAddress() {
        return getFullAddress({
            street: this.props.street,
            zip_code: this.props.zipCode,
            city: this.props.city,
        });
    }

    get hasOpeningHours() {
        return Object.keys(this.props.openingHours).length > 0;
    }

    get isHovered() {
        return !this.props.readonly && this.props.hoveredLocationId?.() === this.props.id;
    }

    get todayStatus() {
        return getTodayStatus(this.props.openingHours);
    }

    /**
     * Choose this location with [Enter] when it can be confirmed, instead of
     * only selecting it.
     *
     * @param {KeyboardEvent} ev
     * @return {void}
     */
    onNameKeydown(ev) {
        if (ev.key === "Enter" && this.props.validateSelection) {
            ev.preventDefault();
            this.chooseLocation();
        }
    }

    /**
     * Select this location and confirm it.
     *
     * @return {void}
     */
    async chooseLocation() {
        this.props.setSelectedLocation(this.props.id);
        await this.props.validateSelection();
    }
}
