import { Component } from "@odoo/owl";
import { useFloorPlanStore } from "@pos_restaurant/app/hooks/use_floor_plan_store";

export class FloorPlanEditorNavBar extends Component {
    static template = "pos_restaurant.floor_editor.navbar";

    setup() {
        this.floorPlanStore = useFloorPlanStore();
    }

    async onSave() {
        await this.floorPlanStore.save();
    }

    async onDiscardChanges() {
        await this.floorPlanStore.discardChanges();
    }
}
