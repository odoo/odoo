import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { reposition } from "@web/core/position/utils";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";
import { useSortable } from "@web/core/utils/sortable_owl";
import { exprToBoolean, uuid } from "@web/core/utils/strings";
import { standardFieldProps } from "../standard_field_props";
import { PropertyDefinition } from "./property_definition";
import { PropertyValue } from "./property_value";

import {
    Component,
    onMounted,
    onPatched,
    onWillStart,
    onWillUpdateProps,
    proxy,
    signal,
    t,
    useEffect,
    useProps,
} from "@odoo/owl";
import { deepCopy } from "@web/core/utils/objects";

export const propertiesFieldProps = {
    ...standardFieldProps,
    context: t.object().optional(),
    columns: t.customValidator(t.number(), (columns) => [1, 2].includes(columns)).optional(),
    editMode: t.boolean().optional(),
};

export class PropertiesField extends Component {
    static template = "web.PropertiesField";
    static components = {
        Dropdown,
        DropdownItem,
        PropertyDefinition,
        PropertyValue,
    };
    props = useProps(propertiesFieldProps);

    setup() {
        this.notification = useService("notification");
        this.orm = useService("orm");
        this.dialogService = useService("dialog");
        this.popover = usePopover(PropertyDefinition, {
            closeOnClickAway: this.checkPopoverClose,
            popoverClass: "o_property_field_popover",
            position: "right",
            onClose: () => this.onCloseCurrentPopover?.(),
            fixedPosition: true,
            arrow: false,
            setActiveElement: false, // make tag navigation work when adding a tag property
            closeOnEscape: false,
        });
        this.propertiesRef = signal.ref();
        this.uiService = useService("ui");
        // values sent to the record, but not applied yet
        this.pendingValues = {};

        let currentResId;
        useEffect(() => {
            if (currentResId !== this.props.record.resId) {
                currentResId = this.props.record.resId;
                this._saveInitialPropertiesValues();
            }
        });

        const field = this.props.record.fields[this.props.name];
        this.definitionRecordField = field.definition_record;

        this.state = proxy({
            canChangeDefinition: false,
            isInEditMode: this.env.propertiesState?.editable || false,
            isDragging: false,
            isPopoverOpen: false,
        });

        // Properties can be added from the cog menu of the form controller
        if (this.env.config?.viewType === "form") {
            useBus(this.env.model.bus, "PROPERTY_FIELD:EDIT", async (ev) => {
                if (!ev.detail.editable) {
                    this.setEditMode(false);
                    return;
                }

                if (this.props.readonly || this.state.isInEditMode) {
                    return;
                }
                let canChangeDefinition = this.state.canChangeDefinition;
                if (!canChangeDefinition) {
                    canChangeDefinition = await this.checkDefinitionWriteAccess();
                    if (!canChangeDefinition) {
                        this.notification.add(this._getPropertyEditWarningText(), {
                            type: "warning",
                        });
                    }
                }
                const isInEditMode = canChangeDefinition && !this.props.readonly;
                this.state.canChangeDefinition = !!canChangeDefinition;
                this.setEditMode(isInEditMode);
                if (isInEditMode && this.propertiesList.length === 0) {
                    this.onPropertyCreate();
                }
            });
        }

        onWillStart(async () => {
            if (this.props.readonly || !this.props.editMode) {
                return;
            }
            this.checkDefinitionWriteAccess().then((canChangeDefinition) => {
                if (canChangeDefinition) {
                    this.state.canChangeDefinition = true;
                    this.setEditMode(!this.props.readonly);
                }
            });
        });

        useEffect(() => {
            // subscribe to the definition record changing, and to the edit mode
            // being turned on after this setup (a subclass may force it)
            void this.props.record.data[this.definitionRecordField];
            const isEditable =
                !this.props.readonly && (this.state.isInEditMode || this.props.editMode);
            if (!isEditable) {
                return;
            }
            this.checkDefinitionWriteAccess().then((canChangeDefinition) => {
                this.state.canChangeDefinition = !!canChangeDefinition;
                const editable =
                    canChangeDefinition &&
                    !this.props.readonly &&
                    (this.state.isInEditMode || this.props.editMode);
                this.setEditMode(editable);
            });
        });

        onWillUpdateProps(async (nextProps) => {
            if (nextProps.readonly && !this.props.readonly) {
                this.setEditMode(false);
            }
            if (
                !nextProps.readonly &&
                (this.props.readonly || (nextProps.editMode && !this.props.editMode))
            ) {
                let canChangeDefinition = this.state.canChangeDefinition;
                if (!canChangeDefinition) {
                    canChangeDefinition = await this.checkDefinitionWriteAccess();
                }
                this.state.canChangeDefinition = !!canChangeDefinition;
                const editable =
                    canChangeDefinition &&
                    !nextProps.readonly &&
                    (this.state.isInEditMode || nextProps.editMode);
                this.setEditMode(editable);
            }
        });

        onMounted(() => {
            this._openPendingPropertyDefinition();
            this._movePopoverIfNeeded();
        });
        onPatched(() => {
            this._openPendingPropertyDefinition();
            this._movePopoverIfNeeded();
        });

        // sort properties
        useSortable({
            enable: () => !this.props.readonly && this.state.canChangeDefinition,
            ref: this.propertiesRef,
            handle: ".o_field_property_label [data-icon='drag_indicator']",
            // on mono-column layout, allow to move before a separator to make the usage more fluid
            elements:
                this.renderedColumnsCount === 1
                    ? "*:is(.o_property_field, .o_field_property_group_label)"
                    : ".o_property_field",
            groups: ".o_property_group",
            connectGroups: true,
            cursor: "grabbing",
            onDragStart: ({ element, group }) => {
                this.state.isDragging = true;
                this.propertiesRef().classList.add("o_property_dragging");
                element.classList.add("o_property_drag_item");
                group.classList.add("o_property_drag_group");
                // without this, if we edit a char property, move it,
                // the change will be reset when we drop the property
                document.activeElement.blur();
            },
            onDrop: async ({ parent, element, next, previous }) => {
                const from = element.getAttribute("property-name");
                let to = previous && previous.getAttribute("property-name");
                let moveBefore = false;
                if (!to && next) {
                    // we move the element at the first position inside a group
                    // or at the first position of a column
                    if (next.classList.contains("o_field_property_group_label")) {
                        // mono-column layout, move before the separator
                        next = next.closest(".o_property_group");
                    }
                    to = next.getAttribute("property-name");
                    moveBefore = !!to;
                }
                if (!to) {
                    // we move in an empty group or outside of the DOM element
                    // move the element at the end of the group
                    const groupName = parent.getAttribute("property-name");
                    const group = this.groupedPropertiesList.find(
                        (group) => group.name === groupName
                    );
                    if (!group) {
                        to = null;
                        moveBefore = false;
                    } else {
                        to = group.elements.length ? group.elements.at(-1).name : groupName;
                    }
                }
                await this.onPropertyMoveTo(from, to, moveBefore);
            },
            onDragEnd: ({ element }) => {
                this.state.isDragging = false;
                this.propertiesRef().classList.remove("o_property_dragging");
                element.classList.remove("o_property_drag_item");
                const targetGroup = this.propertiesRef().querySelector(".o_property_drag_group");
                if (targetGroup) {
                    targetGroup.classList.remove("o_property_drag_group");
                }
            },
            onGroupEnter: ({ group }) => {
                group.classList.add("o_property_drag_group");
                this._toggleSeparators([group.getAttribute("property-name")], false);
            },
            onGroupLeave: ({ group }) => {
                group.classList.remove("o_property_drag_group");
            },
        });

        // sort group of properties
        useSortable({
            enable: () => !this.props.readonly && this.state.canChangeDefinition,
            ref: this.propertiesRef,
            handle: ".o_field_property_group_label [data-icon='drag_indicator']",
            elements: ".o_property_group:not([property-name=''])",
            cursor: "grabbing",
            onDragStart: ({ element }) => {
                this.state.isDragging = true;
                this.propertiesRef().classList.add("o_property_dragging");
                element.classList.add("o_property_drag_item");
                document.activeElement.blur();
            },
            onDrop: async ({ element, previous }) => {
                const from = element.getAttribute("property-name");
                const to = previous && previous.getAttribute("property-name");
                await this.onGroupMoveTo(from, to);
            },
            onDragEnd: ({ element }) => {
                this.state.isDragging = false;
                this.propertiesRef().classList.remove("o_property_dragging");
                element.classList.remove("o_property_drag_item");
            },
        });
    }

    /* --------------------------------------------------------
     * Public methods / Getters
     * -------------------------------------------------------- */

    get displayAddPropertyButton() {
        return !this.state.isDragging && !this.state.isPopoverOpen;
    }

    /**
     * Return the number of columns we have to render
     * (The properties can be split in many column,
     * to follow the layout of the form view)
     *
     * @returns {object}
     */
    get renderedColumnsCount() {
        return this.uiService.isSmall ? 1 : this.props.columns;
    }

    /**
     * Return the current properties value.
     *
     * Make a deep copy of this properties values, so when we will modify it
     * in the events, we won't re-use same object (can lead to issue, e.g. if we
     * discard a form view, we should be able to restore the old props).
     *
     * @returns {array}
     */
    get propertiesList() {
        return (this.props.record.data[this.props.name] || [])
            .filter((definition) => !definition.definition_deleted)
            .map((definition) => ({ ...definition }));
    }

    // for overrides
    get additionalPropertyDefinitionProps() {
        return {};
    }

    /**
     * Return the current properties value splitted in multiple groups/columns.
     * Each properties are splitted in groups, thanks to the separators, and
     * groups are splitted in columns (the columns property is the number of groups
     * we have on a row).
     *
     * The groups are created with the separators (special type of property) so
     * the order mater in the group creation.
     *
     * @returns {Array<Array>}
     */
    get groupedPropertiesList() {
        const propertiesList = this.propertiesList;
        // default invisible group
        const groupedProperties =
            propertiesList[0]?.type !== "separator"
                ? [{ title: null, name: null, elements: [], invisibleLabel: true }]
                : [];

        propertiesList.forEach((property) => {
            if (property.type === "separator") {
                groupedProperties.push({
                    title: property.string,
                    name: property.name,
                    elements: [],
                    isFolded: this._isFolded(property),
                    hidden: property.hidden,
                });
            } else {
                groupedProperties.at(-1).elements.push(property);
            }
        });

        if (groupedProperties.length === 1) {
            // only one group, split this group in the columns to take the entire width
            const invisibleLabel = propertiesList[0]?.type !== "separator";
            groupedProperties[0].elements = [];
            groupedProperties[0].invisibleLabel = invisibleLabel;
            for (let col = 1; col < this.renderedColumnsCount; ++col) {
                groupedProperties.push({
                    title: null,
                    name: null,
                    columnSeparator: true,
                    elements: [],
                    invisibleLabel: true,
                });
            }
            const properties = propertiesList.filter((property) => property.type !== "separator");
            properties.forEach((property, index) => {
                const columnIndex = Math.floor(
                    (index * this.renderedColumnsCount) / properties.length
                );
                groupedProperties[columnIndex].elements.push(property);
            });
        }

        return groupedProperties;
    }

    /**
     * Return the id of the definition record.
     *
     * @returns {integer}
     */
    get definitionRecordId() {
        return this.props.record.data[this.definitionRecordField].id;
    }

    /**
     * Return the model of the definition record.
     *
     * @returns {string}
     */
    get definitionRecordModel() {
        return this.props.record.fields[this.definitionRecordField].relation;
    }

    /**
     * Return true if we should close the popover containing the
     * properties definition based on the target received.
     *
     * If we edit the datetime, it will open a popover with the date picker
     * component, but this component won't be a child of the current popover.
     * So when we will click on it to select a date, it will close the definition
     * popover. It's the same for other similar components (many2one modal, etc).
     *
     * @param {HTMLElement} target
     * @returns {boolean}
     */
    checkPopoverClose(target) {
        if (target.closest(".o_datetime_picker")) {
            // selected a datetime, do not close the definition popover
            return false;
        }

        if (target.closest(".modal")) {
            // close a many2one modal
            return false;
        }

        if (target.closest(".o_tag_popover")) {
            // tag color popover
            return false;
        }

        if (target.closest(".o_model_field_selector_popover")) {
            // domain selector
            return false;
        }

        return true;
    }

    /**
     * Generate an unique ID to be used in the DOM.
     *
     * @returns {string}
     */
    generateUniqueDomID() {
        return `property_${uuid()}`;
    }

    /**
     * Generate a new property name.
     *
     * @returns {string}
     */
    generatePropertyName(propertyType) {
        let name = uuid();
        if (propertyType === "html") {
            name = `${name}_html`;
        }
        return name;
    }

    /* --------------------------------------------------------
     * Event handlers
     * -------------------------------------------------------- */

    /**
     * Move a property after the target property.
     *
     * @param {string} propertyName
     * @param {string} toPropertyName, the target property
     *  (null if we move the property to the first index)
     */
    async onPropertyMoveTo(propertyName, toPropertyName, moveBefore) {
        const propertiesValues = this.propertiesList || [];

        let fromIndex = propertiesValues.findIndex((property) => property.name === propertyName);
        let toIndex = propertiesValues.findIndex((property) => property.name === toPropertyName);
        const columnSize = Math.ceil(propertiesValues.length / this.renderedColumnsCount);

        // if we have no separator at first, we might want to create some
        // to keep the initial column separation (only if needed, if we move properties
        // inside the same column we do nothing)
        if (
            this.renderedColumnsCount > 1 &&
            !propertiesValues.some((p, index) => index !== 0 && p.type === "separator") &&
            Math.floor(fromIndex / columnSize) !== Math.floor(toIndex / columnSize)
        ) {
            const newSeparators = [];
            for (let col = 0; col < this.renderedColumnsCount; ++col) {
                const separatorIndex = columnSize * col + newSeparators.length;

                if (propertiesValues[separatorIndex]?.type === "separator") {
                    newSeparators.push(propertiesValues[separatorIndex].name);
                    continue;
                }
                const newSeparator = {
                    type: "separator",
                    string: _t("Group %s", col + 1),
                    name: this.generatePropertyName("separator"),
                };
                newSeparators.push(newSeparator.name);
                propertiesValues.splice(separatorIndex, 0, newSeparator);
            }
            await this._toggleSeparators(newSeparators, false);
            toPropertyName = toPropertyName || propertiesValues.at(-1).name;

            // indexes might have changed
            fromIndex = propertiesValues.findIndex((property) => property.name === propertyName);
            toIndex = propertiesValues.findIndex((property) => property.name === toPropertyName);
        }

        if (moveBefore) {
            toIndex--;
        }
        if (toIndex < fromIndex) {
            // the first splice operation will change the index
            toIndex++;
        }
        propertiesValues.splice(toIndex, 0, propertiesValues.splice(fromIndex, 1)[0]);
        if (!this._isPropertyDefinitionWidget()) {
            propertiesValues[0].definition_changed = true;
        }
        this.props.record.update({ [this.props.name]: propertiesValues });
    }

    /**
     * Move a group of properties after the target group.
     *
     * @param {string} propertyName
     * @param {string} toPropertyName, the target group (separator)
     *  (null if we move the group to the first index)
     */
    onGroupMoveTo(propertyName, toPropertyName) {
        const propertiesValues = this.propertiesList || [];
        const fromIndex = propertiesValues.findIndex((property) => property.name === propertyName);
        const toIndex = propertiesValues.findIndex((property) => property.name === toPropertyName);
        if (
            propertiesValues[fromIndex].type !== "separator" ||
            (toIndex >= 0 && propertiesValues[toIndex].type !== "separator")
        ) {
            throw new Error("Something went wrong");
        }

        // find the next separator index
        const getNextSeparatorIndex = (startIndex) => {
            const nextSeparatorIndex = propertiesValues.findIndex(
                (property, index) => property.type === "separator" && index > startIndex
            );
            return nextSeparatorIndex < 0 ? propertiesValues.length : nextSeparatorIndex;
        };
        const groupSize = getNextSeparatorIndex(fromIndex) - fromIndex;
        let targetIndex = getNextSeparatorIndex(toIndex);
        if (targetIndex > fromIndex) {
            // the size of the array will change after the first splice
            // so we need to correct the index
            targetIndex -= groupSize;
        }
        propertiesValues.splice(targetIndex, 0, ...propertiesValues.splice(fromIndex, groupSize));
        if (!this._isPropertyDefinitionWidget()) {
            propertiesValues[0].definition_changed = true;
        }
        this.props.record.update({ [this.props.name]: propertiesValues });
    }

    /**
     * The value / definition of the given property has been changed.
     * `propertyValue` contains the definition of the property with the value.
     *
     * @param {string} propertyName
     * @param {object} propertyValue
     */
    onPropertyValueChange(propertyName, propertyValue) {
        // The record applies the updates one after the other, each one once its
        // onchange returned: build on the values not applied yet, or applying
        // this update would restore their previous value.
        this.pendingValues[propertyName] = propertyValue;
        const propertiesValues = this.propertiesList.map((property) =>
            property.name in this.pendingValues
                ? { ...property, value: this.pendingValues[property.name] }
                : property
        );
        this.props.record.update({ [this.props.name]: propertiesValues }).finally(() => {
            if (this.pendingValues[propertyName] === propertyValue) {
                delete this.pendingValues[propertyName];
            }
        });
    }

    /**
     * Check if the definition is not already opened
     * and if it's not the case, open the popover with the property definition.
     *
     * @param {event} event
     * @param {string} propertyName
     */
    async onPropertyEdit(event, propertyName) {
        event.stopPropagation();
        event.preventDefault();

        if (event.target.classList.contains("disabled")) {
            // remove the glitch if we click on the edit button
            // while the popover is already opened
            return;
        }

        event.target.classList.add("disabled");
        this._openPropertyDefinition(event.target, propertyName, false);
    }

    /**
     * The property definition or value has been changed.
     *
     * @param {object} propertyDefinition
     */
    async onPropertyDefinitionChange(propertyDefinition) {
        propertyDefinition["definition_changed"] = true;
        if (propertyDefinition.type === "separator") {
            // remove all other keys
            const separatorKeys = new Set([
                "definition_changed",
                "fold_by_default",
                "name",
                "string",
                "type",
                "value",
            ]);
            // remove all other keys in place, since propertyDefinition instance
            // will be used as a PropertyDefinition component state value.
            for (const key in propertyDefinition) {
                if (!separatorKeys.has(key)) {
                    delete propertyDefinition[key];
                }
            }
        }
        const propertiesValues = this.propertiesList;
        const propertyIndex = this._getPropertyIndex(propertyDefinition.name);

        const oldType = propertiesValues[propertyIndex].type;
        const newType = propertyDefinition.type;

        this._regeneratePropertyName(propertyDefinition, propertiesValues[propertyIndex]);

        propertiesValues[propertyIndex] = propertyDefinition;
        await this.props.record.update({ [this.props.name]: propertiesValues });

        if (newType === "separator" && oldType !== "separator") {
            // unfold automatically the new separator
            await this._toggleSeparators(
                [propertyDefinition.name],
                propertyDefinition.fold_by_default
            );
            // layout has been changed, move the definition popover
            this.movePopoverToProperty = propertyDefinition.name;
        } else if (oldType === "separator" && newType !== "separator") {
            // unfold automatically the previous separator
            const previousSeperator = propertiesValues.findLast(
                (property, index) => index < propertyIndex && property.type === "separator"
            );
            if (previousSeperator) {
                await this._toggleSeparators(
                    [previousSeperator.name],
                    propertyDefinition.fold_by_default
                );
            }
            // layout has been changed, move the definition popover
            this.movePopoverToProperty = propertyDefinition.name;
        }
    }

    /**
     * Mark a property as "to delete".
     *
     * @param {string} propertyName
     */
    onPropertyDelete(propertyName) {
        let message = _t("Are you sure you want to delete this property field?") + " ";
        if (this.definitionRecordModel !== "properties.base.definition") {
            const displayData = this._getDisplayData();
            message += _t(
                'It will be removed for everyone using the "%(parentName)s" %(parentFieldLabel)s.',
                {
                    parentName: displayData.parentName,
                    parentFieldLabel: displayData.parentFieldLabel,
                }
            );
        } else {
            message += _t("It will be removed for everyone!");
        }
        this.popover.close();
        const dialogProps = {
            title: _t("Delete Property Field"),
            body: message,
            confirmLabel: _t("Delete Field"),
            confirmClass: "btn-danger",
            confirm: () => {
                const propertiesDefinitions = this.propertiesList;
                this._onDeleteConfirm(propertiesDefinitions, propertyName);
                this.props.record.update({ [this.props.name]: propertiesDefinitions });
            },
            cancel: () => {},
        };
        this.dialogService.add(ConfirmationDialog, dialogProps);
    }

    async onPropertyCreate() {
        if (!this.definitionRecordId || !this.definitionRecordModel) {
            this.notification.add(
                _t(
                    "Oops! A %(parentFieldLabel)s is needed to add property fields.",
                    {
                        parentFieldLabel:
                            this.props.record.fields[this.definitionRecordField].string,
                    },
                    { type: "warning" }
                )
            );
            return;
        }
        const propertiesDefinitions = this.propertiesList || [];

        if (
            propertiesDefinitions.length &&
            propertiesDefinitions.some(
                (prop) => prop.type !== "separator" && (!prop.string || !prop.string.length)
            )
        ) {
            // do not allow to add new field until we set a label on the previous one
            this._getClosestField().classList.add("o_field_invalid");

            this.notification.add(_t("Please complete your properties before adding a new one"), {
                type: "warning",
            });
            return;
        }
        const count = propertiesDefinitions.length;

        this._getClosestField().classList.remove("o_field_invalid");

        const newName = this.generatePropertyName("char");
        propertiesDefinitions.push(this._getNewPropertyDefinition(newName, count));

        this.initialValues[newName] = { name: newName, type: "char" };
        await this.props.record.update({ [this.props.name]: propertiesDefinitions });
        await this._unfoldPropertyGroup(count - 1, propertiesDefinitions);
        this.openPropertyDefinition = newName;
    }

    /**
     * Fold / unfold the given separator property.
     *
     * @param {string} propertyName, Name of the separator property
     */
    onSeparatorClick(propertyName) {
        if (propertyName) {
            this._toggleSeparators([propertyName]);
        }
    }

    /**
     * Verify that we can write on properties, we can not change the definition
     * if we don't have access for parent or if no parent is set.
     */
    async checkDefinitionWriteAccess() {
        if (!this.definitionRecordId || !this.definitionRecordModel) {
            return false;
        }

        return await user.checkAccessRight(
            this.definitionRecordModel,
            "write",
            this.definitionRecordId
        );
    }

    /**
     * The tags list has been changed.
     * If `newValue` is given, update the property value as well.
     *
     * @param {string} propertyName
     * @param {array} newTags
     * @param {array | null} newValue
     */
    onTagsChange(propertyName, newTags, newValue = null) {
        const propertyDefinition = this.propertiesList.find(
            (property) => property.name === propertyName
        );
        propertyDefinition.tags = newTags;
        if (newValue !== null) {
            propertyDefinition.value = newValue;
        }
        propertyDefinition.definition_changed = true;
        this.onPropertyDefinitionChange(propertyDefinition);
    }

    /* --------------------------------------------------------
     * Private methods
     * -------------------------------------------------------- */

    /**
     * Switch the folded state of the given separators.
     *
     * @param {array} separatorNames, list of separator name to fold / unfold
     * @param {boolean} [forceState] force the separator to be folded or open
     */
    _toggleSeparators(separatorNames, forceState) {
        const propertiesValues = this.propertiesList;
        for (const separatorName of separatorNames) {
            const property = propertiesValues.find((prop) => prop.name === separatorName);
            if (property) {
                this._toggleSeparatorValue(property, forceState);
            }
        }
        return this.props.record.update({ [this.props.name]: propertiesValues });
    }

    /**
     * Move the popover to the given property id.
     * Used when we change the position of the properties.
     *
     * We change the popover position after the DOM has been updated (see the
     * onMounted/onPatched hooks) because if we update it after changing the
     * component properties,
     */
    _movePopoverIfNeeded() {
        if (!this.movePopoverToProperty) {
            return;
        }
        const propertyName = this.movePopoverToProperty;
        this.movePopoverToProperty = null;

        const popover = document
            .querySelector(".o_field_property_definition")
            .closest(".o_popover");
        const target = document.querySelector(
            `*[property-name="${propertyName}"] .o_field_property_open_popover`
        );

        reposition(popover, target, { position: "top", margin: 10 });
    }

    /**
     * Open the definition popover of a property that was just created, once the
     * new property has been rendered in the DOM.
     */
    _openPendingPropertyDefinition() {
        if (!this.openPropertyDefinition) {
            return;
        }
        const propertyName = this.openPropertyDefinition;
        const labels = this.propertiesRef().querySelectorAll(
            `.o_property_field[property-name="${propertyName}"] .o_field_property_open_popover`
        );
        this.openPropertyDefinition = null;
        const lastLabel = labels[labels.length - 1];
        this._openPropertyDefinition(lastLabel, propertyName, true);
    }

    /**
     * Regenerate a new name if needed or restore the original one.
     * (see @_saveInitialPropertiesValues).
     *
     * If the type / model are the same, restore the original name to not reset the
     * children otherwise, generate a new value so all value of the record are reset.
     *
     * @param {object} newDefinition
     * @param {object} oldDefinition
     */
    _regeneratePropertyName(newDefinition, oldDefinition) {
        const initialValues = this.initialValues[newDefinition.name];
        if (
            initialValues &&
            newDefinition.type === initialValues.type &&
            newDefinition.comodel === initialValues.comodel
        ) {
            // restore the original name (so the value on other records are not set to false)
            newDefinition.name = initialValues.name;
        } else if (
            oldDefinition.type !== newDefinition.type ||
            oldDefinition.model !== newDefinition.model
        ) {
            // Generate a new name to reset all values on other records.
            // because the name has been changed on the definition,
            // the old name on others record won't match the name on the definition
            // and the python field will just ignore the old value.
            // Store the new generated name to be able to restore it
            // if needed.
            const newName = this.generatePropertyName(newDefinition.type);
            this.initialValues[newName] = initialValues;
            newDefinition.name = newName;
        }
    }

    /**
     * Find the index of the given property in the list.
     *
     * Care about new name generation, if the name changed (because
     * the type of the property, the model, etc changed), it will
     * still find the index of the original property.
     *
     * @params {string} propertyName
     * @returns {integer}
     */
    _getPropertyIndex(propertyName) {
        const initialName = this.initialValues[propertyName]?.name || propertyName;
        return this.propertiesList.findIndex((property) =>
            [propertyName, initialName].includes(property.name)
        );
    }

    /**
     * If we change the type / model of a property, we will regenerate it's name
     * (like if it was a new property) in order to reset the value of the children.
     *
     * But if we reset the old model / type, we want to be able to discard this
     * modification (even if we save) and restore the original name.
     *
     * For that purpose, we save the original properties values.
     */
    _saveInitialPropertiesValues() {
        // initial properties values, if the type or the model changed, the
        // name will be regenerated in order to reset the value on the children
        this.initialValues = {};
        for (const propertiesValues of this.props.record.data[this.props.name] || []) {
            this.initialValues[propertiesValues.name] = {
                name: propertiesValues.name,
                type: propertiesValues.type,
                comodel: propertiesValues.comodel,
            };
        }
    }

    /**
     * Open the popover with the property definition.
     *
     * @param {DomElement} target
     * @param {string} propertyName
     * @param {boolean} isNewlyCreated
     */
    _openPropertyDefinition(target, propertyName, isNewlyCreated = false) {
        const propertiesList = this.propertiesList;

        // maybe the property has been renamed because the type / model
        // changed, retrieve the new one
        const currentName = (propertyName) => {
            const propertiesList = this.propertiesList;
            for (const [newName, initialValue] of Object.entries(this.initialValues)) {
                if (initialValue.name === propertyName) {
                    const prop = propertiesList.find((prop) => prop.name === newName);
                    if (prop) {
                        return newName;
                    }
                }
            }
            return propertyName;
        };

        const currentPropertyName = currentName(propertyName);
        const initialPropertiesSnapshot = deepCopy(
            isNewlyCreated
                ? propertiesList.filter((property) => property.name !== currentPropertyName)
                : propertiesList
        );

        let shouldDiscardChanges = true;
        this.onCloseCurrentPopover = () => {
            document.activeElement.blur?.();
            this.state.isPopoverOpen = false;
            this.onCloseCurrentPopover = null;
            this.movePopoverToProperty = null;
            target.classList.remove("disabled");
            if (shouldDiscardChanges) {
                this.props.record.update({
                    [this.props.name]: initialPropertiesSnapshot,
                });
            }
        };

        this.state.isPopoverOpen = true;
        this.popover.open(target, {
            fieldName: this.props.name,
            readonly: this.props.readonly || !this.state.canChangeDefinition,
            canChangeDefinition: this.state.canChangeDefinition,
            propertyDefinition: this.propertiesList.find(
                (property) => property.name === currentName(propertyName)
            ),
            context: this.props.context,
            onChange: this.onPropertyDefinitionChange.bind(this),
            onDelete: () => {
                document.activeElement.blur?.();
                shouldDiscardChanges = false;
                this.onPropertyDelete(currentName(propertyName));
            },
            onAdd: () => {
                shouldDiscardChanges = false;
                if (isNewlyCreated) {
                    this._setDefaultPropertyValue(currentName(propertyName));
                }
                this.popover.close();
            },
            onDiscard: () => {
                this.popover.close();
            },
            isNewlyCreated: isNewlyCreated,
            propertiesSize: propertiesList.length,
            record: this.props.record,
            ...this.additionalPropertyDefinitionProps,
        });
    }

    /**
     * Write the default value on the given property.
     *
     * @param {string} propertyName
     */
    _setDefaultPropertyValue(propertyName) {
        const propertiesValues = this.propertiesList;
        const newProperty = propertiesValues.find((property) => property.name === propertyName);
        if (newProperty?.default) {
            newProperty.value = newProperty.default;
        }
        // it won't update the props, it's a trick because the onClose event of the popover
        // is called not synchronously, and so if we click on "create a property", it will close
        // the popover, calling this function, but the value will be overwritten because of onPropertyCreate
        this.props.value = propertiesValues;
        this.props.record.update({ [this.props.name]: propertiesValues });
    }

    /**
     * Unfold the group of the given property.
     *
     * @param {integer} targetIndex
     * @param {object} propertiesValues
     */
    _unfoldPropertyGroup(targetIndex, propertiesValues) {
        const separator = propertiesValues.findLast(
            (property, index) => property.type === "separator" && index <= targetIndex
        );
        if (separator) {
            return this._toggleSeparators([separator.name], false);
        }
    }

    /**
     * Returns the text for the warning raised in the "PROPERTY_FIELD:EDIT"
     * bus event, if the PropertiesField component cannot enter edit mode.
     */
    _getPropertyEditWarningText() {
        const displayData = this._getDisplayData();
        if (!this.definitionRecordId) {
            return _t("Oops! A %(parentFieldLabel)s is needed to add property fields.", {
                parentFieldLabel: displayData.parentFieldLabel,
            });
        }
        return _t('Oops! You cannot edit the %(parentFieldLabel)s "%(parentName)s".', {
            parentFieldLabel: displayData.parentFieldLabel,
            parentName: displayData.parentName,
        });
    }

    /**
     * Following functions are utility function overwritten in the component PropertiesDefinitionField
     */
    _toggleSeparatorValue(property, forceState) {
        property.value = forceState ?? !(property.value ?? property.fold_by_default);
    }

    _isFolded(property) {
        return property.value ?? property.fold_by_default;
    }

    _getClosestField() {
        return this.propertiesRef().closest(".o_field_properties");
    }

    _getNewPropertyDefinition(newName, count) {
        return {
            name: newName,
            string: _t("Property %s", count + 1),
            type: "char",
            definition_changed: true,
        };
    }

    _getDisplayData() {
        return {
            parentName: this.props.record.data[this.definitionRecordField].display_name,
            parentFieldLabel: this.props.record.fields[this.definitionRecordField].string,
        };
    }

    _onDeleteConfirm(propertiesDefinitions, propertyName) {
        propertiesDefinitions.find(
            (property) => property.name === propertyName
        ).definition_deleted = true;
    }

    _isPropertyDefinitionWidget() {
        return false;
    }

    setEditMode(editable) {
        this.state.isInEditMode = !!editable;
        if (this.env.propertiesState) {
            this.env.propertiesState.editable = this.state.isInEditMode;
        }
    }
}

export const propertiesField = {
    component: PropertiesField,
    displayName: _t("Properties"),
    supportedTypes: ["properties"],
    extractProps({ attrs }, dynamicInfo) {
        return {
            context: dynamicInfo.context,
            columns: parseInt(attrs.columns || "1"),
            editMode: exprToBoolean(attrs.editMode),
        };
    },
};

registry.category("fields").add("properties", propertiesField);
