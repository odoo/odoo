import { onWillStart, useOnChange } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { exprToBoolean } from "@web/core/utils/strings";
import { visitXML } from "@web/core/utils/xml";
import { addFieldDependencies, extractFieldsFromArchInfo } from "@web/model/relational_model/utils";
import { useEnv } from "@web/owl2/utils";
import { stringToOrderBy } from "@web/search/utils/order_by";
import { SEARCH_KEYS } from "@web/search/with_search/with_search";
import { Field } from "@web/views/fields/field";
import { getActiveActions } from "@web/views/utils";
import { ViewPlugin, viewRegistry } from "@web/views/view_plugin";
import { HierarchyController } from "./hierarchy_controller";
import { HierarchyModel } from "./hierarchy_model";
import { HierarchyRenderer } from "./hierarchy_renderer";

/**
 * The hierarchy view. Its controller and the components below it get it with
 * `useView()`. A view that extends it, given as js_class, overrides the static
 * `Model` and `Renderer`, the `buttonTemplate` field and `parseArch`.
 *
 * It creates the model of the view and loads it before the controller is
 * created, and loads it again when the search changes.
 */
export class HierarchyViewPlugin extends ViewPlugin {
    static type = "hierarchy";
    static Controller = HierarchyController;
    static Renderer = HierarchyRenderer;
    static Model = HierarchyModel;
    static searchMenuTypes = ["filter"];

    buttonTemplate = "web_hierarchy.HierarchyButtons";

    setup() {
        if (this.props.buttonTemplate) {
            this.buttonTemplate = this.props.buttonTemplate;
        }

        const archInfo = this.archInfo();
        const { parentFieldName, childFieldName } = archInfo;
        const { activeFields, fields } = extractFieldsFromArchInfo(archInfo, this.props.fields);
        const additionalFields = [{ name: parentFieldName }];
        if (childFieldName) {
            additionalFields.push({ name: childFieldName });
        }
        addFieldDependencies(activeFields, fields, additionalFields);

        const { Model } = /** @type {typeof HierarchyViewPlugin} */ (this.constructor);
        const services = {};
        for (const key of Model.services) {
            services[key] = useService(key);
        }
        services.orm ||= useService("orm");
        /** @type {HierarchyModel} */
        this.model = new Model(
            useEnv(),
            {
                config: this.props.state?.modelState?.config || {},
                resModel: this.props.resModel,
                activeFields,
                defaultOrderBy: archInfo.defaultOrder,
                fields,
                parentFieldName,
                childFieldName,
            },
            services
        );

        const getSearchParams = () =>
            Object.fromEntries(SEARCH_KEYS.map((key) => [key, this.props[key]]));
        onWillStart(async () => {
            await this.model.load(getSearchParams());
            this.model.whenReady.resolve();
        });
        useOnChange(
            () => SEARCH_KEYS.map((key) => this.props[key]),
            async () => {
                await this.model.load(getSearchParams());
                // render the view with the new data
                this.model.bus.trigger("update");
            },
            { initialRun: false }
        );
    }

    parseArch() {
        const { arch: xmlDoc, relatedModels: models, resModel: modelName } = this.props;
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
