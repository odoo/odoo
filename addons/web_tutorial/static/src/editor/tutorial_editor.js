import { queryFirst, waitUntil } from "@odoo/hoot-dom";
import {
    Component,
    computed,
    onMounted,
    onWillDestroy,
    proxy,
    signal,
    t,
    useListener,
    usePlugin,
    useProps,
} from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { GlobalBusPlugin } from "@web/core/global_bus_plugin";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { ORM } from "@web/core/orm_plugin";
import { Mutex } from "@web/core/utils/concurrency";
import { uniqueId } from "@web/core/utils/functions";
import { useSortable } from "@web/core/utils/sortable_owl";
import { useDebounced, useThrottleForAnimation } from "@web/core/utils/timing";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { MenuPlugin } from "@web/webclient/menus/menu_plugin";
import { getDisplayedView } from "@web_tutorial/displayed_views";
import { getStepPointer, HIDDEN_POINTER } from "@web_tutorial/pointer/pointer_state";
import { TutorialPointer } from "@web_tutorial/pointer/tutorial_pointer";
import { getRoot } from "@web_tutorial/tutorial/utils";
import { useRpcTracker } from "@web_tutorial/rpc_tracker";
import { openStartingView } from "@web_tutorial/tutorial_plugin";
import {
    ELEMENT_TYPES,
    getAnchorableElements,
    htmlToText,
    makeTutorial,
} from "@web_tutorial/editor/anchorable_elements";
import { fillRequiredFields } from "@web_tutorial/editor/required_fields";
import { TutorialStepEditor } from "@web_tutorial/editor/tutorial_step_editor";

const KINDS = [
    ["anchor", _t("Anchor to element")],
    ["help", _t("Help content")],
];

/** The type of a step of each kind until its element is chosen ("anchor" is unknown to the server) */
const KIND_TYPES = { anchor: "anchor", help: "dialog" };

/** Marks the elements a step can be anchored to: "eligible", or the numbers of the steps anchored to it */
const HIGHLIGHT_ATTRIBUTE = "data-o-tutorial-highlight";
const PREVIEWED_ATTRIBUTE = "data-o-tutorial-previewed";
/** On the body while picking the element of the active step, for the cursor to show it */
const PICKING_CLASS = "o_tutorial_editor_picking";

/** What edits the active step: the bubble editing it, its list of elements, the toolbars of its message */
const STEP_EDITING_SELECTOR = ".o_tutorial_step_editor, .o_tutorial_step_editor_elements, [class*='o-we-']";
const EDITOR_SELECTOR = ".o_tutorial_editor, .o_tutorial_pointer, .o_tutorial_step_editor_elements";

/**
 * @typedef EditedStep a step as the tutorials define it (see
 * `TutorialStepDefinition`), its message a `Markup`, with its `key` in the
 * editor, its `id` once saved, its `label` and `isNew` while following the
 * view displayed (added, not modified yet)
 */

/**
 * Edits a tutorial step by step, each change saved (the complete steps only).
 * The active step is previewed with the pointer as the users will see it and
 * edited in its bubble (see `TutorialStepEditor`), the elements it can be
 * anchored to being highlighted; Next does it as in the tutorial.
 */
export class TutorialEditor extends Component {
    static components = { TutorialPointer, TutorialStepEditor };
    /** How long a replayed step may take to be displayed, in milliseconds */
    static replayTimeout = 5000;
    /** How long after a change the tutorial is saved, in milliseconds */
    static saveDelay = 500;
    static template = "web_tutorial.TutorialEditor";

    props = useProps({
        /** Reopened on loading a page, maybe out of its app it was in */
        isRestored: t.boolean().optional(),
        onClose: t.function(),
        /** Gives the function saving what's left to save (see `#flush`) */
        registerFlush: t.function(),
        /** @type {import("@web_tutorial/tutorial_editor_plugin").EditedTutorial} */
        tutorial: t.object(),
    });

    #action = usePlugin(ActionPlugin);
    /** The app of the starting menu, left once reached asking to close the editor */
    #appId = null;
    #dialog = usePlugin(DialogPlugin);
    /** @type {import("@web_tutorial/editor/anchorable_elements").AnchorableElement[]} of the view, at the last refresh */
    #elements = [];
    #genericButtons = [];
    #highlightedElements = new Set();
    /** Whether a first step is created once the starting view shown, the tutorial having none when opened */
    /** Whether the user is editing the active step, its bubble kept even when it points what leads to its element */
    #isEditingStep = false;
    #isFirstStepToCreate = true;
    #isLeavingDialogOpen = false;
    #isReplaying = false;
    #lastSaved = "";
    #menu = usePlugin(MenuPlugin);
    #notification = usePlugin(NotificationPlugin);
    #orm = usePlugin(ORM);
    #previewedElement = null;
    /** The pending RPCs (but the saves), a replay waiting for them */
    #rpcs = useRpcTracker("web_tutorial.tutorial");
    #savingMutex = new Mutex();
    #scheduleSave;
    /** The server actions by model, as (xmlid, name) pairs (null while loading) */
    #serverActions = new Map();
    #startingView = null;
    #wasInApp = false;

    /** The index of the active step, -1 if none */
    activeIndex = signal(0);
    /** The element hovered, proposed to anchor the active step to, as { key, top, left } */
    anchorProposal = signal(null);
    /** Changes when another step is activated, to edit its message */
    editorKey = signal(0);
    isActiveStepShown = signal(false);
    isCollapsed = signal(false);
    /** Whether the user picks in the page the element to anchor the active step to, the pointer hidden */
    isPicking = signal(false);
    kinds = KINDS;
    pointerState = proxy({ ...HIDDEN_POINTER });
    /** What the bubble edits of the active step, as { anchorKey, anchorOptions, kind } */
    stepEditor = signal(null);
    steps = signal([]);
    stepsRef = signal.ref();
    title = "";
    tutorialId = false;
    view = signal(null);

    activeStep = computed(() => this.steps()[this.activeIndex()]);
    chapters = computed(() =>
        makeTutorial(this.steps(), this.#orm).chapters.map((chapter) => ({
            indexes: chapter.steps.map(({ id }) => id - 1),
            resModel: chapter.resModel,
            viewTypes: chapter.viewTypes,
        }))
    );
    canCreateStep = computed(() => {
        const step = this.activeStep();
        return Boolean(this.view() && (!step || this.isComplete(step)));
    });

    setup() {
        const { generic_buttons, id, starting_view, steps, title } = this.props.tutorial;
        this.#genericButtons = generic_buttons;
        this.#startingView = starting_view;
        this.#appId = starting_view.app_id || null;
        this.#wasInApp = Boolean(this.props.isRestored);
        this.tutorialId = id;
        this.title = title;
        this.steps.set(
            steps.map((step) => ({ ...step, key: uniqueId("step") }))
        );
        this.#lastSaved = JSON.stringify(this.#getSavedSteps());
        this.#scheduleSave = useDebounced(() => this.#save(), this.constructor.saveDelay);
        this.props.registerFlush(() => this.#flush());
        this.#activate(0);
        const refresh = useThrottleForAnimation(() => this.refresh());
        const observer = new MutationObserver((records) => {
            if (records.some((record) => !this.#isOwnChange(record))) {
                refresh();
            }
        });
        const bus = usePlugin(GlobalBusPlugin).bus;
        useListener(bus, "ACTION_MANAGER:UI-UPDATED", () => {
            this.refresh();
            this.#checkApp();
        });
        useListener(window, "pointerdown", (ev) => this.#onPointerDown(ev), { capture: true });
        useListener(window, "pointerover", (ev) => this.#onHover(ev), { capture: true });
        useListener(window, "mousedown", (ev) => this.#onPick(ev), { capture: true });
        useListener(window, "click", (ev) => this.#onPick(ev), { capture: true });
        useListener(window, "keydown", (ev) => {
            if (ev.key === "Escape" && this.isPicking()) {
                this.#stopPicking();
            }
        });
        useListener(window, "scroll", refresh, { capture: true });
        useListener(document, "focusin", (ev) => {
            if (ev.target.closest?.(STEP_EDITING_SELECTOR)) {
                this.#isEditingStep = true;
            }
        });
        useListener(window, "resize", refresh);
        onMounted(() => {
            observer.observe(document, {
                attributes: true,
                characterData: true,
                childList: true,
                subtree: true,
            });
            this.refresh();
            if (this.#action.currentController) {
                this.#checkApp();
            }
            this.#scrollToActiveStep();
        });
        onWillDestroy(() => {
            observer.disconnect();
            this.#markHighlighted(new Map());
            this.previewAnchor(null);
            document.body.classList.remove(PICKING_CLASS);
        });
        useSortable({
            ref: this.stepsRef,
            enable: () => Boolean(this.stepsRef()),
            elements: ".o_tutorial_editor_step",
            groups: ".o_tutorial_editor_chapter",
            handle: ".o_tutorial_editor_step_handle",
            cursor: "grabbing",
            onDrop: ({ element, previous, next }) => {
                const from = Number(element.dataset.index);
                if (previous) {
                    const after = Number(previous.dataset.index);
                    this.moveStep(from, from < after ? after : after + 1);
                } else if (next) {
                    const before = Number(next.dataset.index);
                    this.moveStep(from, from < before ? before - 1 : before);
                }
            },
        });
    }

    anchorProposedStep() {
        this.anchorStepTo(this.anchorProposal().key);
        this.anchorProposal.set(null);
    }

    /** @param {string} key "type:name" of an element of the view */
    anchorStepTo(key) {
        const element = this.#elements.find((element) => element.key === key);
        if (element) {
            this.#anchorActiveStep(element.values);
        }
    }

    /** Saves and closes the editor on the tutorial form, once confirmed if some steps are incomplete */
    async close() {
        const incomplete = this.steps().filter(
            (step) => !this.isComplete(step) && !(step.isNew && !htmlToText(step.message).trim())
        );
        if (!incomplete.length) {
            return this.#close();
        }
        this.#dialog.add(ConfirmationDialog, {
            title: _t("Close the tutorial editor?"),
            body: _t(
                "Some steps aren't complete yet (their element or their message is missing): they will be lost."
            ),
            confirmLabel: _t("Close"),
            cancelLabel: _t("Cancel"),
            confirm: () => this.#close(),
            cancel: () => {},
        });
    }

    confirmRemoveStep(index) {
        this.#dialog.add(ConfirmationDialog, {
            title: _t("Delete this step?"),
            body: _t(
                "The step “%s” will be deleted from the tutorial.",
                this.getStepLabel(this.steps()[index])
            ),
            confirmLabel: _t("Delete"),
            cancelLabel: _t("Cancel"),
            confirm: () => this.removeStep(index),
            cancel: () => {},
        });
    }

    /** Adds a step after the active one, anchored to the first element of the view without a step yet */
    createStep() {
        if (!this.canCreateStep()) {
            return;
        }
        const index = this.activeStep() ? this.activeIndex() + 1 : this.steps().length;
        const steps = [...this.steps()];
        steps.splice(index, 0, {
            ...this.#getViewValues(this.view()),
            action_name: "",
            isNew: true,
            key: uniqueId("step"),
            label: "",
            menu_section: "",
            message: "",
            name: "",
            skippable: false,
            type: "dialog",
        });
        this.steps.set(steps);
        this.#activate(index);
        const anchorable = this.#findFirstAnchorable();
        if (anchorable) {
            this.#anchorActiveStep(anchorable);
        } else {
            this.#scheduleSave();
            this.refresh();
        }
    }

    getStepLabel(step) {
        return step.label || KINDS.find(([kind]) => kind === this.#getKind(step))[1];
    }

    getStepTypeLabel(step) {
        return step.name ? ELEMENT_TYPES[step.type] || "" : "";
    }

    getStepText(step) {
        return htmlToText(step.message);
    }

    /** @param {EditedStep} step whether it has its element (if anchored) and its message, saved then */
    isComplete(step) {
        const hasElement = step.type === "dialog" || (step.type !== "anchor" && Boolean(step.name));
        return Boolean(htmlToText(step.message).trim() && hasElement);
    }

    /** Moves a step (dragged in its chapter), the active step staying the same */
    moveStep(from, to) {
        if (from === to) {
            return;
        }
        const activeKey = this.activeStep()?.key;
        const steps = [...this.steps()];
        steps.splice(to, 0, ...steps.splice(from, 1));
        this.steps.set(steps);
        this.activeIndex.set(activeKey ? steps.findIndex(({ key }) => key === activeKey) : -1);
        this.#scheduleSave();
        this.refresh();
    }

    /** @param {string | null} key "type:name" of the element hovered in the list, null for none */
    previewAnchor(key) {
        this.#previewedElement?.removeAttribute(PREVIEWED_ATTRIBUTE);
        this.#previewedElement = (key && this.#elements.find((element) => element.key === key)?.anchor) || null;
        this.#previewedElement?.setAttribute(PREVIEWED_ATTRIBUTE, "");
        this.#previewedElement?.scrollIntoView({ block: "nearest" });
    }

    /** Follows the view displayed (on any change of the page), highlights its elements and previews the active step */
    refresh() {
        const root = getRoot();
        const view = getDisplayedView(root, this.#action) || null;
        if (JSON.stringify(this.view()) !== JSON.stringify(view)) {
            this.view.set(view);
        }
        this.#elements = view
            ? getAnchorableElements(root, {
                  genericButtons: this.#genericButtons,
                  menu: this.#menu,
                  orm: this.#orm,
                  serverActions: this.#getServerActions(view.resModel),
                  viewValues: this.#getViewValues(view),
              })
            : [];
        if (this.#isFirstStepToCreate && view?.actionId === this.#startingView.action_id) {
            this.#isFirstStepToCreate = false;
            if (!this.steps().length) {
                this.createStep();
                return;
            }
        }
        const active = this.activeStep();
        const isAnchoring = active && this.#getKind(active) === "anchor";
        this.#markHighlighted(view && isAnchoring ? this.#getHighlights(view) : new Map());
        if (!view || !active) {
            this.isActiveStepShown.set(false);
            Object.assign(this.pointerState, HIDDEN_POINTER);
            return;
        }
        const followingStep = { ...active, ...this.#getViewValues(view) };
        if (active.isNew && JSON.stringify(followingStep) !== JSON.stringify(active)) {
            this.#replaceActiveStep(followingStep);
        }
        this.#preview(root, view);
    }

    removeStep(index) {
        const steps = this.steps().filter((_step, stepIndex) => stepIndex !== index);
        this.steps.set(steps);
        if (this.activeIndex() > index || this.activeIndex() === steps.length) {
            this.#activate(this.activeIndex() - 1);
        } else if (this.activeIndex() === index) {
            this.#activate(index);
        }
        this.#scheduleSave();
        this.refresh();
    }

    /** @param {number} index activated, once the steps before it replayed if not displayed */
    async selectStep(index) {
        if (this.#isReplaying) {
            return;
        }
        if (index < 0 || this.#isStepShown(index)) {
            this.#activateAndStore(index);
            return;
        }
        await this.#replayTo(index);
    }

    /** @param {string} kind of the active step, an anchored step anchored to the first element of the view */
    setKind(kind) {
        if (kind === this.#getKind(this.activeStep())) {
            return;
        }
        const anchorable = kind === "anchor" && this.#findFirstAnchorable();
        if (anchorable) {
            this.#anchorActiveStep(anchorable);
        } else {
            this.updateStep({ type: KIND_TYPES[kind] });
        }
    }

    /** @param {Partial<EditedStep>} values of the active step, a new type putting it in the view displayed */
    updateStep(values) {
        const step = { ...this.activeStep(), ...values, isNew: false };
        if ("type" in values) {
            Object.assign(step, {
                action_name: "",
                label: "",
                menu_section: "",
                name: "",
                notebook_page: "",
                settings_app: "",
            });
            if (this.view()) {
                Object.assign(step, this.#getViewValues(this.view()));
            }
        }
        this.#replaceActiveStep(step);
        this.refresh();
    }

    #activate(index) {
        this.activeIndex.set(index);
        this.editorKey.set(this.editorKey() + 1);
        requestAnimationFrame(() => this.#scrollToActiveStep());
    }

    #activateAndStore(index) {
        this.#activate(index);
        this.#scheduleSave();
        this.refresh();
    }

    #anchorActiveStep(values) {
        const step = {
            ...this.activeStep(),
            ...values,
            ...this.#getViewValues(this.view()),
            isNew: false,
        };
        if (step.type === "field" || step.type === "menu_item") {
            step.skippable = false;
        }
        this.#replaceActiveStep(step);
        this.refresh();
    }

    /** Asks to close the editor once the app of the starting menu left */
    #checkApp() {
        const isHomeMenu = this.#action.currentController?.action?.tag === "menu";
        const isInApp = !isHomeMenu && this.#menu.getCurrentApp()?.id === this.#appId;
        const hasLeft = this.#wasInApp && !isInApp;
        this.#wasInApp = isInApp;
        if (!this.#appId || !hasLeft || this.#isReplaying || this.#isLeavingDialogOpen) {
            return;
        }
        this.#isLeavingDialogOpen = true;
        this.#dialog.add(
            ConfirmationDialog,
            {
                title: _t("Leave the tutorial editor?"),
                body: _t(
                    "You're leaving the app of the tutorial: close the editor first (its changes are saved)."
                ),
                confirmLabel: _t("Close the editor"),
                cancelLabel: _t("Back to the tutorial"),
                confirm: () => this.close(),
                cancel: () => openStartingView(this.#startingView, this.#action, this.#menu),
            },
            { onClose: () => (this.#isLeavingDialogOpen = false) }
        );
    }

    async #close() {
        if (!(await this.#flush())) {
            return;
        }
        const action = this.#action;
        this.props.onClose();
        await action.doAction("web_tutorial.tutorial_action", { clearBreadcrumbs: true });
        await action.switchView("form", { resId: this.tutorialId });
    }

    /**
     * Does the active step as in the tutorial (Next), once complete, then
     * activates the next one; the required fields left empty but its own are
     * filled in before, for it to save the record if it does
     */
    async #doActiveStep(step, root) {
        const active = this.activeStep();
        if (!this.isComplete(active)) {
            const missing = htmlToText(active.message).trim() ? _t("its element") : _t("its message");
            this.#notification.add(_t("Complete the step first: %s is missing.", missing), { type: "warning" });
            return;
        }
        try {
            await fillRequiredFields(root, step);
            await step.perform(root);
        } catch (error) {
            if (error.name !== "HootTimingError") {
                throw error;
            }
        }
        this.#activateAndStore(
            this.activeIndex() < this.steps().length - 1 ? this.activeIndex() + 1 : -1
        );
    }

    /** @returns {Object | null} the values of the first default element without a step in the view, of the first one otherwise */
    #findFirstAnchorable() {
        if (!this.view()) {
            return null;
        }
        const numbers = this.#getStepNumbers(this.view());
        const defaults = this.#elements.filter(({ isDefault }) => isDefault);
        const isFree = ({ key }) => !numbers[key]?.some((number) => number !== this.activeIndex() + 1);
        return (defaults.find(isFree) || defaults[0])?.values || null;
    }

    /** @returns {Promise<boolean>} whether nothing is left to save */
    #flush() {
        this.#scheduleSave.cancel();
        return this.#save();
    }

    /** @returns {Map<HTMLElement, string>} the elements to highlight: "eligible", or the numbers of their steps */
    #getHighlights(view) {
        const numbers = this.#getStepNumbers(view);
        const highlights = new Map();
        for (const { highlighted, key } of this.#elements) {
            if (highlighted && (!highlights.has(highlighted) || numbers[key])) {
                highlights.set(highlighted, numbers[key]?.join(", ") || "eligible");
            }
        }
        return highlights;
    }

    #getKind(step) {
        return step.type === "dialog" ? "help" : "anchor";
    }

    /** @returns {Object[]} the steps to save (see `web_tutorial.tutorial.save_editor_steps`), the incomplete saved ones kept as is */
    #getSavedSteps() {
        return this.steps()
            .map((step) =>
                this.isComplete(step)
                    ? {
                          action_id: step.action_id,
                          id: step.id || false,
                          key: step.key,
                          message: step.message,
                          name: step.type === "dialog" ? false : step.name,
                          res_model: step.res_model,
                          skippable: step.skippable,
                          type: step.type,
                          view_types: step.view_types,
                      }
                    : { id: step.id || false, key: step.key }
            )
            .filter(({ id, type }) => id || type);
    }

    /** @returns {[string, string][]} the server actions of the model, loaded once */
    #getServerActions(resModel) {
        if (!this.#serverActions.has(resModel)) {
            this.#serverActions.set(resModel, null);
            this.#orm.call("web_tutorial.step", "get_server_action_options", [resModel]).then((actions) => {
                this.#serverActions.set(resModel, actions);
                this.refresh();
            });
        }
        return this.#serverActions.get(resModel) || [];
    }

    /** @returns {Object} the numbers of the steps anchored to each element ("type:name") of the view */
    #getStepNumbers(view) {
        const tutorial = makeTutorial(this.steps(), this.#orm);
        const numbers = {};
        this.steps().forEach((step, index) => {
            if (step.name && tutorial.steps[index].chapter.isOfView(view)) {
                (numbers[`${step.type}:${step.name}`] ||= []).push(index + 1);
            }
        });
        return numbers;
    }

    /**
     * @returns {Object} the values of a step in the view: in all the views of
     *   its action; without action (e.g. a dialog), in the views of its type
     *   of its model, not to join the chapter before it
     */
    #getViewValues(view) {
        return {
            action_id: view.actionId || false,
            res_model: view.resModel,
            view_types: view.actionId ? [] : [view.type],
        };
    }

    /** @param {MutationRecord} record whether it's a change of the editor, not to follow */
    #isOwnChange(record) {
        if ([HIGHLIGHT_ATTRIBUTE, PREVIEWED_ATTRIBUTE].includes(record.attributeName)) {
            return true;
        }
        const el = record.target instanceof Element ? record.target : record.target.parentElement;
        return Boolean(el?.closest(EDITOR_SELECTOR));
    }

    #isStepShown(index) {
        const root = getRoot();
        const view = getDisplayedView(root, this.#action);
        const step = makeTutorial(this.steps(), this.#orm).steps[index];
        return Boolean(view && step.chapter.isShownIn(root, view) && step.findAnchor(root));
    }

    #markHighlighted(highlights) {
        for (const el of this.#highlightedElements) {
            if (!highlights.has(el)) {
                el.removeAttribute(HIGHLIGHT_ATTRIBUTE);
            }
        }
        for (const [el, value] of highlights) {
            if (el.getAttribute(HIGHLIGHT_ATTRIBUTE) !== value) {
                el.setAttribute(HIGHLIGHT_ATTRIBUTE, value);
            }
        }
        this.#highlightedElements = new Set(highlights.keys());
    }

    /**
     * Notes whether the click edits the active step, before it moves the
     * focus; keeps open what the pointer points in (e.g. the menu of its item)
     * when clicking in the pointer, in the list of the elements, or on the
     * button anchoring the step to the element hovered (e.g. an item of a menu)
     */
    #onPointerDown(ev) {
        if (this.#onPick(ev)) {
            return;
        }
        const target = ev.target instanceof Element ? ev.target : null;
        this.#isEditingStep = Boolean(target?.closest(STEP_EDITING_SELECTOR));
        if (target?.closest(".o_tutorial_editor_anchor, .o_tutorial_pointer, .o_tutorial_step_editor_elements")) {
            ev.stopImmediatePropagation();
        }
    }

    /** @returns {import("@web_tutorial/editor/anchorable_elements").AnchorableElement | undefined} the element of the view the click on the target does */
    #findElement(target) {
        const root = getRoot();
        return target.closest?.(EDITOR_SELECTOR)
            ? undefined
            : this.#elements.find(({ step }) => step.isDoneBy(root, target));
    }

    /**
     * While picking the element of the active step, swallows the clicks, not
     * to do them in the page: the element clicked anchors the step, a click
     * elsewhere shows its pointer back
     * @returns {boolean} whether it swallowed the event
     */
    #onPick(ev) {
        if (!this.isPicking()) {
            return false;
        }
        ev.preventDefault();
        ev.stopImmediatePropagation();
        if (ev.type === "click") {
            const found = this.#findElement(ev.target);
            this.#stopPicking();
            if (found) {
                this.anchorStepTo(found.key);
            }
        }
        return true;
    }

    #onHover(ev) {
        if (ev.target.closest?.(".o_tutorial_editor_anchor")) {
            return;
        }
        if (this.isPicking()) {
            this.previewAnchor(this.#findElement(ev.target)?.key || null);
            return;
        }
        const active = this.activeStep();
        const found = active && this.#getKind(active) === "anchor" && this.#findElement(ev.target);
        if (!found || found.key === `${active.type}:${active.name}`) {
            this.anchorProposal.set(null);
            return;
        }
        const el = found.highlighted || ev.target.closest(found.step.selector || "*") || ev.target;
        const { top, right, height } = el.getBoundingClientRect();
        this.anchorProposal.set({ key: found.key, top: top + height / 2, left: right });
    }

    /**
     * Previews the active step with the pointer of the tutorials, its bubble
     * editing it, if shown in the view; only pointing what leads to its element
     * (e.g. the menu of its item), Next opening it, unless editing
     */
    #preview(root, view) {
        const active = this.activeStep();
        const step = makeTutorial(this.steps(), this.#orm).steps[this.activeIndex()];
        const anchor = step.chapter.isShownIn(root, view) && step.findAnchor(root);
        this.isActiveStepShown.set(Boolean(anchor));
        if (!anchor) {
            Object.assign(this.pointerState, HIDDEN_POINTER);
            return;
        }
        if (step.leadsToStep(anchor) && !this.#isEditingStep) {
            this.stepEditor.set(null);
            this.#point(getStepPointer(step, anchor, () => anchor.click()));
            return;
        }
        const kind = this.#getKind(active);
        const activeKey = active.name ? `${active.type}:${active.name}` : "";
        const anchorOptions = this.#elements.map(({ key, label, values }) => ({
            key,
            label,
            typeLabel: ELEMENT_TYPES[values.type],
        }));
        if (activeKey && !anchorOptions.some(({ key }) => key === activeKey)) {
            anchorOptions.unshift({
                key: activeKey,
                label: active.label || active.name,
                typeLabel: ELEMENT_TYPES[active.type] || "",
            });
        }
        this.stepEditor.set({
            anchorKey: kind === "anchor" ? activeKey : "",
            anchorOptions: kind === "anchor" ? anchorOptions : [],
            kind,
        });
        this.#point(getStepPointer(step, anchor, () => this.#doActiveStep(step, root)));
    }

    startPicking() {
        this.anchorProposal.set(null);
        this.isPicking.set(true);
        document.body.classList.add(PICKING_CLASS);
    }

    #stopPicking() {
        this.previewAnchor(null);
        this.isPicking.set(false);
        document.body.classList.remove(PICKING_CLASS);
    }

    #point(pointed) {
        const rect = pointed.trigger?.getBoundingClientRect();
        Object.assign(this.pointerState, {
            ...pointed,
            alwaysOpen: true,
            onSkip: undefined,
            triggerRect: rect ? `${rect.top},${rect.left},${rect.width},${rect.height}` : "",
        });
    }

    /**
     * Replays the tutorial up to the step, then activates it: does each step
     * before it as Next does, from the last one displayed (not to create its
     * record again), else from the starting view; a step not displayed in
     * time stops the replay there
     * @param {number} index
     */
    async #replayTo(index) {
        const steps = makeTutorial(this.steps(), this.#orm).steps;
        const isReplayed = (step) => step.type !== "dialog" && !step.skippable;
        let start = index - 1;
        while (start >= 0 && !(isReplayed(steps[start]) && this.#isStepShown(start))) {
            start--;
        }
        this.#isReplaying = true;
        this.#activate(-1);
        this.refresh();
        let reached = index;
        try {
            if (start < 0) {
                start = 0;
                await openStartingView(this.#startingView, this.#action, this.#menu);
            }
            for (let stepIndex = start; stepIndex < index; stepIndex++) {
                const step = steps[stepIndex];
                if (!isReplayed(step)) {
                    continue;
                }
                await this.#rpcs.waitForIdle();
                const root = await waitUntil(
                    () => {
                        const root = getRoot();
                        const view = getDisplayedView(root, this.#action);
                        return view && step.chapter.isShownIn(root, view) && step.findAnchor(root) && root;
                    },
                    { timeout: this.constructor.replayTimeout }
                ).catch(() => null);
                if (!root) {
                    reached = stepIndex;
                    this.#notification.add(
                        _t("The step %s isn't displayed: the replay stopped there.", stepIndex + 1),
                        { type: "warning" }
                    );
                    break;
                }
                await fillRequiredFields(root, step);
                await step.perform(root);
            }
            await this.#rpcs.waitForIdle();
        } finally {
            this.#isReplaying = false;
            this.#activateAndStore(reached);
        }
    }

    #replaceActiveStep(step) {
        const steps = [...this.steps()];
        steps[this.activeIndex()] = step;
        this.steps.set(steps);
        this.#scheduleSave();
    }

    /** @returns {Promise<boolean>} whether nothing is left to save, a failure being notified */
    async #save() {
        return this.#savingMutex.exec(async () => {
            const steps = this.#getSavedSteps();
            if (JSON.stringify(steps) === this.#lastSaved) {
                return true;
            }
            try {
                const ids = await this.#orm.silent.call("web_tutorial.tutorial", "save_editor_steps", [
                    [this.tutorialId],
                    steps,
                ]);
                this.steps.set(this.steps().map((step) => ({ ...step, id: step.id || ids[step.key] })));
                this.#lastSaved = JSON.stringify(this.#getSavedSteps());
                return true;
            } catch (error) {
                this.#notification.add(error.data?.message || error.message, {
                    title: _t("The tutorial couldn't be saved"),
                    type: "danger",
                });
                return false;
            }
        });
    }

    #scrollToActiveStep() {
        const list = this.stepsRef();
        const active = list && queryFirst(".o_tutorial_editor_step.o_active", { root: list });
        active?.scrollIntoView({ block: "nearest" });
    }
}
