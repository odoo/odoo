import {
    Component,
    computed,
    onWillStart,
    Plugin,
    Registry,
    t,
    useConfig,
    useOnChange,
    usePlugin,
} from "@odoo/owl";
import { Model } from "@web/model/model";
import { useEnv } from "@web/owl2/utils";
import { SEARCH_KEYS } from "@web/search/with_search/with_search";

/**
 * The description of a view, as `View` computes it from the action and the
 * server. It doesn't change: a view loaded again gets a new plugin.
 */
export const viewDescrType = t.object({
    resModel: t.string(),
    arch: t.instanceOf(Element),
    fields: t.object(),
    relatedModels: t.object().optional(),
    info: t.object(),
    className: t.string(),
    searchMenuTypes: t.array(t.string()),
    useSampleModel: t.boolean(),
    buttonTemplate: t.string().optional(),
    state: t.object().optional(),
    globalState: t.object().optional(),
    createRecord: t.function().optional(),
    selectRecord: t.function().optional(),
    updateActionState: t.function().optional(),
    limit: t.number().optional(),
    resId: t.or([t.number(), t.boolean()]).optional(),
    resIds: t.array().optional(),
    noBreadcrumbs: t.boolean().optional(),
});

/**
 * The search of a view. It is reactive: it follows the search.
 */
export const viewSearchType = t.object({
    context: t.object(),
    domain: t.array(),
    groupBy: t.array(t.string()),
    orderBy: t.array(t.object()),
});

/**
 * Abstract view. Each view type extends it, implements `parseArch` and
 * registers itself in `viewRegistry`. `View` provides it above the controller,
 * and components get it with `useView()`. Subclasses keep the `ViewPlugin` id,
 * so `useView()` finds the current view whatever its class.
 *
 * It creates the model of the view and loads it before the controller is
 * created, then again when the search changes.
 */
export class ViewPlugin extends Plugin {
    static id = "ViewPlugin";
    /** @type {string} */
    static type = "";
    static Controller = Component;
    static Renderer = Component;
    static Model = Model;

    descr = useConfig("descr", viewDescrType);
    search = useConfig("search", viewSearchType);

    /** The template of the buttons of the control panel. */
    buttonTemplate = "";

    /**
     * The arch of the view, as `parseArch` parses it.
     */
    archInfo = computed(() => this.parseArch());

    /**
     * Parses the arch of the view, `this.descr.arch`, into what the components
     * of the view need. Each view plugin implements it.
     *
     * @returns {any} the value of `archInfo`
     */
    setup() {
        if (this.descr.buttonTemplate) {
            this.buttonTemplate = this.descr.buttonTemplate;
        }

        const { Model } = /** @type {typeof ViewPlugin} */ (this.constructor);
        this.model = new Model(useEnv(), this.modelParams());

        const getSearchParams = () =>
            Object.fromEntries(SEARCH_KEYS.map((key) => [key, this.search[key]]));
        onWillStart(async () => {
            await this.model.load(getSearchParams());
            this.model.whenReady.resolve();
        });
        useOnChange(
            () => SEARCH_KEYS.map((key) => this.search[key]),
            async () => {
                await this.model.load(getSearchParams());
                // render the view with the new data
                this.model.bus.trigger("update");
            },
            { initialRun: false }
        );
    }

    parseArch() {
        throw new Error(`${this.constructor.name} does not implement parseArch`);
    }

    /**
     * The params of the model of the view.
     *
     * @returns {Record<string, any>}
     */
    modelParams() {
        return {};
    }
}

/**
 * The view plugins, by view type or js_class.
 */
export const viewRegistry = new Registry({ name: "views", validation: t.constructor(ViewPlugin) });

/**
 * The plugin of the current view.
 *
 * @returns {ViewPlugin}
 */
export function useView() {
    return usePlugin(ViewPlugin);
}
