import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { MrpProductionListRenderer } from "./mrp_production_list_renderer";
import { MrpProductionModel } from "./mrp_production_model";

registry.category("views").add("mrp_production_list", {
    ...listView,
    Model: MrpProductionModel,
    Renderer: MrpProductionListRenderer,
});
