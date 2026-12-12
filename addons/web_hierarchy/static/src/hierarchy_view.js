import { exprToBoolean } from "@web/core/utils/strings";
import { visitXML } from "@web/core/utils/xml";
import { addFieldDependencies, extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { stringToOrderBy } from "@web/search/utils/order_by";
import { Field } from "@web/views/fields/field";
import { getActiveActions } from "@web/views/utils";
import { ViewPlugin, viewRegistry } from "@web/views/view_plugin";
import { HierarchyController } from "./hierarchy_controller";
import { HierarchyModel } from "./hierarchy_model";
import { HierarchyRenderer } from "./hierarchy_renderer";

/**
 * The hierarchy view. Its controller and the components below it get it with
 * `useView()`. A view that extends it, given as js_class, overrides the static
 * `Model` and `Renderer`, the `buttonTemplate` field, `parseArch` and
 * `modelParams`.
 */
export class HierarchyViewPlugin extends ViewPlugin {
    static type = "hierarchy";
    static Controller = HierarchyController;
    static Renderer = HierarchyRenderer;
    static Model = HierarchyModel;
    static searchMenuTypes = ["filter"];

    buttonTemplate = "web_hierarchy.HierarchyButtons";

    modelParams() {
        const archInfo = this.archInfo();
        const { parentFieldName, childFieldName } = archInfo;
        const { activeFields, fields } = extractFieldsFromArchInfo(archInfo, this.descr.fields);
        const additionalFields = [{ name: parentFieldName }];
        if (childFieldName) {
            additionalFields.push({ name: childFieldName });
        }
        addFieldDependencies(activeFields, fields, additionalFields);

        return {
            config: this.descr.state?.modelState?.config || {},
            resModel: this.descr.resModel,
            activeFields,
            defaultOrderBy: archInfo.defaultOrder,
            fields,
            parentFieldName,
            childFieldName,
        };
    }

    parseArch() {
        const { arch: xmlDoc, relatedModels: models, resModel: modelName } = this.descr;
        const archInfo = {
            activeActions: getActiveActions(xmlDoc),
            avatarField: null,
            label: null,
            defaultOrder: stringToOrderBy(xmlDoc.getAttribute("default_order") || null),
            draggable: false,
            parentFieldName: "parent_id",
            fieldNodes: {},
            templateDocs: {},
            xmlDoc,
        };
        const fieldNextIds = {};
        const fields = models[modelName].fields;

        visitXML(xmlDoc, (node) => {
            if (node.hasAttribute("t-name")) {
                archInfo.templateDocs[node.getAttribute("t-name")] = node;
                return;
            }
            if (node.tagName === "hierarchy") {
                if (node.hasAttribute("parent_field")) {
                    const parentFieldName = node.getAttribute("parent_field");
                    if (!(parentFieldName in fields)) {
                        throw new Error(`The parent field set (${parentFieldName}) is not defined in the model (${modelName}).`);
                    } else if (fields[parentFieldName].type !== "many2one") {
                        throw new Error(`Invalid parent field, it should be a Many2One field.`);
                    } else if (fields[parentFieldName].relation !== modelName) {
                        throw new Error(`Invalid parent field, the co-model should be same model than the current one (expected: ${modelName}).`);
                    }
                    archInfo.parentFieldName = parentFieldName;
                }
                if (node.hasAttribute("child_field")) {
                    const childFieldName = node.getAttribute("child_field");
                    if (!(childFieldName in fields)) {
                        throw new Error(`The child field set (${childFieldName}) is not defined in the model (${modelName}).`);
                    } else if (fields[childFieldName].type !== "one2many") {
                        throw new Error(`Invalid child field, it should be a One2Many field.`);
                    } else if (fields[childFieldName].relation !== modelName) {
                        throw new Error(`Invalid child field, the co-model should be same model than the current one (expected: ${modelName}).`);
                    }
                    archInfo.childFieldName = childFieldName;
                }
                if (node.hasAttribute("draggable")) {
                    archInfo.draggable = exprToBoolean(node.getAttribute("draggable"));
                }
                if (node.hasAttribute("avatar_field")) {
                    const avatarField = node.getAttribute("avatar_field");
                    if (!(avatarField in fields)) {
                        throw new Error(`The avatar field (${avatarField}) is not defined in the model (${modelName}).`);
                    }
                    archInfo.avatarField = avatarField;
                }
                if (node.hasAttribute("label")) {
                    archInfo.label = node.getAttribute("label");
                }
            } else if (node.tagName === "field") {
                const fieldInfo = Field.parseFieldNode(node, models, modelName, "hierarchy");
                const name = fieldInfo.name;
                if (!(name in fieldNextIds)) {
                    fieldNextIds[name] = 0;
                }
                const fieldId = `${name}_${fieldNextIds[name]++}`;
                archInfo.fieldNodes[fieldId] = fieldInfo;
                node.setAttribute("field_id", fieldId);
            }
        });

        const cardDoc = archInfo.templateDocs["hierarchy-box"];
        if (!cardDoc) {
            throw new Error("Missing 'hierarchy-box' template.");
        }

        return archInfo;
    }
}

viewRegistry.add("hierarchy", HierarchyViewPlugin);
