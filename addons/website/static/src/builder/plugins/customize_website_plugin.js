import {
    isCSSVariable,
    setBuilderCSSVariables,
    getBgImageURLFromEl,
} from "@html_builder/utils/utils_css";
import { Plugin, shared } from "@html_editor/plugin";
import { getCSSVariableValue, getHtmlStyle } from "@html_editor/utils/formatting";
import { parseHTML } from "@html_editor/utils/html";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { isColorGradient, isCSSColor } from "@web/core/utils/colors";
import { debounce } from "@web/core/utils/timing";
import { withSequence } from "@html_editor/utils/resource";
import { BuilderAction } from "@html_builder/core/builder_action";
import { renderToElement } from "@web/core/utils/render";
import { CompositeAction } from "@html_builder/core/composite_action_plugin";
import { ImagePositionOverlay } from "@html_builder/plugins/image/image_position_overlay";
import { loadImage } from "@html_editor/utils/image_processing";

/**
 * A previewed value: written in `file` on save, unless `pending` is undefined.
 * A live one is set inline on the page's root instead of compiled (see
 * `LIVE_VARIABLES`).
 *
 * @typedef {{ file: string, pending?: string|number, live?: boolean }} PreviewEntry
 * @typedef {Object<string, PreviewEntry>} PreviewState by name
 *
 * @typedef {((colors: string[]) => void)[]} on_website_color_updated_handlers
 */

export const NO_IMAGE_SELECTION = Symbol.for("NoImageSelection");
export const USER_VALUES_URL = "/website/static/src/scss/options/user_values.scss";
const COLOR_FILES_URL = "/website/static/src/scss/options/colors/";
export const PALETTE_URL = `${COLOR_FILES_URL}user_color_palette.scss`;
const THEME_PALETTE_URL = `${COLOR_FILES_URL}user_theme_color_palette.scss`;
const GRAY_PALETTE_URL = `${COLOR_FILES_URL}user_gray_color_palette.scss`;
// What a palette switch resets besides the palette and gray colors (see the
// server's `_get_color_palette_resets`).
const PALETTE_RESET_STATUS_COLORS = ["success", "info", "warning", "danger"];
const PALETTE_RESET_GRADIENTS = [
    "menu-gradient",
    "menu-secondary-gradient",
    "footer-gradient",
    "copyright-gradient",
    "breadcrumb-gradient",
    ...[1, 2, 3, 4, 5].map((i) => `o-cc${i}-bg-gradient`),
];
const NO_PREVIEW = { css: null, font_urls: [] };
// The live values that other compiled values derive from (sizes computed from
// the base font size, modules' rules): set inline at once, which is close, and
// compiled too, which gives the rest about a second later.
const COMPILED_LIVE_VARIABLES = new Set([
    "font-size-base",
    ...[1, 2, 3, 4, 5, 6].map((level) => `h${level}-font-size`),
    ...[1, 2, 3, 4].map((level) => `display-${level}-font-size`),
    ...["", "-sm", "-lg"].flatMap((size) => [
        `btn-font-size${size}`,
        ...["padding-y", "padding-x", "font-size", "border-radius"].map(
            (part) => `input-${part}${size}`
        ),
    ]),
    "input-border-width",
    ...["top", "right", "bottom", "left"].map((side) => `input-border-${side}-width`),
]);
// The live values Bootstrap compiles: website's re-declared rules read them as
// `--o-bs-<name>`, as web prints them (see `o-after-bootstrap`).
const BOOTSTRAP_LIVE_VARIABLES = [
    "headings-line-height",
    "headings-margin-bottom",
    "headings-font-weight",
    "display-font-weight",
    "lead-font-weight",
    "font-weight-bolder",
    "btn-font-weight",
    ...["", "-sm", "-lg"].flatMap((size) =>
        ["padding-y", "padding-x", "border-radius"].map((part) => `btn-${part}${size}`)
    ),
    ...COMPILED_LIVE_VARIABLES,
];
// The values the page's CSS reads through `var(--<name>)` whatever the
// compile: set inline on the page's root, they are previewed at once.
const LIVE_VARIABLES = new Set([
    "body-line-height",
    ...["", "-sm", "-lg"].flatMap((size) =>
        ["offset-x", "offset-y", "blur-radius", "spread-radius", "color"].map(
            (part) => `box-shadow${size}-${part}`
        )
    ),
    "portal-card-gap",
    "paragraph-margin-top",
    "paragraph-margin-bottom",
    "body-image-pattern-width",
    "body-image-pattern-height",
    "btn-primary-outline-border-width",
    "btn-secondary-outline-border-width",
    "sidebar-width",
    "logo-height",
    "menu-box-shadow-style",
    "headings-margin-top",
    ...["h2", "h3", "h4", "h5", "h6"].flatMap((level) =>
        ["line-height", "margin-top", "margin-bottom"].map((part) => `${level}-${part}`)
    ),
    ...[1, 2, 3, 4].map((level) => `display-${level}-line-height`),
    ...BOOTSTRAP_LIVE_VARIABLES,
]);

/**
 * Whether values are all live (see `LIVE_VARIABLES`). A reset is not: only
 * the compile knows the default value.
 *
 * @param {Object<string, string>} variables
 * @param {string} [nullValue="null"]
 */
function areLiveValues(variables, nullValue = "null") {
    return Object.entries(variables).every(
        ([name, value]) => LIVE_VARIABLES.has(name) && value && value !== nullValue
    );
}

export class CustomizeWebsitePlugin extends Plugin {
    static id = "customizeWebsite";
    static dependencies = [
        "builderActions",
        "savePlugin",
        "edit_interaction",
        "websiteBridge",
        "operation",
        "history",
        "builderOverlay",
    ];
    static shared = shared([
        "customizeWebsiteColors",
        "customizeWebsiteVariables",
        "previewColorPalette",
        "setPreviewCSS",
        "loadTemplateKey",
        "makeSCSSCusto",
        "toggleTemplate",
        "populateCache",
        "loadConfigKey",
        "getConfigKey",
        "getWebsiteVariableValue",
        "getPendingThemeRequests",
        "setPendingThemeRequests",
        "isPluginDestroyed",
        "reloadBundles",
        "setViewsOnSave",
        "hideOverlaysDuringPreview",
    ]);

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            CustomizeWebsiteVariableAction,
            CustomizeWebsiteSubVariablesAction,
            CustomizeWebsiteColorAction,
            SwitchThemeAction,
            AddLanguageAction,
            CustomizeButtonStyleAction,
            WebsiteConfigAction,
            PreviewableWebsiteConfigAction,
            TemplatePreviewableWebsiteConfigAction,
            SelectTemplateAction,
            ToggleBodyBgImageAction,
            ReplaceBodyBgImageAction,
            RemoveBodyBgImageAction,
            BodyBgPositionOverlayAction,
        },
        color_combination_providers: withSequence(5, (el, actionParam) => {
            const combination = actionParam.combinationColor;
            if (combination) {
                const style = getHtmlStyle(this.document);
                return `o_cc${getCSSVariableValue(combination, style)}`;
            }
        }),
        on_ready_to_save_document_handlers: this.onSave.bind(this),
        // The builder ends a preview by restoring the savepoint it made before
        on_savepoint_restored_handlers: this.showOverlaysAfterPreview.bind(this),
        // The snippets' previews show the pending values too.
        snippet_preview_dialog_stylesheets_processors: (params) => {
            this.setPreviewCSS(params.iframe.contentDocument);
            return params;
        },
    };

    hideOverlaysDuringPreview() {
        this.overlaysHiddenByPreview = true;
        this.dependencies.builderOverlay.toggleOverlayContainer(false);
    }

    showOverlaysAfterPreview() {
        if (this.overlaysHiddenByPreview) {
            this.overlaysHiddenByPreview = false;
            this.dependencies.builderOverlay.toggleOverlayContainer(true);
        }
    }

    async onSave() {
        if (this.viewsToEnableOnSave.size || this.viewsToDisableOnSave.size) {
            await rpc("/website/theme_customize_data", {
                is_view_data: true,
                enable: [...this.viewsToEnableOnSave],
                disable: [...this.viewsToDisableOnSave],
                reset_view_arch: false,
            });
        }
        // No bundle reload: the iframe is reloaded after save.
        for (const [url, values] of Object.entries(this.getPendingValuesByUrl())) {
            await this.makeSCSSCusto(url, values);
        }
    }
    cache = {};
    activeRecords = {};
    activeTemplateViews = {};
    viewsToEnableOnSave = new Set();
    viewsToDisableOnSave = new Set();
    pendingViewRequests = new Set();
    pendingAssetRequests = new Set();
    /**
     * @typedef {{
     *  isViewData: boolean,
     *  shouldReset: boolean,
     *  toEnable: Set<string>,
     *  toDisable: Set<string>,
     *  def: Deferred,
     * }} pendingThemeRequest
     */
    /**
     * @type pendingThemeRequest[]
     */
    pendingThemeRequests = [];
    /**
     * By file, in the order they are saved (a palette switch resets the
     * colors): the values to write in it on save.
     *
     * @type {Object<string, Object<string, string|number>>}
     */
    pendingValues = Object.fromEntries(
        [USER_VALUES_URL, PALETTE_URL, THEME_PALETTE_URL, GRAY_PALETTE_URL].map((url) => [url, {}])
    );
    /** The live values set inline on the page's root, by name. */
    liveValues = {};
    /** The update of the preview CSS after undo or redo (see `previewStep`). */
    replayedPreviewCSS = null;
    /** The latest request of the preview CSS (see `updatePreviewCSS`). */
    previewCSSRequest = null;
    /** The latest preview CSS and the font URLs it uses (see `updatePreviewCSS`). */
    preview = NO_PREVIEW;
    resolves = {};
    getPendingThemeRequests() {
        return this.pendingThemeRequests;
    }
    setPendingThemeRequests(pendingThemeRequests) {
        this.pendingThemeRequests = pendingThemeRequests;
    }
    getWebsiteVariableValue(variable) {
        const style = getHtmlStyle(this.document);
        let finalValue = getCSSVariableValue(variable, style);
        /* TODO dedicated action ?
        if (!params.colorNames) {
            return finalValue;
        }
        */
        let tempValue = finalValue;
        while (tempValue) {
            finalValue = tempValue;
            if (tempValue !== "" && Number.isFinite(Number(tempValue))) {
                // the CSS variable value is a number and not a variable name.
                break;
            }
            tempValue = getCSSVariableValue(tempValue.replaceAll("'", ""), style);
            if (tempValue === finalValue) {
                // the CSS variable value is identical to its name.
                break;
            }
        }
        // Unquote value
        if (finalValue.startsWith(`'`)) {
            finalValue = finalValue.substring(1, finalValue.length - 1);
        }
        return finalValue;
    }
    /**
     * Sets website variables, written in `user_values.scss` on save (see
     * `previewValues`).
     *
     * @param {Object<string, string>} variables
     * @param {string} [nullValue="null"]
     * @param {boolean} [clean=false] whether to reset the variables instead
     * @param {boolean} [reloadBundles=true]
     * @param {boolean} [isPreviewing=false] see `previewValues`
     */
    async customizeWebsiteVariables(
        variables = {},
        nullValue = "null",
        clean = false,
        reloadBundles = true,
        isPreviewing = false
    ) {
        if (!Object.keys(variables).length) {
            return;
        }
        if (clean) {
            variables = Object.fromEntries(Object.keys(variables).map((name) => [name, nullValue]));
        }
        await this.previewValues(
            USER_VALUES_URL,
            variables,
            nullValue,
            reloadBundles,
            isPreviewing
        );
    }
    /**
     * Sets values as pending, written in a file on save, as one history step.
     *
     * @param {string} file
     * @param {Object<string, string|number>} values
     * @param {string} [nullValue="null"] what an empty value is written as
     * @param {boolean} [reloadBundles=true] whether to update the page's CSS
     *        now (see `updatePreviewCSS`), else a later call does
     * @param {boolean} [isPreviewing=false] whether it's a preview (hover,
     *        typing), which only sets the live values inline: the change
     *        itself compiles what it needs
     */
    async previewValues(
        file,
        values,
        nullValue = "null",
        reloadBundles = true,
        isPreviewing = false
    ) {
        const state = {};
        for (const [name, value] of Object.entries(values)) {
            state[name] = {
                file,
                pending: value || nullValue,
                live: areLiveValues({ [name]: value }, nullValue),
            };
        }
        const needsCompile = this.previewStep(state, !isPreviewing);
        if (reloadBundles && needsCompile) {
            await this.updatePreviewCSS();
        }
    }
    /**
     * Previews values as one history step: undo and redo set the previous or
     * next values again, and update the page's CSS.
     *
     * @param {PreviewState} state
     * @param {boolean} [compile=true] whether the step may compile
     * @returns {boolean} whether the compiled values change, so that the
     *          page's CSS must be compiled again
     */
    previewStep(state, compile = true) {
        const previous = {};
        for (const [name, { file }] of Object.entries(state)) {
            previous[name] = {
                file,
                pending: this.pendingValues[file][name],
                live: name in this.liveValues,
            };
        }
        const needsCompile =
            compile &&
            [state, previous].some((stepState) =>
                Object.entries(stepState).some(
                    ([name, { pending, live }]) =>
                        pending !== undefined && (!live || COMPILED_LIVE_VARIABLES.has(name))
                )
            );
        // The change itself: its caller updates the page's CSS.
        let isStaged = false;
        const setState = (stepState) => {
            this.setPreviewState(stepState);
            if (isStaged && needsCompile) {
                // Once for all the steps undone or redone together.
                this.replayedPreviewCSS ??= Promise.resolve().then(() => {
                    this.replayedPreviewCSS = null;
                    return this.updatePreviewCSS();
                });
            }
        };
        this.dependencies.history.stageCustomOperation({
            apply: () => setState(state),
            revert: () => setState(previous),
        });
        isStaged = true;
        return needsCompile;
    }
    /**
     * Same as `customizeWebsiteVariables`, for colors (written in their own
     * files).
     *
     * @param {Object<string, string>} colors
     * @param {Object} [options]
     * @param {string} [options.colorType] the file: "theme", "gray", or the
     *        palette's by default
     * @param {string} [options.combinationColor] the color preset's variable,
     *        set when a color is a color preset (`o_cc<n>`)
     * @param {string} [options.nullValue="null"]
     * @param {boolean} [options.resetCcOnEmpty] whether an empty color also
     *        resets the color preset
     * @param {boolean} [options.reloadBundles=true]
     */
    async customizeWebsiteColors(
        colors = {},
        { colorType, combinationColor, nullValue, resetCcOnEmpty, reloadBundles = true } = {}
    ) {
        const file = { theme: THEME_PALETTE_URL, gray: GRAY_PALETTE_URL }[colorType] ?? PALETTE_URL;

        const finalColors = {};
        for (const [colorName, color] of Object.entries(colors)) {
            finalColors[colorName] = color;
            if (color) {
                const isColorCombination = /^o_cc[12345]$/.test(color);
                if (isColorCombination) {
                    finalColors[combinationColor] = parseInt(color.substring(4));
                    finalColors[colorName] = "";
                } else if (isCSSVariable(color)) {
                    const customProperty = color.match(/var\(--(.+?)\)/)[1];
                    finalColors[colorName] = this.getWebsiteVariableValue(customProperty);
                } else if (!isCSSColor(color)) {
                    finalColors[colorName] = `'${color}'`;
                }
            } else {
                if (resetCcOnEmpty) {
                    finalColors[combinationColor] = "";
                }
                finalColors[colorName] = "";
            }
        }
        await this.previewValues(file, finalColors, nullValue, reloadBundles);
    }
    /**
     * Previews a palette switch. On save, the server resets the colors when
     * it writes the palette's name, and the colors changed afterwards are
     * written after it (see `onSave`): the pending values it resets are
     * dropped.
     *
     * @param {string} paletteName as written in SCSS (quoted)
     */
    async previewColorPalette(paletteName) {
        const state = { "color-palettes-name": { file: USER_VALUES_URL, pending: paletteName } };
        const reset = (file, names = Object.keys(this.pendingValues[file])) => {
            for (const name of names.filter((name) => name in this.pendingValues[file])) {
                state[name] = { file, pending: undefined };
            }
        };
        reset(USER_VALUES_URL, PALETTE_RESET_GRADIENTS);
        reset(PALETTE_URL);
        reset(THEME_PALETTE_URL, PALETTE_RESET_STATUS_COLORS);
        reset(GRAY_PALETTE_URL);
        this.previewStep(state);
        await this.updatePreviewCSS();
    }
    /**
     * @returns {Object<string, Object<string, string|number>>} by file with
     *          pending values, in the order they are saved, the values to
     *          write in it
     */
    getPendingValuesByUrl() {
        return Object.fromEntries(
            Object.entries(this.pendingValues).filter(([, values]) => Object.keys(values).length)
        );
    }
    /**
     * Sets values as pending, or not pending anymore when `pending` is
     * undefined, and the live ones on the page.
     *
     * @param {PreviewState} state
     */
    setPreviewState(state) {
        for (const [name, { file, pending, live }] of Object.entries(state)) {
            if (pending === undefined) {
                delete this.pendingValues[file][name];
            } else {
                this.pendingValues[file][name] = pending;
            }
            if (live) {
                this.liveValues[name] = pending;
            } else {
                delete this.liveValues[name];
            }
        }
        for (const document of [this.document, this.config.extraPreviewDocument].filter(Boolean)) {
            this.setLiveValues(document);
        }
    }
    /**
     * Sets the live values inline on a document's root, and removes those
     * not live anymore.
     *
     * @param {Document} document
     */
    setLiveValues(document) {
        const style = document.documentElement.style;
        for (const name of LIVE_VARIABLES) {
            const properties = BOOTSTRAP_LIVE_VARIABLES.includes(name)
                ? [`--${name}`, `--o-bs-${name}`]
                : [`--${name}`];
            for (const property of properties) {
                if (name in this.liveValues) {
                    style.setProperty(property, this.liveValues[name]);
                } else {
                    style.removeProperty(property);
                }
            }
        }
    }
    /**
     * Puts the frontend bundle's CSS compiled with the pending values in the
     * page, in place of the saved one, which is back when none is pending,
     * and loads the fonts it uses. Nothing is written: the server compiles it
     * in memory. The latest call wins: an earlier one resolves without
     * changing the page.
     */
    async updatePreviewCSS() {
        // The live values are left out: the page has them inline, which wins
        // over the compiled CSS, so that none can be left over in it. Those
        // that others derive from are compiled too.
        const valuesByUrl = {};
        for (const [url, values] of Object.entries(this.getPendingValuesByUrl())) {
            const compiled = Object.entries(values).filter(
                ([name]) => !(name in this.liveValues) || COMPILED_LIVE_VARIABLES.has(name)
            );
            if (compiled.length) {
                valuesByUrl[url] = Object.fromEntries(compiled);
            }
        }
        const request = Object.keys(valuesByUrl).length
            ? rpc("/website/theme_preview_css", { values_by_url: valuesByUrl })
            : Promise.resolve(NO_PREVIEW);
        this.previewCSSRequest = request;
        const isOutdated = () => request !== this.previewCSSRequest || this.isDestroyed;
        // Undo and redo don't wait for the compile: their operation, and its
        // loading effect, are over before it. The UI is blocked until then,
        // so that changes don't pile up behind the compile.
        const removeLoadingElement = this.dependencies.operation.addLoadingElement(true, 500);
        this.services.ui.block({ delay: 2500 });
        try {
            const preview = await request;
            if (isOutdated()) {
                return;
            }
            this.preview = preview;
            const documents = [this.document, this.config.extraPreviewDocument].filter(Boolean);
            // With its fonts: the builder reads the weights they come with.
            await Promise.all(documents.map((document) => this.setPreviewCSS(document)));
        } finally {
            removeLoadingElement();
            this.services.ui.unblock();
        }
        if (isOutdated()) {
            return;
        }
        this.config.extraPreviewDocument?.dispatchEvent(new Event("bundles_reloaded"));
        setBuilderCSSVariables(getHtmlStyle(this.document));
        this.dependencies.edit_interaction.restartInteractions();
        this.trigger("on_dom_updated_handlers");
    }
    /**
     * Puts the latest preview CSS in a document in place of the frontend
     * bundle's, which is back when none is pending, loads the fonts it uses,
     * and sets the live values.
     *
     * @param {Document} document
     * @returns {Promise} once the fonts' stylesheets are loaded
     */
    setPreviewCSS(document) {
        this.setLiveValues(document);
        const { css } = this.preview;
        const linkEls = document.querySelectorAll('link[href*="web.assets_frontend"]');
        let styleEl = document.querySelector("style.o_theme_preview_css");
        if (css === null) {
            styleEl?.remove();
        } else {
            if (!styleEl) {
                styleEl = document.createElement("style");
                styleEl.classList.add("o_theme_preview_css");
                // Where the bundle is: the stylesheets after it still come
                // after it.
                if (linkEls.length) {
                    linkEls[linkEls.length - 1].after(styleEl);
                } else {
                    document.head.append(styleEl);
                }
            }
            styleEl.textContent = css;
        }
        for (const linkEl of linkEls) {
            // The sheet, not the link: a link enabled again loads its sheet
            // again, after the builder has read the page's colors.
            linkEl.sheet.disabled = css !== null;
        }
        return this.loadPreviewFonts(document);
    }
    /**
     * Loads the fonts the latest preview CSS uses in a document.
     *
     * @param {Document} document
     * @returns {Promise} once their stylesheets are loaded
     */
    loadPreviewFonts(document) {
        // The saved fonts' links stay: the page still uses them on undo.
        // Those `reloadBundles` added end with `#t=<time>`.
        const linkURLs = [...document.head.querySelectorAll("link[href]")].map(
            (el) => el.getAttribute("href").split("#")[0]
        );
        const proms = [];
        for (const url of this.preview.font_urls) {
            if (!linkURLs.includes(url)) {
                const linkEl = document.createElement("link");
                linkEl.rel = "stylesheet";
                linkEl.href = url;
                proms.push(
                    new Promise((resolve) => {
                        linkEl.addEventListener("load", resolve);
                        linkEl.addEventListener("error", resolve);
                    })
                );
                document.head.append(linkEl);
            }
        }
        return Promise.all(proms);
    }
    async makeSCSSCusto(url, values, defaultValue = "null") {
        Object.keys(values).forEach((key) => {
            values[key] = values[key] || defaultValue;
        });
        await this.services.orm.call("website.assets", "make_scss_customization", [url, values]);
    }
    reloadBundles = debounce(this._reloadBundles.bind(this), 0);
    async _reloadBundles() {
        const { font_urls: fontURLs = [], ...bundles } = await rpc(
            "/website/theme_customize_bundle_reload"
        );
        const documents = [this.document, this.config.extraPreviewDocument].filter(Boolean);
        const allLinksIframeEls = [];
        const proms = [];
        const createLinksProms = (bundleURLs, insertionEl, document, position = "afterend") => {
            const newLinkEls = [];
            for (const url of bundleURLs) {
                const linkEl = document.createElement("link");
                linkEl.setAttribute("type", "text/css");
                linkEl.setAttribute("rel", "stylesheet");
                linkEl.setAttribute("href", `${url}#t=${new Date().getTime()}`); // Ensures that the css will be reloaded.
                newLinkEls.push(linkEl);
                proms.push(
                    new Promise((resolve) => {
                        linkEl.addEventListener("load", resolve);
                        linkEl.addEventListener("error", resolve);
                    })
                );
            }
            for (const el of newLinkEls) {
                insertionEl.insertAdjacentElement(position, el);
            }
        };
        for (const document of documents) {
            const fontLinkEls = document.head.querySelectorAll(
                'link[rel="stylesheet"][href^="https://fonts.googleapis.com/css"], ' +
                    'link[rel="stylesheet"][href*="/google-font-"]'
            );
            allLinksIframeEls.push(...fontLinkEls);
            createLinksProms(fontURLs, document.head, document, "beforeend");
            for (const [bundleName, bundleURLs] of Object.entries(bundles)) {
                const selector = `link[href*="${bundleName}"]`;
                const linksIframeEls = document.querySelectorAll(selector);
                if (linksIframeEls.length) {
                    allLinksIframeEls.push(...linksIframeEls);
                    createLinksProms(
                        bundleURLs,
                        linksIframeEls[linksIframeEls.length - 1],
                        document
                    );
                }
            }
        }
        await Promise.all(proms).then(() => {
            for (const el of allLinksIframeEls) {
                el.remove();
            }
        });
        // The pending values stay on top of what was written meanwhile (e.g.
        // by the AI website builder), as the save will write them after it.
        await this.updatePreviewCSS();
    }

    // -------------------------------------------------------------------------
    // customize website action
    // -------------------------------------------------------------------------
    loadConfigKey(actionParam) {
        const promises = [];
        for (const paramName of ["views", "assets"]) {
            if (actionParam[paramName]) {
                promises.push(
                    ...actionParam[paramName].map((record) => {
                        if (record.startsWith("!")) {
                            record = record.substring(1);
                        }
                        if (!(record in this.cache)) {
                            this.cache[record] = this._loadBatchKey(record, paramName === "views");
                        }
                        return this.cache[record];
                    })
                );
            }
        }
        return Promise.all(promises);
    }

    _loadBatchKey(key, isViewData) {
        const pendingRequests = isViewData ? this.pendingViewRequests : this.pendingAssetRequests;
        pendingRequests.add(key);
        return new Promise((resolve) => {
            this.resolves[key] = resolve;
            setTimeout(() => {
                if (pendingRequests.size && !this.isDestroyed) {
                    const keys = [...pendingRequests];
                    pendingRequests.clear();
                    rpc("/website/theme_customize_data_get", {
                        keys,
                        is_view_data: isViewData,
                    }).then((r) => {
                        if (!this.isDestroyed) {
                            for (const key of keys) {
                                this.activeRecords[key] = r.includes(key);
                                this.resolves[key]();
                            }
                        }
                    });
                }
            }, 0);
        });
    }

    getConfigKey(key) {
        if (key.startsWith("!")) {
            return !this.activeRecords[key.substring(1)];
        }
        return this.activeRecords[key];
    }

    async loadTemplateKey(key) {
        if (!this.getTemplateKey(key)) {
            // TODO: make a python method that can return several templates at
            // once and batch the ORM call.
            this.activeTemplateViews[key] = await this.services.orm.call(
                "ir.ui.view",
                "render_public_asset",
                [`${key}`, {}],
                { context: this.dependencies.websiteBridge.getWebsiteContextLang() }
            );
        }
        return this.getTemplateKey(key);
    }
    toggleTemplate(action, apply) {
        if (!apply) {
            // Empty the container and restore the original content
            action.editingElement.replaceChildren(this.beforePreviewNodes);
            this.beforePreviewNodes = null;
            return;
        }

        if (!this.beforePreviewNodes) {
            // We are about to apply a template on non-previewed content,
            // save that content's nodes.
            this.beforePreviewNodes = [...action.editingElement.childNodes];
        }

        // Empty the container and add the template content
        const templateFragment = parseHTML(this.document, this.getTemplateKey(action.params.view));
        action.editingElement.replaceChildren(templateFragment.firstElementChild);
    }
    getTemplateKey(key) {
        return this.activeTemplateViews[key];
    }
    populateCache(record, value) {
        if (record.startsWith("!")) {
            record = record.substring(1);
        }
        if (!(record in this.cache)) {
            this.cache[record] = value;
        }
        value.then((resolvedValue) => {
            this.activeRecords[record] = resolvedValue;
        });
    }
    setViewsOnSave(views, to_enable) {
        const initialViewsToEnableOnSave = new Set(this.viewsToEnableOnSave);
        const initialViewsToDisableOnSave = new Set(this.viewsToDisableOnSave);
        for (let view of views) {
            const toEnable = view.startsWith("!") ? !to_enable : to_enable;
            view = view.startsWith("!") ? view.substring(1) : view;
            if (toEnable) {
                this.viewsToEnableOnSave.add(view);
                this.viewsToDisableOnSave.delete(view);
            } else {
                this.viewsToDisableOnSave.add(view);
                this.viewsToEnableOnSave.delete(view);
            }
        }
        return () => {
            // "Undo" callback
            this.viewsToEnableOnSave = initialViewsToEnableOnSave;
            this.viewsToDisableOnSave = initialViewsToDisableOnSave;
        };
    }
    isPluginDestroyed() {
        return this.isDestroyed;
    }
}

export class SwitchThemeAction extends BuilderAction {
    static id = "switchTheme";
    static dependencies = ["savePlugin"];
    setup() {
        this.preview = false;
        this.canTimeout = false;
    }
    async apply() {
        const save = await new Promise((resolve) => {
            this.services.dialog.add(ConfirmationDialog, {
                body: _t(
                    "Changing the theme requires leaving the editor. This will save all your changes. Are you sure you want to proceed? Be aware that changing the theme will reset some layout, color, and style customizations."
                ),
                confirm: () => resolve(true),
                cancel: () => resolve(false),
            });
        });
        if (!save) {
            return;
        }
        // TODO not reload in savePlugin.save ?
        await this.dependencies.savePlugin.save(/* not in translation */);
        // TODO doAction in savePlugin.save ?
        this.services.action.doAction("website.theme_install_kanban_action", {});
    }
}

export class AddLanguageAction extends BuilderAction {
    static id = "addLanguage";
    static dependencies = ["savePlugin"];
    setup() {
        this.preview = false;
        this.canTimeout = false;
    }
    async apply() {
        const def = Promise.withResolvers();
        // Retrieve the website id to check by default the website checkbox in
        // the dialog box 'action_view_base_language_install'
        const websiteId = this.services.website.currentWebsite.id;
        const save = await new Promise((resolve) => {
            this.services.dialog.add(ConfirmationDialog, {
                body: _t(
                    "Adding a language requires to leave the editor. This will save all your changes, are you sure you want to proceed?"
                ),
                confirm: () => resolve(true),
                cancel: () => resolve(false),
            });
        });
        if (!save) {
            return;
        }
        await this.config.builderSidebar.withHiddenSidebar(() =>
            this.dependencies.savePlugin.save({
                shouldSkipAfterSaveHandlers: async () => {
                    await this.services.action.doAction("base.action_view_base_language_install", {
                        additionalContext: {
                            params: {
                                website_id: websiteId,
                                url_return: "[lang]",
                            },
                        },
                        // The `noReload` in the params of the close callback
                        // are the only way we have to know whether the modal
                        // dialog has been cancelled
                        onClose: (closeParams) => def.resolve(!!closeParams?.noReload),
                    });
                    return await def.promise;
                },
            })
        );
    }
}

export class ToggleBodyBgImageAction extends BuilderAction {
    static id = "toggleBodyBgImage";
    static dependencies = ["builderActions", "customizeWebsite", "media"];
    setup() {
        this.canTimeout = false;
    }
    isApplied() {
        return !!this.dependencies.customizeWebsite.getWebsiteVariableValue("body-image");
    }
    async setBodyBgConfig(config) {
        // Store the current body bg selection (image + type).
        const variables = {
            "body-image-type": `'${config.type}'`,
            "body-image": config.image ? `'${config.image}'` : "",
        };
        if (!config.image) {
            // Reset stored variables when removing the image entirely.
            variables["body-image-background-position"] = "";
            variables["body-image-pattern-width"] = "";
            variables["body-image-pattern-height"] = "";
        }
        await this.dependencies.customizeWebsite.customizeWebsiteVariables(variables);
    }
    async apply({ editingElement: el } = {}) {
        let image;
        await this.dependencies.media.openMediaDialog({
            onlyImages: true,
            node: el,
            save: (imageEl) => {
                image = imageEl.src;
            },
        });
        // Not in `save`: the dialog would keep the error of a failed preview,
        // and the image would stay pending.
        if (image) {
            const type =
                this.dependencies.customizeWebsite.getWebsiteVariableValue("body-image-type");
            await this.setBodyBgConfig({ type: type || "image", image });
        }
    }
    async clean() {
        await this.setBodyBgConfig({ type: "image", image: "" });
    }
}

export class ReplaceBodyBgImageAction extends BuilderAction {
    static id = "replaceBodyBgImage";
    static dependencies = ["builderActions"];
    apply(context) {
        return this.dependencies.builderActions.getAction("toggleBodyBgImage").apply(context);
    }
}

export class RemoveBodyBgImageAction extends BuilderAction {
    static id = "removeBodyBgImage";
    static dependencies = ["builderActions"];
    apply() {
        return this.dependencies.builderActions.getAction("toggleBodyBgImage").clean();
    }
}

export class BodyBgPositionOverlayAction extends BuilderAction {
    static id = "bodyBgPositionOverlay";
    static dependencies = ["overlayButtons", "backgroundPositionOption", "customizeWebsite"];
    setup() {
        this.withLoadingEffect = false;
        this.canTimeout = false;
    }
    async apply({ editingElement }) {
        const imageEl = await loadImage(getBgImageURLFromEl(editingElement));
        const bgPosition = await new Promise((resolve) => {
            const removeOverlay = this.services.overlay.add(ImagePositionOverlay, {
                targetEl: editingElement,
                close: (position) => {
                    removeOverlay();
                    resolve(position);
                },
                onDrag: (percentPosition) => {
                    // Live preview via inline style; cleared on apply/discard.
                    editingElement.style.backgroundPosition = `${percentPosition.left}% ${percentPosition.top}%`;
                },
                getDelta: () =>
                    this.dependencies.backgroundPositionOption.getDelta(editingElement, imageEl),
                getPosition: () => getComputedStyle(editingElement).backgroundPosition,
                editable: this.editable,
                scrollToElement: false,
            });
        });
        if (bgPosition) {
            await this.dependencies.customizeWebsite.customizeWebsiteVariables({
                "body-image-background-position": bgPosition,
            });
        }
        // The inline position previewed the drag: now stored, or cancelled.
        editingElement.style.backgroundPosition = "";
    }
}

export class WebsiteConfigAction extends BuilderAction {
    static id = "websiteConfig";
    static dependencies = ["builderActions", "customizeWebsite"];
    setup() {
        this.reload = {};
        this.preview = false;
    }
    async prepare({ actionParam }) {
        return this.dependencies.customizeWebsite.loadConfigKey(actionParam);
    }
    getPriority({ params }) {
        const records = [...(params.views || []), ...(params.assets || [])];
        return records.length;
    }
    isApplied({ params }) {
        const records = [...(params.views || []), ...(params.assets || [])];
        const configKeysIsApplied = records.every((v) =>
            this.dependencies.customizeWebsite.getConfigKey(v)
        );
        if (params.checkVars || params.checkVars === undefined) {
            return (
                configKeysIsApplied &&
                Object.entries(params.vars || {}).every(
                    ([variable, value]) =>
                        value ===
                        this.dependencies.customizeWebsite.getWebsiteVariableValue(variable)
                )
            );
        }
        return configKeysIsApplied;
    }
    async apply(action) {
        return this._toggleConfig(action, true);
    }
    async clean(action) {
        return this._toggleConfig(action, false);
    }

    async _toggleConfig(action, apply) {
        // step 1: enable and disable records
        const updateViews = this._toggleTheme(action, "views", apply);
        const updateAssets = this._toggleTheme(action, "assets", apply);
        // step 2: customize vars (no preview: written by the save before the
        // reload)
        const updateVars =
            !apply && action.params.varsOnClean
                ? this.dependencies.customizeWebsite.customizeWebsiteVariables(
                      action.params.varsOnClean,
                      "null",
                      apply,
                      false
                  )
                : action.params.vars
                ? this.dependencies.customizeWebsite.customizeWebsiteVariables(
                      action.params.vars,
                      "null",
                      !apply,
                      false
                  )
                : Promise.resolve();
        await Promise.all([updateViews, updateAssets, updateVars]);
        if (this.dependencies.customizeWebsite.isPluginDestroyed()) {
            return true;
        }
    }

    async _toggleTheme(action, paramName, apply) {
        if (!action.params[paramName]) {
            return;
        }
        const isViewData = paramName === "views";
        const toEnable = new Set();
        const toDisable = new Set();
        const prepareRecord = (record, disable) => {
            if (record.startsWith("!")) {
                const recordKey = record.substring(1);
                (disable ? toEnable : toDisable).add(recordKey);
                (disable ? toDisable : toEnable).delete(recordKey);
            } else {
                (disable ? toEnable : toDisable).delete(record);
                (disable ? toDisable : toEnable).add(record);
            }
        };
        const shouldReset = isViewData && !!action.params.resetViewArch;
        const records = action.params[paramName] || [];
        const getAction = this.dependencies.builderActions.getAction;
        if (action.selectableContext) {
            if (!apply) {
                // do nothing, we will do it anyway in the apply call
                return;
            }
            for (const item of action.selectableContext.items) {
                for (const a of item.getActions()) {
                    if (getAction(a.actionId) instanceof WebsiteConfigAction) {
                        for (const record of a.actionParam[paramName] || []) {
                            // disable all
                            prepareRecord(record, true);
                        }
                    } else if (getAction(a.actionId) instanceof CompositeAction) {
                        for (const itemAction of a.actionParam.mainParam) {
                            if (getAction(itemAction.action) instanceof WebsiteConfigAction) {
                                for (const record of itemAction.actionParam[paramName] || []) {
                                    prepareRecord(record, true);
                                }
                            }
                        }
                    }
                }
            }
            for (const record of records) {
                // enable selected one
                prepareRecord(record, false);
            }
        } else {
            for (const record of records) {
                // enable on apply, disable on clear
                prepareRecord(record, !apply);
            }
        }
        return this._customizeThemeData(isViewData, shouldReset, toEnable, toDisable);
    }

    /**
     * Aggregates all sets of records `toEnable` / `toDisable` according to
     * whether you are enabling/disabling view data and whether it should reset
     * the arch, so that a RPC call is only done once per tick and per pair
     * view/reset.
     *
     * @param {boolean} isViewData
     * @param {boolean} shouldReset
     * @param {Set<string>} toEnable
     * @param {Set<string>} toDisable
     * @returns {Promise} deferred function
     */
    async _customizeThemeData(isViewData, shouldReset, toEnable, toDisable) {
        const def = Promise.withResolvers();
        this.dependencies.customizeWebsite.getPendingThemeRequests().push({
            isViewData,
            shouldReset,
            toEnable,
            toDisable,
            def,
        });
        setTimeout(() => {
            let aggregatedToEnable = new Set();
            let aggregatedToDisable = new Set();
            const defs = [];
            for (const req of this.dependencies.customizeWebsite.getPendingThemeRequests()) {
                if (req.isViewData === isViewData && req.shouldReset === shouldReset) {
                    // Synchronize with the last request: if a view was enabled
                    // first and then disabled (or the other way around), the
                    // final state should be disabled (or enabled).
                    aggregatedToEnable = aggregatedToEnable.difference(req.toDisable);
                    aggregatedToDisable = aggregatedToDisable.difference(req.toEnable);
                    // Now aggregate.
                    aggregatedToEnable = aggregatedToEnable.union(req.toEnable);
                    aggregatedToDisable = aggregatedToDisable.union(req.toDisable);
                    defs.push(req.def);
                }
            }
            this.dependencies.customizeWebsite.setPendingThemeRequests(
                this.dependencies.customizeWebsite
                    .getPendingThemeRequests()
                    .filter(
                        (req) => req.isViewData !== isViewData || req.shouldReset !== shouldReset
                    )
            );
            if (!aggregatedToEnable.size && !aggregatedToDisable.size) {
                defs.map((def) => def.resolve());
                return;
            } else {
                rpc("/website/theme_customize_data", {
                    is_view_data: isViewData,
                    enable: [...aggregatedToEnable],
                    disable: [...aggregatedToDisable],
                    reset_view_arch: shouldReset,
                })
                    .then(() => Promise.all(defs.map((def) => def.resolve())))
                    .catch(() => Promise.all(defs.map((def) => def.reject())));
            }
        }, 0);
        return def.promise;
    }
}

export class PreviewableWebsiteConfigAction extends BuilderAction {
    static id = "previewableWebsiteConfig";
    static dependencies = ["customizeWebsite", "history"];
    getPriority({ params }) {
        return (params.previewClass || "")?.trim().split(/\s+/).filter(Boolean).length || 0;
    }
    isApplied({ editingElement: el, params }) {
        if (params.previewClass === undefined || params.previewClass === "") {
            return true;
        }
        return params.previewClass.split(/\s+/).every((cls) => el.classList.contains(cls));
    }
    apply({ editingElement: el, isPreviewing, params }) {
        if (params.previewClass) {
            params.previewClass.split(/\s+/).forEach((cls) => el.classList.add(cls));
        }
        if (!isPreviewing) {
            const viewsToApply = params["views"] || [];
            let revert;
            this.dependencies.history.stageCustomOperation({
                apply: () => {
                    revert = this.dependencies.customizeWebsite.setViewsOnSave(viewsToApply, true);
                },
                revert: () => revert(),
            });
        }
    }
    clean({ editingElement: el, isPreviewing, params }) {
        if (params.previewClass) {
            params.previewClass.split(/\s+/).forEach((cls) => el.classList.remove(cls));
        }
        if (!isPreviewing) {
            const viewsToClean = params["views"] || [];
            let revert;
            this.dependencies.history.stageCustomOperation({
                apply: () => {
                    revert = this.dependencies.customizeWebsite.setViewsOnSave(viewsToClean, false);
                },
                revert: () => revert(),
            });
        }
    }
}

class TemplatePreviewableWebsiteConfigAction extends WebsiteConfigAction {
    static id = "templatePreviewableWebsiteConfig";

    setup() {
        this.reload = {};
        this.preview = true;
    }

    async apply(action) {
        if (!action.isPreviewing) {
            await super.apply(action);
        } else {
            await this.renderPreview(action);
        }
    }

    async clean(action) {
        if (!action.isPreviewing) {
            await super.clean(action);
        }
    }

    async renderPreview({ editingElement: el, params }) {
        if (params.templateId && !el.closest(params.placeExcludeRootClosest)) {
            const renderedEl = renderToElement(params.templateId);
            const targetEl = el;
            if (targetEl) {
                if (params.placeBefore) {
                    for (const el of targetEl.querySelectorAll(params.placeBefore)) {
                        el.insertAdjacentElement("beforebegin", renderedEl.cloneNode(true));
                    }
                }
                if (params.placeAfter) {
                    for (const el of targetEl.querySelectorAll(params.placeAfter)) {
                        el.insertAdjacentElement("afterend", renderedEl.cloneNode(true));
                    }
                }
            }
        }
        // Wait one frame to get the proper fade-in animation effect.
        // The promise ensures this completes before continuing, avoiding a race
        // that could mark the element o_dirty and trigger an unnecessary save.
        if (params.previewClass) {
            params.previewClass.split(/\s+/).forEach((cls) => el.classList.add(cls));
            this.dependencies.customizeWebsite.hideOverlaysDuringPreview();
        }
    }
}

export class SelectTemplateAction extends BuilderAction {
    static id = "selectTemplate";
    static dependencies = ["customizeWebsite"];
    async prepare({ actionParam }) {
        return await this.dependencies.customizeWebsite.loadTemplateKey(actionParam.view);
    }
    isApplied({ editingElement, params: { templateClass } }) {
        if (templateClass) {
            return !!editingElement.querySelector(`.${templateClass}`);
        }
        return true;
    }
    async apply(action) {
        return this.dependencies.customizeWebsite.toggleTemplate(action, true);
    }
    clean(action) {
        return this.dependencies.customizeWebsite.toggleTemplate(action, false);
    }
}

export class CustomizeWebsiteVariableAction extends BuilderAction {
    static id = "customizeWebsiteVariable";
    static dependencies = ["customizeWebsite"];
    isApplied({ params: { mainParam: variable } = {}, value }) {
        const currentValue = this.dependencies.customizeWebsite.getWebsiteVariableValue(variable);
        return (
            // There might be unquoted values in existing databases.
            currentValue === value || `'${currentValue}'` === value
        );
    }
    getValue({ params: { mainParam: variable } }) {
        const currentValue = this.dependencies.customizeWebsite.getWebsiteVariableValue(variable);
        return currentValue;
    }
    /**
     * @returns {Object<string, string>} the values to set, by variable
     */
    getVariables({ params: { mainParam: variable }, value }) {
        return { [variable]: value };
    }
    async apply({ params, value, isPreviewing }) {
        const { nullValue = "null" } = params;
        const variables = this.getVariables({ params, value });
        // Only the live values are previewed (hover, typing): the others
        // need a compile.
        if (isPreviewing && !areLiveValues(variables, nullValue)) {
            return;
        }
        await this.dependencies.customizeWebsite.customizeWebsiteVariables(
            variables,
            nullValue,
            false,
            true,
            isPreviewing
        );
    }
}

export class CustomizeWebsiteSubVariablesAction extends CustomizeWebsiteVariableAction {
    static id = "customizeWebsiteSubVariables";
    getValue({ params: { mainParam: variable, subVariablesConfig = {} } }) {
        const subVariables = subVariablesConfig[variable] || [];
        // A global variable returns the common value of its sub-variables
        // if they are all identical. Otherwise, it returns null. And each
        // sub-variable always returns its own current value.
        const currentValue = this._subVariablesValue([variable, ...subVariables]);
        return currentValue;
    }
    getVariables({
        params: { mainParam: variable, nullValue = "null", subVariablesConfig = {} },
        value,
    }) {
        // 1. A single variable with potential sub-variables: update all.
        const variablesToUpdate = [variable, ...(subVariablesConfig[variable] || [])].map(
            (name) => [name, value]
        );
        const allSubVariables = Object.values(subVariablesConfig)[0] || [];
        const otherSubVariables = allSubVariables.filter((v) => v !== variable);
        // 2. A sub-variable linked to a global one: update the sub-variable,
        // then update the global variable based on the current values of all
        // sub-variables.
        if (allSubVariables.length === otherSubVariables.length + 1) {
            variablesToUpdate.push([
                Object.keys(subVariablesConfig)[0],
                this._subVariablesValue(otherSubVariables) === value ? value : nullValue,
            ]);
        }
        return Object.fromEntries(variablesToUpdate);
    }
    /**
     * Returns the shared value of a list of CSS variables, or `null`
     * if they differ.
     *
     * @param {string[]} variables
     */
    _subVariablesValue(variables) {
        const values = variables.map(
            this.dependencies.customizeWebsite.getWebsiteVariableValue.bind(this)
        );
        if (new Set(values).size === 1) {
            return values[0];
        }
        return null;
    }
}

export class CustomizeWebsiteColorAction extends BuilderAction {
    static id = "customizeWebsiteColor";
    static dependencies = ["customizeWebsite"];
    setup() {
        this.preview = false;
    }
    getValue({ params: { mainParam: color, colorType, gradientColor, combinationColor } }) {
        const style = getHtmlStyle(this.document);
        if (gradientColor) {
            const gradientValue =
                this.dependencies.customizeWebsite.getWebsiteVariableValue(gradientColor);
            if (gradientValue) {
                // Pass through style to restore rgb/a which might
                // have been lost during SCSS generation process.
                // TODO Remove this once colorpicker will be able
                // to cope with #rrggbb gradient color elements.
                const el = document.createElement("div");
                el.style.setProperty("background-image", gradientValue);
                return el.style.getPropertyValue("background-image");
            }
        }
        return getCSSVariableValue(color, style);
    }
    async apply({
        params: { mainParam: color, colorType, gradientColor, combinationColor, nullValue },
        value,
    }) {
        if (gradientColor) {
            let colorValue = "";
            let gradientValue = "";
            if (isColorGradient(value)) {
                gradientValue = value;
            } else {
                colorValue = value;
            }
            const isColorCombination = /^o_cc[12345]$/.test(value);
            await this.dependencies.customizeWebsite.customizeWebsiteColors(
                {
                    [color]: colorValue,
                },
                {
                    colorType,
                    combinationColor,
                    nullValue,
                    // Do not touch CC if a gradient is being set
                    resetCcOnEmpty: !gradientValue,
                    // Reload bundle will be handled by setting gradient
                    reloadBundles: false,
                }
            );
            await this.dependencies.customizeWebsite.customizeWebsiteVariables({
                [gradientColor]: isColorCombination ? nullValue : gradientValue || nullValue,
            }); // reloads bundles
        } else {
            await this.dependencies.customizeWebsite.customizeWebsiteColors(
                { [color]: value },
                { colorType, combinationColor, resetCcOnEmpty: true, nullValue }
            );
        }
        await Promise.allSettled(
            this.getResource("on_website_color_updated_handlers").map((handler) => handler([color]))
        );
    }
}

export class CustomizeButtonStyleAction extends BuilderAction {
    static id = "customizeButtonStyle";
    static dependencies = ["customizeWebsite"];
    setup() {
        this.preview = false;
    }
    isApplied({ params, value }) {
        return this.getValue({ params }) === value;
    }
    getValue({ params: { mainParam: which } }) {
        const style = getHtmlStyle(this.document);
        const isOutline = getCSSVariableValue(`btn-${which}-outline`, style);
        const isFlat = getCSSVariableValue(`btn-${which}-flat`, style);
        return isFlat === "true" ? "flat" : isOutline === "true" ? "outline" : "fill";
    }
    async apply({ params: { mainParam: which, nullValue }, value }) {
        await this.dependencies.customizeWebsite.customizeWebsiteVariables(
            {
                [`btn-${which}-outline`]: value === "outline" ? "true" : "false",
                [`btn-${which}-flat`]: value === "flat" ? "true" : "false",
            },
            nullValue
        );
    }
}

registry.category("website-plugins").add(CustomizeWebsitePlugin.id, CustomizeWebsitePlugin);
