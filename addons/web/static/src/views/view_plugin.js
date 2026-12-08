import { computed, Plugin, Registry, t, useConfig, usePlugin } from "@odoo/owl";

/**
 * A view, as a plugin: the definition of a view type such as "hierarchy",
 * shared by the controller of the view and every component below it.
 *
 * This class is abstract: each view type extends it, and registers its class in
 * `views` under the view type, or under a js_class. The `View` component looks
 * there first, then in the legacy registry of view descriptors. For a view
 * plugin, it provides the plugin to the controller of the view and to the
 * components below it, which get it with `useView()`.
 *
 * Every view plugin keeps the id of `ViewPlugin`, so that `useView()`, that is
 * `usePlugin(ViewPlugin)`, gets the plugin of the current view, whatever its
 * class.
 *
 * The static properties are what `View` reads before the plugin is created, as
 * it does from a legacy view descriptor: `Controller` is the component it
 * renders, and `searchMenuTypes`, `display`, `SearchModel`, `canOrderByCount`,
 * `hideCustomGroupBy`, `hideDateSearchItems`, `ControlPanel` and `SearchPanel`
 * are optional. The instance takes the place of the `props` function of a
 * descriptor: it computes what the components of the view need from the props
 * of the view, in `this.props`. Each view plugin implements `parseArch`, which
 * gives `archInfo`.
 *
 *     class HierarchyViewPlugin extends ViewPlugin {
 *         static type = "hierarchy";
 *         static Controller = HierarchyController;
 *
 *         Renderer = HierarchyRenderer;
 *
 *         parseArch() {
 *             return new HierarchyArchParser().parse(this.props.arch);
 *         }
 *     }
 *     views.add("hierarchy", HierarchyViewPlugin);
 */
export class ViewPlugin extends Plugin {
    static id = "ViewPlugin";
    /** @type {string} */
    static type = "";
    /** @type {import("@odoo/owl").ComponentConstructor | null} */
    static Controller = null;

    /**
     * The props of the view: the ones `View` computes for the view (`arch`,
     * `fields`, `resModel`, ...), and the ones of the search (`context`,
     * `domain`, `groupBy`, `orderBy`, `display`), which follow the search.
     *
     * @type {Record<string, any>}
     */
    props = useConfig("props");

    /**
     * The arch of the view, as `parseArch` parses it. It is parsed again when a
     * prop that `parseArch` reads changes.
     */
    archInfo = computed(() => this.parseArch());

    /**
     * Parses the arch of the view, `this.props.arch`, into what the components
     * of the view need. Each view plugin implements it.
     *
     * @returns {any} the value of `archInfo`
     */
    parseArch() {
        throw new Error(`${this.constructor.name} does not implement parseArch`);
    }
}

/**
 * The view plugins, by view type or js_class.
 */
export const views = new Registry({
    name: "views",
    validation: t.customValidator(
        t.function(),
        (ViewPluginClass) => ViewPluginClass.prototype instanceof ViewPlugin,
        "a view must be a class that extends ViewPlugin"
    ),
});

/**
 * The plugin of the current view.
 *
 * @returns {ViewPlugin}
 */
export function useView() {
    return usePlugin(ViewPlugin);
}
