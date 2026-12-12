import { ActivityController } from "@mail/views/web/activity/activity_controller";
import { ActivityModel } from "@mail/views/web/activity/activity_model";
import { ActivityRenderer } from "@mail/views/web/activity/activity_renderer";

import { visitXML } from "@web/core/utils/xml";
import { extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { Field } from "@web/views/fields/field";
import { ViewPlugin, viewRegistry } from "@web/views/view_plugin";

/**
 * The activity view. A view that extends it, given as js_class, overrides its
 * statics, such as `Model`, `ControlPanel` or `SearchModel`.
 */
export class ActivityViewPlugin extends ViewPlugin {
    static type = "activity";
    static Controller = ActivityController;
    static Renderer = ActivityRenderer;
    static Model = ActivityModel;
    static searchMenuTypes = ["filter", "favorite"];

    modelParams() {
        const archInfo = this.archInfo();
        const { activeFields, fields } = extractFieldsFromArchInfo(archInfo, this.descr.fields);
        return {
            config: {
                activeFields,
                resModel: this.descr.resModel,
                fields,
            },
            limit: archInfo.limit || this.descr.limit,
        };
    }

    parseArch() {
        const { arch: xmlDoc, relatedModels: models, resModel: modelName } = this.descr;
        const jsClass = xmlDoc.getAttribute("js_class");
        const title = xmlDoc.getAttribute("string") ?? "";

        const fieldNodes = {};
        const templateDocs = {};
        const fieldNextIds = {};

        visitXML(xmlDoc, (node) => {
            if (node.hasAttribute("t-name")) {
                templateDocs[node.getAttribute("t-name")] = node;
                return;
            }

            if (node.tagName === "field") {
                const fieldInfo = Field.parseFieldNode(
                    node,
                    models,
                    modelName,
                    "activity",
                    jsClass
                );
                if (!(fieldInfo.name in fieldNextIds)) {
                    fieldNextIds[fieldInfo.name] = 0;
                }
                const fieldId = `${fieldInfo.name}_${fieldNextIds[fieldInfo.name]++}`;
                fieldNodes[fieldId] = fieldInfo;
                node.setAttribute("field_id", fieldId);
            }

            // Keep track of last update so images can be reloaded when they may have changed.
            if (node.tagName === "img") {
                const attSrc = node.getAttribute("t-att-src");
                if (
                    attSrc &&
                    /\bactivity_image\b/.test(attSrc) &&
                    !Object.values(fieldNodes).some((f) => f.name === "write_date")
                ) {
                    fieldNodes.write_date_0 = { name: "write_date", type: "datetime" };
                }
            }
        });
        return {
            fieldNodes,
            templateDocs,
            title,
        };
    }
}

viewRegistry.add("activity", ActivityViewPlugin);
