import { markup, onWillStart, Plugin, usePlugin, whenReady } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { router } from "@web/core/browser/router";
import { ORM } from "@web/core/orm_plugin";
import { OverlayPlugin } from "@web/core/overlay/overlay_plugin";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { user } from "@web/core/user";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { MenuPlugin } from "@web/webclient/menus/menu_plugin";
import { openStartingView, TutorialPlugin } from "@web_tutorial/tutorial_plugin";

/**
 * @typedef EditedTutorial (see `web_tutorial.tutorial.get_editor_data`)
 * @property {[string, string][]} generic_buttons as (name, label) pairs
 * @property {number} id
 * @property {{ action_id: number, app_id: number|false, menu_id: number|false }} starting_view
 * @property {Object[]} steps see `EditedStep`
 * @property {string} title
 */

/** The key of the URL naming the tutorial edited, to reopen its editor on reloading the page */
const EDITOR_KEY = "tutorial_editor";

/** Shows the tutorial editor to the administrators until closed, pausing the running tutorials */
export class TutorialEditorPlugin extends Plugin {
    #flushEditor = null;
    #orm = usePlugin(ORM);
    #overlay = usePlugin(OverlayPlugin);
    #removeEditor = null;
    #tutorials = usePlugin(TutorialPlugin);

    setup() {
        router.addLockedKey(EDITOR_KEY);
        onWillStart(() => this.#bootstrap());
    }

    /**
     * @param {number} tutorialId
     * @returns {Promise<EditedTutorial | null>} the tutorial opened in the editor, once the one edited saved (none if it couldn't be)
     */
    async start(tutorialId) {
        if (this.#removeEditor) {
            if (this.#flushEditor && !(await this.#flushEditor())) {
                return null;
            }
            this.#removeEditor();
        }
        return this.#addEditor(tutorialId);
    }

    async #addEditor(tutorialId, isRestored = false) {
        const [data] = await Promise.all([
            this.#orm.call("web_tutorial.tutorial", "get_editor_data", [[tutorialId]]),
            odoo.loader.modules.get("@web_tutorial/editor/tutorial_editor") || loadBundle("web_tutorial.editor"),
        ]);
        const tutorial = {
            ...data,
            // markup: the HTML of the steps, from the server
            steps: data.steps.map((step) => ({ ...step, message: markup(step.message) })),
        };
        const { TutorialEditor } = odoo.loader.modules.get("@web_tutorial/editor/tutorial_editor");
        this.#tutorials.pause();
        router.pushState({ [EDITOR_KEY]: tutorialId });
        const remove = this.#overlay.add(
            TutorialEditor,
            {
                isRestored,
                onClose: () => {
                    remove();
                    this.#removeEditor = null;
                    this.#flushEditor = null;
                    router.pushState({ [EDITOR_KEY]: undefined });
                    this.#tutorials.resume();
                },
                registerFlush: (flush) => (this.#flushEditor = flush),
                tutorial,
            },
            { sequence: 99999 }
        );
        this.#removeEditor = remove;
        return tutorial;
    }

    async #bootstrap() {
        await whenReady();
        const tutorialId = Number(router.current[EDITOR_KEY]);
        if (!window.frameElement && user.isSystem && tutorialId) {
            await this.#addEditor(tutorialId, true);
        }
    }
}

services.add(TutorialEditorPlugin);

/** @param {Object} action see `web_tutorial.tutorial.action_open_editor` */
async function openTutorialEditor(action) {
    const editorPlugin = usePlugin(TutorialEditorPlugin);
    const actionPlugin = usePlugin(ActionPlugin);
    const menuPlugin = usePlugin(MenuPlugin);
    const tutorial = await editorPlugin.start(action.params.tutorial_id);
    if (tutorial) {
        await openStartingView(tutorial.starting_view, actionPlugin, menuPlugin);
    }
}

registry.category("actions").add("web_tutorial.open_editor", openTutorialEditor);
