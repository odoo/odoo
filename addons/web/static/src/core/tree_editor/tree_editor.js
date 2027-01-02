import { Component, asyncComputed, onWillStart, t, usePlugin, useProps } from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { cloneTree, connector, isTree, TRUE_TREE } from "@web/core/tree_editor/condition_tree";
import {
    getDefaultValue,
    getValueEditorInfo,
} from "@web/core/tree_editor/tree_editor_value_editors";
import { getResModel } from "@web/core/tree_editor/utils";
import { areEquivalentTrees } from "@web/core/tree_editor/virtual_operators";
import { useService } from "@web/core/utils/hooks";
import { shallowEqual } from "@web/core/utils/objects";

export class TreeEditor extends Component {
    static template = "web.TreeEditor";
    static components = {
        Dropdown,
        DropdownItem,
        TreeEditor,
    };
    props = useProps({
        tree: t.object(),
        resModel: t.string(),
        update: t.function(),
        getDefaultCondition: t.function(),
        getPathEditorInfo: t.function(),
        getOperatorEditorInfo: t.function(),
        getDefaultOperator: t.function(),
        readonly: t.boolean().optional(false),
        isDebugMode: t.boolean().optional(),
        defaultConnector: t.selection(["&", "|"]).optional("&"),
        isSubTree: t.boolean().optional(false),
    });

    debugMode = usePlugin(DebugModePlugin);

    setup() {
        this.isTree = isTree;
        this.fieldService = useService("field");
        this.treeProcessor = useService("tree_processor");
        this.hasTouch = hasTouch();
        // the tree and its derived info are loaded together, so they never get out of sync
        this.info = asyncComputed(() => this.loadInfo());
        onWillStart(async () => {
            await this.info.currentPromise();
        });
    }

    async loadInfo() {
        // only props read before the first `await` are tracked
        const { defaultConnector, readonly, resModel, tree: propsTree } = this.props;
        let tree;
        if (this.previousTree && propsTree === this.previousPropsTree) {
            // tree prop unchanged: keep the local tree, the prop may not have the last edits yet
            tree = this.previousTree;
        } else {
            tree = cloneTree(propsTree);
            if (shallowEqual(tree, TRUE_TREE)) {
                tree = connector(defaultConnector);
            } else if (tree.type !== "connector") {
                tree = connector(defaultConnector, [tree]);
            }
            // equivalent tree from the parent: keep the local one (e.g. its virtual operators)
            if (this.previousTree && areEquivalentTrees(tree, this.previousTree)) {
                tree = this.previousTree;
            }
        }
        this.previousPropsTree = propsTree;
        this.previousTree = tree;

        const [fieldDefs, getFieldInfo] = await Promise.all([
            this.fieldService.loadFields(resModel),
            this.treeProcessor.makeGetFieldInfo(resModel, tree),
        ]);
        return {
            tree,
            readonly,
            getFieldInfo,
            // read after `await` on purpose: function props are stable, no need to track them
            defaultCondition: this.props.getDefaultCondition(fieldDefs),
            getConditionDescription: readonly
                ? await this.treeProcessor.makeGetConditionDescription(resModel, tree)
                : null,
        };
    }

    get tree() {
        return this.info()?.tree;
    }

    /**
     * Readonly mode the info was loaded for. Use it instead of `props.readonly`,
     * which can change before the matching info (condition descriptions) is loaded.
     */
    get readonly() {
        return this.info()?.readonly;
    }

    get defaultCondition() {
        return this.info()?.defaultCondition;
    }

    getFieldInfo(path) {
        return this.info()?.getFieldInfo(path) || {};
    }

    getFieldDef(path) {
        return this.getFieldInfo(path).fieldDef;
    }

    getConditionDescription(node) {
        return this.info().getConditionDescription(node);
    }

    get className() {
        return `${this.readonly ? "o_read_mode" : "o_edit_mode"}`;
    }

    get isDebugMode() {
        return this.props.isDebugMode !== undefined
            ? this.props.isDebugMode
            : this.debugMode.isActive();
    }

    notifyChanges() {
        this.props.update(this.tree);
    }

    _updateConnector(node) {
        node.value = node.value === "&" ? "|" : "&";
        node.negate = false;
    }

    updateConnector(node) {
        this.updateNode(node, () => this._updateConnector(node));
    }

    _updateComplexCondition(node, value) {
        node.value = value;
    }

    updateComplexCondition(node, value) {
        this.updateNode(node, () => this._updateComplexCondition(node, value));
    }

    makeCondition(parent, condition) {
        condition ||= parent.children.findLast((c) => c.type === "condition");
        return cloneTree(condition || this.defaultCondition);
    }

    _addNewCondition(parent, node) {
        if (node) {
            const index = parent.children.indexOf(node);
            parent.children.splice(index + 1, 0, this.makeCondition(parent, node));
        } else {
            parent.children.push(this.makeCondition(parent));
        }
    }

    addNewCondition(parent, node) {
        this.updateNode(parent, () => this._addNewCondition(parent, node));
    }

    _addNewConnector(parent, node) {
        const index = parent.children.indexOf(node);
        const nextConnector = parent.value === "&" ? "|" : "&";
        parent.children.splice(
            index + 1,
            0,
            connector(nextConnector, [this.makeCondition(parent, node)])
        );
    }

    addNewConnector(parent, node) {
        this.updateNode(parent, () => this._addNewConnector(parent, node));
    }

    _delete(ancestors, node) {
        if (ancestors.length === 0) {
            return;
        }
        const parent = ancestors.at(-1);
        const index = parent.children.indexOf(node);
        parent.children.splice(index, 1);
        ancestors = ancestors.slice(0, ancestors.length - 1);
        if (parent.children.length === 0) {
            this._delete(ancestors, parent);
        }
    }

    delete(ancestors, node) {
        const upperNode = ancestors[0] || node;
        this.updateNode(upperNode, () => this._delete(ancestors, node));
    }

    getResModel(node) {
        const fieldDef = this.getFieldDef(node.path);
        const resModel = getResModel(fieldDef);
        return resModel;
    }

    getPathEditorInfo() {
        return this.props.getPathEditorInfo(this.props.resModel, this.defaultCondition);
    }

    getOperatorEditorInfo(node) {
        const fieldDef = this.getFieldDef(node.path);
        return this.props.getOperatorEditorInfo(fieldDef);
    }

    getValueEditorInfo(node) {
        const { fieldDef, resModel } = this.getFieldInfo(node.path);
        return getValueEditorInfo(fieldDef, node.operator, { resModel });
    }

    async _updatePath(node, path) {
        const { fieldDef } = await this.fieldService.loadFieldInfo(this.props.resModel, path);
        node.path = path;
        node.negate = false;
        node.operator = this.props.getDefaultOperator(fieldDef);
        node.value = getDefaultValue(fieldDef, node.operator);
        node.isProperty = fieldDef?.is_property;
    }

    async updatePath(node, path) {
        this.updateNode(node, () => this._updatePath(node, path));
    }

    _updateLeafOperator(node, operator, negate) {
        const fieldDef = this.getFieldDef(node.path);
        // a range is meaningless for any other operator (e.g. "in" would
        // interpret its bounds as a list of values)
        const value = node.operator === "between" && operator !== "between" ? null : node.value;
        node.negate = negate;
        node.operator = operator;
        node.value = getDefaultValue(fieldDef, operator, value);
    }

    updateLeafOperator(node, operator, negate) {
        this.updateNode(node, () => this._updateLeafOperator(node, operator, negate));
    }

    _updateLeafValue(node, value) {
        node.value = value;
    }

    updateLeafValue(node, value) {
        this.updateNode(node, () => this._updateLeafValue(node, value));
    }

    async updateNode(node, operation) {
        const previousNode = cloneTree(node);
        await operation();
        if (areEquivalentTrees(node, previousNode)) {
            // no interesting changes for parent
            // this means that the parent might not render the domain selector
            // but we need to udpate editors
            this.info.refresh();
            await this.info.currentPromise();
        }
        this.notifyChanges();
    }

    highlightNode(target) {
        const nodeEl = target.closest(".o_tree_editor_node");
        nodeEl.classList.toggle("o_hovered_button");
    }
}
