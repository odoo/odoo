import { jsToPyLocale } from "@web/core/l10n/utils";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { isVisible } from "@web/core/utils/ui";

import { FullscreenIndication } from "../components/fullscreen_indication/fullscreen_indication";
import { WebsiteLoader } from "../components/website_loader/website_loader";
import { EventBus, proxy } from "@odoo/owl";

const websiteSystrayRegistry = registry.category("website_systray");

// TODO this is duplicated in website_root at least, it should be a shared util
export const unslugHtmlDataObject = (repr) => {
    const match = repr && repr.match(/(.+)\((-?\d+),(.*)\)/);
    if (!match) {
        return null;
    }
    return {
        model: match[1],
        id: match[2] | 0,
    };
};

const ANONYMOUS_PROCESS_ID = "ANONYMOUS_PROCESS_ID";

export const websiteService = {
    dependencies: ["orm", "action", "hotkey"],
    start(env, { orm, action, hotkey }) {
        let websites = [];
        let currentWebsiteId;
        const currentWebsiteIdList = [];
        let currentMetadata = {};
        let fullscreen;
        let pageDocument;
        let contentWindow;
        let lastUrl;
        let websiteRootInstance;
        let isRestrictedEditor;
        let isDesigner;
        let hasMultiWebsites;
        let actionJsId;
        const blockingProcesses = [];
        let modelNamesProm = null;
        const modelNames = {};
        let invalidateSnippetCache = false;
        let lastWebsiteId = null;
        let isNavigatingToAnotherPage = null;

        const context = proxy({
            showResourceEditor: false,
            edition: false,
            isPublicRootReady: false,
            snippetsLoaded: false,
            isMobile: false,
        });
        const bus = new EventBus();

        hotkey.add(
            "escape",
            () => {
                // Toggle fullscreen mode when pressing escape.
                if (
                    (!currentWebsiteId && !fullscreen) ||
                    (pageDocument && isVisible(pageDocument.querySelector(".modal")))
                ) {
                    // Only allow to use this feature while on the website app, or
                    // while it is already fullscreen (in case you left the website
                    // app in fullscreen mode, thanks to CTRL-K), or if a modal
                    // is open within the preview and could be closed with escape.
                    return;
                }
                fullscreen = !fullscreen;
                document.body.classList.toggle("o_website_fullscreen", fullscreen);
                bus.trigger(
                    fullscreen ? "FULLSCREEN-INDICATION-SHOW" : "FULLSCREEN-INDICATION-HIDE"
                );
            },
            { global: true }
        );
        registry.category("main_components").add("FullscreenIndication", {
            Component: FullscreenIndication,
            props: { bus },
        });
        registry.category("main_components").add("WebsiteLoader", {
            Component: WebsiteLoader,
            props: { bus },
        });

        function addWebsiteId(id) {
            if (!currentWebsiteIdList.length) {
                currentWebsiteId = id;
            }
            currentWebsiteIdList.push(id);
        }

        function removeWebsiteId() {
            currentWebsiteIdList.shift();
            if (currentWebsiteIdList.length) {
                currentWebsiteId = currentWebsiteIdList[0];
            } else {
                currentWebsiteId = null;
            }
        }

        return {
            set currentWebsiteId(id) {
                if (id === null) {
                    removeWebsiteId();
                    return;
                }
                if (id && id !== lastWebsiteId) {
                    invalidateSnippetCache = true;
                    lastWebsiteId = id;
                }
                addWebsiteId(id);
                websiteSystrayRegistry.trigger("EDIT-WEBSITE");
            },
            /**
             * This represents the current website being edited in the
             * WebsitePreview client action. Multiple components based their
             * visibility on this value, which is falsy if the client action is
             * not displayed.
             */
            get currentWebsite() {
                const currentWebsite = websites.find((w) => w.id === currentWebsiteId);
                if (currentWebsite) {
                    currentWebsite.metadata = currentMetadata;
                }
                return currentWebsite;
            },
            get currentWebsiteId() {
                return currentWebsiteId;
            },
            get websites() {
                return websites;
            },
            get context() {
                return context;
            },
            get bus() {
                return bus;
            },
            set pageDocument(document) {
                pageDocument = document;
                if (!document) {
                    currentMetadata = {};
                    contentWindow = null;
                    return;
                }
                const { dataset } = document.documentElement;
                // XML files have no dataset on Firefox, and an empty one on
                // Chrome.
                const isWebsitePage = dataset && dataset.websiteId;
                if (!isWebsitePage) {
                    currentMetadata = {};
                } else {
                    const {
                        mainObject,
                        seoObject,
                        isErrorPage,
                        isPublished,
                        publishOn,
                        canOptimizeSeo,
                        canPublish,
                        editableInBackend,
                        translatable,
                        viewXmlid,
                        defaultLangName,
                        langName,
                    } = dataset;
                    // We ignore multiple menus with the same `content_menu_id`
                    // in the DOM, since it's possible to have different
                    // templates for the same content menu (E.g. used for a
                    // different desktop / mobile UI).
                    const contentMenus = [
                        ...new Map(
                            [...document.querySelectorAll("[data-content_menu_id]")].map(
                                (menuEl) => [
                                    menuEl.dataset.content_menu_id,
                                    [menuEl.dataset.menu_name, menuEl.dataset.content_menu_id],
                                ]
                            )
                        ).values(),
                    ];
                    currentMetadata = {
                        path: document.location.href,
                        mainObject: unslugHtmlDataObject(mainObject),
                        seoObject: unslugHtmlDataObject(seoObject),
                        isErrorPage: isErrorPage === "True",
                        isPublished: isPublished === "True",
                        publishOn: publishOn || false,
                        canOptimizeSeo: canOptimizeSeo === "True",
                        canPublish: canPublish === "True",
                        editableInBackend: editableInBackend === "True",
                        title: document.title,
                        translatable: !!translatable,
                        contentMenus,
                        // TODO: Find a better way to figure out if
                        // a page is editable or not. For now, we use
                        // the editable selector because it's the common
                        // denominator of editable pages.
                        editable: !!document.getElementById("wrapwrap"),
                        viewXmlid: viewXmlid,
                        lang: jsToPyLocale(document.documentElement.getAttribute("lang")),
                        defaultLangName: defaultLangName,
                        langName: langName,
                        direction: document.documentElement.querySelector("#wrapwrap.o_rtl")
                            ? "rtl"
                            : "ltr",
                    };
                }
                contentWindow = document.defaultView;
                websiteSystrayRegistry.trigger("CONTENT-UPDATED");
            },
            get pageDocument() {
                return pageDocument;
            },
            get contentWindow() {
                return contentWindow;
            },
            get websiteRootInstance() {
                return websiteRootInstance;
            },
            set websiteRootInstance(rootInstance) {
                websiteRootInstance = rootInstance;
                context.isPublicRootReady = !!rootInstance;
            },
            set lastUrl(url) {
                lastUrl = url;
            },
            get lastUrl() {
                return lastUrl;
            },
            get isRestrictedEditor() {
                return isRestrictedEditor === true;
            },
            get isDesigner() {
                return isDesigner === true;
            },
            get is404() {
                return currentMetadata.viewXmlid === "website.page_404";
            },
            get isUnpublishedPage() {
                return (
                    currentMetadata.mainObject?.model === "website.page" &&
                    currentMetadata.canPublish &&
                    !currentMetadata.isPublished &&
                    !currentMetadata.publishOn
                );
            },
            /**
             * Updates the publication state of the current page and notifies
             * the components displaying it.
             *
             * @param {boolean} isPublished
             */
            setPublishedState(isPublished) {
                currentMetadata.isPublished = isPublished;
                // The server clears the publication date when publishing.
                currentMetadata.publishOn = false;
                websiteSystrayRegistry.trigger("PUBLISHED-UPDATED");
            },
            /**
             * Toggles the publication state of the current content.
             *
             * @returns {Promise<boolean>} the new publication state
             */
            async togglePublishedState() {
                const { mainObject } = currentMetadata;
                const published = await orm.call(mainObject.model, "website_publish_button", [
                    [mainObject.id],
                ]);
                this.setPublishedState(published);
                return published;
            },
            /**
             * Publishes the current content.
             */
            async publish() {
                const { mainObject } = currentMetadata;
                await orm.write(mainObject.model, [mainObject.id], { website_published: true });
                this.setPublishedState(true);
            },
            get currentLocation() {
                const path = decodeURIComponent(this.contentWindow.location.pathname);
                if (!this.currentWebsite.metadata.translatable) {
                    return path;
                }
                // If the website is translatable, remove the /lang in the
                // location pathname, e.g. /fr/hello-page -> /hello-page
                const lang = path.split("/")[1];
                return path.slice(lang.length + 1);
            },
            get hasMultiWebsites() {
                return hasMultiWebsites === true;
            },
            get actionJsId() {
                return actionJsId;
            },
            set actionJsId(jsId) {
                actionJsId = jsId;
            },
            get invalidateSnippetCache() {
                return invalidateSnippetCache;
            },
            set invalidateSnippetCache(value) {
                invalidateSnippetCache = value;
            },
            set isNavigatingToAnotherPage(promise) {
                isNavigatingToAnotherPage = promise;
            },
            get isNavigatingToAnotherPage() {
                return isNavigatingToAnotherPage;
            },

            async goToWebsite({ websiteId, path, edition, translation, lang } = {}) {
                this.websiteRootInstance = undefined;
                if (lang) {
                    invalidateSnippetCache = true;
                    path = `/website/lang/${encodeURIComponent(lang)}?r=${encodeURIComponent(
                        path
                    )}`;
                }
                await action.doAction("website.website_preview", {
                    clearBreadcrumbs: true,
                    props: {
                        websiteId: websiteId || currentWebsiteId || false,
                        path: path || (contentWindow && contentWindow.location.href) || "/",
                        enableEditor: edition,
                        editTranslations: translation,
                    },
                });
            },
            async fetchUserGroups() {
                // Fetch user groups, before fetching the websites.
                [isRestrictedEditor, isDesigner, hasMultiWebsites] = await Promise.all([
                    user.hasGroup("website.group_website_restricted_editor"),
                    user.hasGroup("website.group_website_designer"),
                    user.hasGroup("website.group_multi_website"),
                ]);
            },
            async fetchWebsites() {
                websites = (
                    await orm.webSearchRead("website", [], {
                        specification: {
                            domain: {},
                            id: {},
                            name: {},
                            language_ids: {},
                            default_lang_id: { fields: { code: {} } },
                            cookies_bar: {},
                            company_id: {},
                        },
                    })
                ).records;
            },
            blockPreview(showLoader, processId) {
                if (!blockingProcesses.length) {
                    bus.trigger("BLOCK", { showLoader });
                }
                blockingProcesses.push(processId || ANONYMOUS_PROCESS_ID);
            },
            unblockPreview(processId) {
                const processIndex = blockingProcesses.indexOf(processId || ANONYMOUS_PROCESS_ID);
                if (processIndex > -1) {
                    blockingProcesses.splice(processIndex, 1);
                    if (blockingProcesses.length === 0) {
                        bus.trigger("UNBLOCK");
                    }
                }
            },
            /**
             * @param {Object} [props]
             * @param {string} [props.title]
             * @param {"colors"|"generic"|"images"|"text"} [props.flag]
             * @param {boolean} [props.showCloseButton=false]
             * @param {string} [props.bottomMessageTemplate]
             * @param {boolean} [props.showProgressBar=true]
             * @param {() => number} [props.getProgress]
             * @param {Array<Object>} [props.loadingSteps]
             * @param {string} [props.loadingSteps[].title]
             * @param {"colors"|"generic"|"images"|"text"} [props.loadingSteps[].flag]
             * @param {string} [props.loadingSteps[].description]
             * @param {boolean} [props.loadingSteps[].completed]
             */
            showLoader(props) {
                bus.trigger("SHOW-WEBSITE-LOADER", props);
            },
            /**
             * @param {Object} [props]
             * @param {boolean} [props.completeRemainingProgress=true]
             */
            hideLoader(props) {
                bus.trigger("HIDE-WEBSITE-LOADER", props);
            },
            /**
             * @param {Object} [props]
             * @param {boolean} [props.completeRemainingProgress=true]
             * @param {Function} [props.redirectAction]
             */
            redirectOutFromLoader(props) {
                bus.trigger("REDIRECT-OUT-FROM-WEBSITE-LOADER", props);
            },
            get hasEditableRecordInBackend() {
                return (
                    this.currentWebsite &&
                    this.currentWebsite.metadata.editableInBackend &&
                    // TODO the functional desire is to have read access on all
                    // "website" models for all internal users, but there are many
                    // fields preventing that... to review in master (should views just
                    // be smarter? should they be more basic in the website app?). This
                    // disables the form view access feature for some models that are
                    // known to lead to access rights lock. At least, list views are
                    // accessible at the moment.
                    // See WEBSITE_RECORDS_VIEWS_ACCESS_RIGHTS.
                    (!this.currentWebsite.metadata.mainObject ||
                        !["event.event", "hr.job"].includes(
                            this.currentWebsite.metadata.mainObject.model
                        ) ||
                        this.currentWebsite.metadata.canPublish)
                );
            },
            /**
             * Returns the (translated) "functional" name of a model
             * (_description) given its "technical" name (_name).
             *
             * @param {string} [model]
             * @returns {string}
             */
            async getUserModelName(model = this.currentWebsite.metadata.mainObject.model) {
                if (!modelNamesProm) {
                    // FIXME the `get_available_models` is to be removed/changed
                    // in a near future. This code is to be adapted, probably
                    // with another helper to map a model functional name from
                    // its technical map without the need of the right access
                    // rights (which is why I cannot use search_read here).
                    modelNamesProm = orm
                        .call("ir.model", "get_available_models")
                        .then((modelsData) => {
                            for (const modelData of modelsData) {
                                modelNames[modelData["model"]] = modelData["display_name"];
                            }
                        })
                        // Precaution in case the util is simply removed without
                        // adapting this method: not critical, we can restore
                        // later and use the fallback until the fix is made.
                        .catch(() => {});
                }
                await modelNamesProm;
                return modelNames[model] || _t("Data");
            },
        };
    },
};

registry.category("services").add("website", websiteService);
