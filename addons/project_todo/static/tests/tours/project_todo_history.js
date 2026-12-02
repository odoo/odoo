import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

const baseDescriptionContent = "Test project todo history version";
const descriptionField = `div.note-editable.odoo-editor-editable .o-paragraph`;
function changeDescriptionContentAndSave(newContent) {
    const newText = `${baseDescriptionContent} ${newContent}`;
    return [
        {
            // force focus on editable so editor will create initial p (if not yet done)
            content: "focus in editable",
            trigger: "div.note-editable.odoo-editor-editable",
            run: "click",
        },
        {
            content: "change html field content",
            trigger: descriptionField,
            run: `editor ${newText}`,
        },
        {
            content: "focus in editable",
            trigger: "div.note-editable.odoo-editor-editable",
            run: "click",
        },
        {
            content: "ensure edition is done",
            trigger: `div.note-editable.odoo-editor-editable .o-paragraph:contains(${newText})`,
        },
        {
            content: "focus out to force blur on the html_field",
            trigger: ".o_form_renderer",
            run: "click",
        },
        {
            content: "wait for record to be flagged dirty",
            trigger: ".o_form_dirty",
        },
        ...stepUtils.saveForm(),
    ];
}

registry.category("web_tour.tours").add("project_todo_history_tour", {
    steps: () => [stepUtils.showAppsMenuItem(), {
        content: "Open the Todo app",
        trigger: ".o_app[data-menu-xmlid='project_todo.menu_todo_todos']",
        run: "click",
    },
    {
        content: "Open Test Todo",
        trigger: ".o_kanban_view .o_kanban_record:contains(Test History Todo)",
        run: "click",
    },
        // edit the description content 3 times and save after each edit
        ...changeDescriptionContentAndSave("0"),
        ...changeDescriptionContentAndSave("1"),
        ...changeDescriptionContentAndSave("2"),
        ...changeDescriptionContentAndSave("3"),
    {
        content: "Go back to kanban view of todos. this step is added because it takes some time to save the changes, so it's a sort of timeout to wait a bit for the save",
        trigger: ".o_back_button a",
        run: "click",
    }, {
        content: "Open Test Todo",
        trigger: ".o_kanban_view .o_kanban_record:contains(Test History Todo)",
        run: "click",
    }, {
        content: "ensure record is loaded",
        trigger: `div.note-editable.odoo-editor-editable .o-paragraph:contains(${baseDescriptionContent} 3)`,
    }, {
        content: "Open History Dialog",
        trigger: ".o_form_view .o_cp_action_menus button[aria-label='Actions menu']",
        run: "click",
    }, {
        trigger: ".dropdown-menu",
    }, {
        content: "Open History Dialog",
        trigger: ".o_menu_item i[data-icon='history']",
        run: "click",
    }, {
        trigger: ".modal .html-history-dialog.html-history-loaded",
    }, {
        content: "Verify that 5 revisions are displayed (default empty description after the creation of the todo + 3 edits)",
        trigger: ".modal .html-history-dialog .o_revision_panel .list-group-item:count(5)",
    }, {
        content: "Verify that the active revision (revision 4) is related to the current version",
        trigger: `.modal .history-container .history-content-view .history-view-inner:contains(${baseDescriptionContent} 3)`,
    }, {
        content: "Go to the third revision related to the second edit",
        trigger: ".modal .html-history-dialog .o_revision_panel .list-group-item:nth-child(3)",
        run: "click",
    }, {
        trigger: ".modal .html-history-dialog.html-history-loaded",
    }, {
        content: "Verify that the active revision is the one clicked in the previous step",
        trigger: `.modal .history-container .history-content-view .history-view-inner:contains(${baseDescriptionContent} 1)`,
    }, {
        // click on the split comparison tab
        trigger: '.history-container .history-view-top-bar label:contains(Show comparison)',
        run: "click",
    }, {
        content: "Verify comparaison text",
        trigger: ".modal .history-container .history-comparison-view",
        run: function () {
            const comparaisonHtml = this.anchor.innerHTML;
            const correctHtml = `<added>${baseDescriptionContent} 3</added><removed>${baseDescriptionContent} 1</removed>`;
            if (!comparaisonHtml.includes(correctHtml)) {
                console.error(`Expect comparison to be ${correctHtml}, got ${comparaisonHtml}`);
            }
        },
    }, {
        trigger: ".modal .html-history-dialog.html-history-loaded",
    }, {
        content: "Click on Restore History btn to get back to the selected revision in the previous step",
        trigger: ".modal button.btn-primary:enabled",
        run: "click",
    }, {
        content: "Verify the confirmation dialog is opened",
        trigger: ".modal button.btn-primary:text(Restore)",
        run: "click",
    }, {
        content: "Verify that the description contains the right text after the restore",
        trigger: `${descriptionField}:contains(/^${baseDescriptionContent} 1$/)`,
    }, {
        trigger: "button.o_form_button_save",
        run: "click",
    }, {
        content: "Wait the form is saved",
        trigger: ".o_form_saved",
    },
]});

registry.category("web_tour.tours").add("project_todo_last_history_steps_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            content: "Open the Todo app",
            trigger: ".o_app[data-menu-xmlid='project_todo.menu_todo_todos']",
            run: "click",
        },
        {
            content: "Open Test History Todo",
            trigger: ".o_kanban_view .o_kanban_record:contains(Test History Todo)",
            run: "click",
        },
        ...changeDescriptionContentAndSave("0"),
        {
            content: "Open History Dialog",
            trigger: ".o_cp_action_menus button[aria-label='Actions menu']",
            run: "click",
        },
        {
            trigger: ".dropdown-menu",
        },
        {
            content: "Open History Dialog",
            trigger: ".o_menu_item i[data-icon='history']",
            run: "click",
        },
        {
            trigger: ".modal .html-history-dialog.html-history-loaded",
        },
        {
            content: "Verify that 2 revisions are displayed",
            trigger: ".modal .html-history-dialog .o_revision_panel .list-group-item:count(2)",
        },
        {
            content: "Go to the second revision related to the initial blank document",
            trigger: ".modal .html-history-dialog .o_revision_panel .list-group-item:nth-child(2)",
            run: "click",
        },
        {
            trigger: ".modal .html-history-dialog.html-history-loaded",
        },
        {
            trigger: ".modal button.btn-primary:enabled",
            run: "click",
        },
        {
            trigger: ".modal button.btn-primary:text(Restore)",
            run: "click",
        },
        {
            trigger: ".note-editable:empty",
        },
        // saving after a restore must keep the editor history in sync with the server
        ...changeDescriptionContentAndSave("2"),
        ...changeDescriptionContentAndSave("4"),
    ],
});
