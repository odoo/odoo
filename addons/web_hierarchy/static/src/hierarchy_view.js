import { ViewPlugin, viewRegistry } from "@web/views/view_plugin";
import { HierarchyArchParser } from "./hierarchy_arch_parser";
import { HierarchyController } from "./hierarchy_controller";
import { HierarchyModel } from "./hierarchy_model";
import { HierarchyRenderer } from "./hierarchy_renderer";

/**
 * The hierarchy view. Its controller and the components below it get it with
 * `useView()`. A view that extends it, given as js_class, overrides the class
 * fields: `ArchParser`, `Model`, `Renderer` and `buttonTemplate`.
 */
export class HierarchyViewPlugin extends ViewPlugin {
    static type = "hierarchy";
    static Controller = HierarchyController;
    static searchMenuTypes = ["filter"];

    ArchParser = HierarchyArchParser;
    Model = HierarchyModel;
    Renderer = HierarchyRenderer;
    buttonTemplate = "web_hierarchy.HierarchyButtons";

    setup() {
        if (this.props.buttonTemplate) {
            this.buttonTemplate = this.props.buttonTemplate;
        }
    }

    parseArch() {
        const { arch, relatedModels, resModel } = this.props;
        return new this.ArchParser().parse(arch, relatedModels, resModel);
    }
}

viewRegistry.add("hierarchy", HierarchyViewPlugin);
