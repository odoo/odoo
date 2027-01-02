import { patch } from "@web/core/utils/patch";
import { BomOverviewControlPanel } from "@mrp/components/bom_overview_control_panel/mrp_bom_overview_control_panel";

patch(BomOverviewControlPanel.prototype, {
    get subcontractorItems() {
        return this.props.data.subcontractors.map((subcontractor) => ({
            label: subcontractor.name,
            class: { selected: subcontractor.id === this.props.data.subcontracting.partner_id },
            onSelected: () =>
                this.env.overviewBus.trigger("change-subcontractor", subcontractor.id),
        }));
    },
});
