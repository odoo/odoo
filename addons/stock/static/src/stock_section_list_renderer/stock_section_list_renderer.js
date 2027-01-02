import { onPatched, onWillStart, signal, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { x2ManyCommands } from "@web/core/orm_plugin";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { pick } from "@web/core/utils/objects";
import { CharField } from "@web/views/fields/char/char_field";
import { FloatField } from "@web/views/fields/float/float_field";
import { X2ManyField, x2ManyField, x2ManyFieldProps } from "@web/views/fields/x2many/x2many_field";
import { ListRenderer, listRendererProps } from "@web/views/list/list_renderer";
import { useViewButtonHandler } from "@web/views/view_button/view_button_hook";


export class StockSectionListRenderer extends ListRenderer {
    static rowsTemplate = "stock.SectionListRenderer.Rows";
    static sectionRowTemplate = "stock.SectionListRenderer.SectionRow";
    static createRowTemplate = "stock.SectionListRenderer.CreateRow";
    static components = { ...ListRenderer.components, CharField, FloatField };

    props = useProps({
        ...listRendererProps,
        sections: t.any().optional(), // StaticList of stock.section.display
    });

    // templates proposed by the "Add a Section" dropdown, loaded when it opens
    sectionTemplates = signal([]);
    // incremented to display again the quantities of the sections, after a refused change
    sectionQtyResets = signal(0);

    setup() {
        super.setup();
        this.lineQtyField = null;
        this.handleViewButton = useViewButtonHandler();
        this.addSectionDropdown = useDropdownState();
        // resIds of the sections before "Add a Section", to focus the added one once displayed
        this.sectionIdsBeforeAdd = null;
        onPatched(() => this.focusAddedSection());

        this.sectionRights = { write: false, unlink: false, saveTemplate: false, deleteTemplate: false };
        onWillStart(async () => {
            this.lineQtyField = await this.getLineQtyField();
            if (!this.props.sections) {
                return;
            }
            const [write, unlink, saveTemplate, deleteTemplate] = await Promise.all([
                user.checkAccessRight("stock.section.display", "write"),
                user.checkAccessRight("stock.section.display", "unlink"),
                user.checkAccessRight("stock.section.template", "create"),
                user.checkAccessRight("stock.section.template", "unlink"),
            ]);
            this.sectionRights = { write, unlink, saveTemplate, deleteTemplate };
        });
    }

    /**
     * Display Data
    **/
    get sectionRecords() {
        const sections = this.props.sections?.records || [];
        return [...sections].sort((s1, s2) => (s1.data.sequence || 0) - (s2.data.sequence || 0));
    }

    get lineSequenceField() {
        return this.props.list.handleField || "sequence";
    }

    get displayEntries() {
        const sections = this.sectionRecords;
        const entries = [];
        let sectionIndex = 0;
        const pushSection = () => {
            const section = sections[sectionIndex];
            entries.push({
                key: section.id,
                section,
                record: null,
                isFirstSection: sectionIndex === 0,
                isLastSection: sectionIndex === sections.length - 1,
            });
            sectionIndex++;
        };
        for (const record of this.props.list.records) {
            const sequence = record.data[this.lineSequenceField] || 0;
            while (sectionIndex < sections.length && (sections[sectionIndex].data.sequence || 0) <= sequence) {
                pushSection();
            }
            entries.push({ key: record.id, section: null, record });
        }
        while (sectionIndex < sections.length) {
            pushSection();
        }
        return entries;
    }

    getSectionRowClass() {
        return this.canMoveSections ? "o_row_draggable" : "";
    }

    get sectionCells() {
        const cells = [];
        const nameColumn = this.columns.find((column) => column.widget !== "handle");
        for (const column of this.columns) {
            const lastCell = cells.at(-1);
            if (column.widget === "handle") {
                cells.push({ id: column.id, type: "handle", colspan: 1 });
            } else if (column === nameColumn) {
                cells.push({ id: column.id, type: "name", colspan: 1 });
            } else if (column.name === this.lineQtyField) {
                cells.push({ id: column.id, type: "qty", colspan: 1 });
            } else if (lastCell?.type === "other") {
                lastCell.colspan++;
            } else {
                cells.push({ id: column.id, type: "other", colspan: 1 });
            }
        }
        // the actions are displayed in the actions column (as the delete button of the
        // lines), or in the last cell if there is no such column
        const lastContentCell = cells.findLast((cell) => cell.type !== "handle");
        if (lastContentCell && !this.hasActionsColumn) {
            lastContentCell.hasMenu = true;
        }
        return cells;
    }

    // the section quantity rescales its lines: readonly as soon as one of them is
    isSectionQtyReadonly(section) {
        if (!this.canEditSections || !this.lineQtyField) {
            return true;
        }
        const column = this.columns.find((c) => c.name === this.lineQtyField);
        return this.getSectionLines(section).some((line) => this.isFieldReadonly(column, line));
    }

    get canEditSections() {
        return !this.props.readonly && Boolean(this.props.editable) && this.sectionRights.write;
    }

    get canMoveSections() {
        return this.canResequenceRows && this.sectionRights.write;
    }

    get canDeleteSections() {
        return !this.props.readonly && Boolean(this.props.editable) && this.sectionRights.unlink;
    }

    get canSaveSections() {
        return this.sectionRights.saveTemplate;
    }

    hasSectionMenu(isFirstSection, isLastSection) {
        const canMove = this.canMoveSections && !(isFirstSection && isLastSection);
        return canMove || this.canDeleteSections || this.canSaveSections;
    }

    /**
     * Display Logic
    **/

    getSectionFromRow(row) {
        const { sectionId } = row.dataset;
        return sectionId ? this.sectionRecords.find((s) => s.id === sectionId) || null : null;
    }

    // Resequence records so that the display order matches the order of `entries`.
    async applyDisplayOrder(entries) {
        const { list, sections } = this.props;
        const sectionCommands = [];
        const lineCommands = [];
        let lastSequence = -Infinity;
        for (const { section, record } of entries) {
            const fieldName = section ? "sequence" : this.lineSequenceField;
            const row = section || record;
            const sequence = row.data[fieldName] || 0;
            if (sequence > lastSequence) {
                lastSequence = sequence;
                continue;
            }
            const command = x2ManyCommands.update((row.resId || row._virtualId), { [fieldName]: ++lastSequence });
            (section ? sectionCommands : lineCommands).push(command);
        }
        if (sectionCommands.length) {
            await sections.applyCommands(sectionCommands);
        }
        if (lineCommands.length) {
            await list.applyCommands(lineCommands, { sort: true });
        }
    }

    /**
     * Drag & Drop Logic
    **/

    // Return Display Entries in the order they should be displayed after a drop.
    computeDropOrder(entries, { movedKeys, previousKeys }) {
        const moved = entries.filter((entry) => movedKeys.includes(entry.key)); // the dragged row
        const others = entries.filter((entry) => !movedKeys.includes(entry.key)); // the other rows
        const indexByKey = new Map(others.map((entry, index) => [entry.key, index])); // key -> index in `others`
        const anchorKey = previousKeys.find((key) => indexByKey.has(key)); // the first row above the drop position that isn't moved
        const index = anchorKey ? indexByKey.get(anchorKey) + 1 : 0; // the index in `others` where the dragged row is inserted
        others.splice(index, 0, ...moved);  // insert the dragged row(s) at the drop position
        return others;
    }

    /**
     * @override
     */
    async sortDrop(dataRowId, { element, previous }) {
        const section = this.getSectionFromRow(element);
        const movedKeys = section ? [section.id] : this.multiDragRecordIds || [dataRowId];
        const previousKeys = [];
        for (let row = previous; row; row = row.previousElementSibling) {
            const key = row.dataset.id || row.dataset.sectionId;
            if (key) {
                previousKeys.push(key);
            }
        }
        element.classList.remove("o_row_draggable");
        this.resequencePromise = (async () => {
            // the edited line is saved (or abandoned) before computing the order
            if (!(await this.props.list.leaveEditMode())) {
                return;
            }
            const entries = this.computeDropOrder(this.displayEntries, { movedKeys, previousKeys });
            await this.applyDisplayOrder(entries);
        })();
        try {
            await this.resequencePromise;
        } finally {
            element.classList.add("o_row_draggable");
        }
    }

    /**
     * Section Actions
    **/

    get blocks() {
        const blocks = [];
        for (const entry of this.displayEntries) {
            if (entry.section || !blocks.length) {
                blocks.push([entry]);
            } else {
                blocks.at(-1).push(entry);
            }
        }
        return blocks;
    }

    // direction: -1 to move up, +1 to move down
    async moveSection(section, direction) {
        if (!(await this.props.list.leaveEditMode())) {
            return;
        }
        const blocks = this.blocks;
        const index = blocks.findIndex(([entry]) => entry.section === section);
        const newIndex = index + direction;
        if (index === -1 || !blocks[newIndex]?.[0].section) {
            return;
        }
        [blocks[index], blocks[newIndex]] = [blocks[newIndex], blocks[index]];
        await this.applyDisplayOrder(blocks.flat());
    }

    async deleteSection(section) {
        if (!(await this.props.list.leaveEditMode())) {
            return;
        }
        const sectionId = section.resId || section._virtualId;
        const sectionCommands = [x2ManyCommands.delete(sectionId)];
        const lineCommands = this.getSectionLines(section)
            .map((record) => x2ManyCommands.delete(record.resId || record._virtualId));
        await this.props.list.applyCommands(lineCommands, { sort: true });
        await this.props.sections.applyCommands(sectionCommands);
    }

    /**
     * Section Quantity
    **/

    getLineQtyField() {
        const { list } = this.props;
        this.lineQtyFieldPromise ??= list.model.orm.call(list.resModel, "get_product_qty_field", []);
        return this.lineQtyFieldPromise;
    }

    getSectionLines(section) {
        const block = this.blocks.find(([entry]) => entry.section?.id === section.id);
        return block ? block.slice(1).map((entry) => entry.record) : [];
    }

    getSectionQtyRecord(section) {
        if (!this.sectionQtyRecords) {
            this.sectionQtyRecords = new WeakMap();
        }
        let record = this.sectionQtyRecords.get(section);
        if (!record) {
            record = new Proxy(section, {
                get: (target, key) =>
                    key === "update"
                        ? (changes, options) => this.updateSectionQty(target, changes, options)
                        : Reflect.get(target, key),
            });
            this.sectionQtyRecords.set(section, record);
        }
        return record;
    }

    async updateSectionQty(section, changes, options) {
        if (changes.section_qty < 0) {
            // refused before being applied: the section and its lines keep their quantities,
            // hence their ratio
            this.notificationService.add(_t("The quantity of a section must be greater or equal to 0."), {
                type: "warning",
            });
            this.sectionQtyResets.set(this.sectionQtyResets() + 1);
            return;
        }
        const oldQty = section.data.section_qty;
        const lines = this.getSectionLines(section);
        await section.update(changes, options);
        const newQty = section.data.section_qty;
        if (!oldQty || newQty === oldQty) {
            return; // without a previous quantity, the ratio to apply is unknown
        }
        if (!this.lineQtyField) {
            return;
        }
        const ratio = newQty / oldQty;
        const lineCommands = lines
            .filter((line) => line.data[this.lineQtyField])
            .map((line) =>
                x2ManyCommands.update(line.resId || line._virtualId, {
                    [this.lineQtyField]: line.data[this.lineQtyField] * ratio,
                })
            );
        if (lineCommands.length) {
            await this.props.list.applyCommands(lineCommands);
        }
    }

    async saveSection(section) {
        if (!(await this.props.list.leaveEditMode())) {
            return;
        }
        const root = this.props.list.model.root;
        if (root.isNew || section.isNew || (await root.isDirty())) {
            const index = this.sectionRecords.indexOf(section);
            if (!(await root.save())) {
                return;
            }
            section = this.sectionRecords[index];
        }
        if (!section?.resId) {
            return;
        }
        const templateId = await this.orm.call("stock.section.display", "action_save_as_template", [section.resId]);
        section._applyValues({ template_id: { id: templateId, display_name: section.data.name } });
        this.notificationService.add(_t("Section saved: it can now be added to other documents."), {
            type: "success",
        });
    }

    /**
     * Add a Section Button
    **/

    isAddSectionControl(control) {
        return Boolean(this.props.sections) && control.type === "button"
            && control.clickParams?.name === "action_add_section";
    }

    async loadSectionTemplates() {
        const companyId = this.props.list.model.root.data.company_id?.id;
        const domain = companyId ? [["company_id", "in", [false, companyId]]] : [];
        const templates = await this.orm.searchRead("stock.section.template", domain, ["display_name"]);
        this.sectionTemplates.set(templates);
    }

    // without saved sections, the dropdown would only propose "New Section": add it directly
    async onAddSectionClick(control) {
        if (this.addSectionDropdown.isOpen) {
            this.addSectionDropdown.close();
            return;
        }
        await this.loadSectionTemplates();
        if (this.sectionTemplates().length) {
            this.addSectionDropdown.open();
        } else {
            await this.addSection(control);
        }
    }

    async addSection(control, templateId = false) {
        const { clickParams } = control;
        this.sectionIdsBeforeAdd = new Set(this.sectionRecords.map((section) => section.resId));
        try {
            await this.handleViewButton({
                clickParams: {
                    ...clickParams,
                    buttonContext: { ...clickParams.buttonContext, section_template_id: templateId },
                },
                getResParams: () =>
                    pick(this.props.list, "context", "evalContext", "resModel", "resId", "resIds"),
            });
        } catch (error) {
            this.sectionIdsBeforeAdd = null;
            throw error;
        }
    }

    // The added section is the last one: its name is edited directly once it is displayed.
    focusAddedSection() {
        const sections = this.sectionRecords;
        if (!this.sectionIdsBeforeAdd || sections.every((s) => this.sectionIdsBeforeAdd.has(s.resId))) {
            return;
        }
        this.sectionIdsBeforeAdd = null;
        const section = sections.at(-1);
        this.tableRef()
            ?.querySelector(`tr[data-section-id="${section.id}"] .o_stock_section_name input`)
            ?.focus();
    }

    async deleteSectionTemplate(templateId) {
        await this.orm.unlink("stock.section.template", [templateId]);
        this.sectionTemplates.set(this.sectionTemplates().filter((tmpl) => tmpl.id !== templateId));
        // as done in database (ondelete "set null"), the sections are no longer saved
        for (const section of this.sectionRecords) {
            if (section.data.template_id?.id === templateId) {
                section._applyValues({ template_id: false });
            }
        }
    }
}

/**
 * The sections field must be in the form view with the subfields
 * needed by the header rows, otherwise its records are not loaded.
 * Hidden with d-none, not invisible="1" or subfields data are not fetched
 * Place it AFTER the x2many field, otherwise the listRenderer div is rendered without appropriate margins
 *
 *   <field name="line_ids" widget="stock_section_one2many" options="{'sections_field': 'stock_section_display_ids'}">
 *   <field name="stock_section_display_ids" class="d-none">
 *       <list><field name="sequence"/><field name="name"/><field name="section_qty"/><field name="template_id"/></list>
 *   </field>
 *
 * TODO : Retirer les display_section du xml, importer infos depuis les bom_line/stock_move.parent ?
 */
export class StockSectionX2ManyField extends X2ManyField {
    static components = {
        ...X2ManyField.components,
        ListRenderer: StockSectionListRenderer,
    };

    props = useProps({
        ...x2ManyFieldProps,
        sectionsField: t.string().optional(),
    });

    setup() {
        super.setup();
        const addInLine = this.addInLine;
        this.addInLine = async (params) => {
            await addInLine(params);
            if (params.editable === "bottom") {
                this.placeNewLineAtTheEnd();
            }
        };
    }

    get sectionList() {
        const { record, sectionsField } = this.props;
        return sectionsField ? record.data[sectionsField] : null;
    }

    get rendererProps() {
        const props = super.rendererProps;
        if (this.props.viewMode === "list" && this.sectionList) {
            props.sections = this.sectionList;
        }
        return props;
    }

    placeNewLineAtTheEnd() {
        const record = this.list.editedRecord;
        const { handleField } = this.list;
        if (!record?.isNew || !handleField || !this.sectionList) {
            return;
        }
        const sectionSequences = this.sectionList.records.map((s) => s.data.sequence || 0);
        const lastSectionSequence = Math.max(...sectionSequences);
        if ((record.data[handleField] || 0) <= lastSectionSequence) {
            record._applyValues({ [handleField]: lastSectionSequence + 1 });
        }
    }

}

export const stockSectionX2ManyField = {
    ...x2ManyField,
    component: StockSectionX2ManyField,
    extractProps: (staticInfo, dynamicInfo) => ({
        ...x2ManyField.extractProps(staticInfo, dynamicInfo),
        sectionsField: staticInfo.options?.sections_field,
    }),
};

registry.category("fields").add("stock_section_one2many", stockSectionX2ManyField);
