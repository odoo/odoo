import { LocalOverlayContainer } from "@html_editor/local_overlay_container";
import {
    Component,
    immediateEffect,
    onMounted,
    onPatched,
    onWillDestroy,
    onWillStart,
    onWillUnmount,
    proxy,
    signal,
    useEffect,
    usePlugin,
    useScope,
    useProps,
    t,
} from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { location } from "@web/core/browser/browser";
import { isBrowserChrome, isBrowserMicrosoftEdge } from "@web/core/browser/feature_detection";
import { router } from "@web/core/browser/router";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { _t } from "@web/core/l10n/translation";
import { LazyComponent } from "@web/core/lazy_component";
import { post } from "@web/core/network/http_service";
import { rpc, RPCError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { ResizablePanel } from "@web/core/resizable_panel/resizable_panel";
import { uniqueId } from "@web/core/utils/functions";
import { useBus, useService } from "@web/core/utils/hooks";
import { renderToElement } from "@web/core/utils/render";
import { getScrollingElement } from "@web/core/utils/scrolling";
import { redirect } from "@web/core/utils/urls";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { AddPageDialog } from "@website/components/dialog/add_page_dialog";
import { ResourceEditor } from "@website/components/resource_editor/resource_editor";
import { showPreview, withDraftParam } from "@website/utils/misc";
import { CreatePageMessage } from "./create_page_message";
import { isHTTPSorNakedDomainRedirection } from "./utils";
import { VersionHistoryPanel } from "./version_history_panel";
import { WebsiteSystrayItem } from "./website_systray_item";

const websiteSystrayRegistry = registry.category("website_systray");

export class WebsiteBuilderClientAction extends Component {
    static template = "website.WebsiteBuilderClientAction";
    static components = {
        LazyComponent,
        LocalOverlayContainer,
        ResizablePanel,
        ResourceEditor,
        CreatePageMessage,
        VersionHistoryPanel,
    };
    props = useProps({
        ...standardActionServiceProps,
        editTranslations: t.boolean().optional(),
        enableEditor: t.boolean().optional(),
        path: t.string().optional(),
        websiteId: t.or([t.number(), t.literal(false)]).optional(),
    });

    static extractProps(action) {
        return {
            editTranslations: action.params?.edit_translations || false,
            enableEditor: action.params?.enable_editor || false,
            path: action.params?.path,
            websiteId: action.params?.website_id || false,
        };
    }

    debugMode = usePlugin(DebugModePlugin);
    offlinePlugin = usePlugin(OfflinePlugin);

    setup() {
        this.reloadContext = null;
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialog = useService("dialog");
        this.websiteService = useService("website");
        this.ui = useService("ui");
        this.title = useService("title");
        this.hotkeyService = useService("hotkey");
        this.websiteService.websiteRootInstance = undefined;
        this.iframeFallbackUrl = "/website/iframefallback";
        this.iframefallback = signal.ref();
        this.newInstalledModule = router.current.module_installed;

        this.websiteContent = signal.ref();
        this.builderSidebarRef = signal.ref();
        this.cleanups = [];

        this.isRestored = this.props.action.jsId === this.websiteService.actionJsId;
        this.websiteService.actionJsId = this.props.action.jsId;

        this.snippetsTemplate = "website.snippets";

        this.containerRef = signal.ref();
        this.state = proxy({
            isEditing: false,
            showSidebar: true,
            key: 1,
            is404: false,
            isPastVersion: false,
        });
        this.websiteContext = proxy(this.websiteService.context);

        const scope = useScope();

        useBus(
            websiteSystrayRegistry,
            "CONTENT-UPDATED",
            () => {
                this.state.is404 = this.websiteService.is404;
                this.state.isPastVersion = !!this.websiteService.previewVersion;
            }
        );

        let disposeToggleMobileEffect = () => {};
        onMounted(() => {
            // You can't wait for rendering because the Builder depends on the
            // page style synchronously.
            disposeToggleMobileEffect = immediateEffect(() => {
                this.websiteContext.isMobile; // consume signal
                if (!scope.isDestroyed()) {
                    this.toggleIsMobile(this.websiteContext.isMobile);
                }
            });
        });
        onWillDestroy(disposeToggleMobileEffect);

        this.overlayRef = signal.ref();
        this.localOverlayContainerKey = uniqueId("website");
        this.websitePreviewRef = signal.ref();
        this.iframeContainerRef = signal.ref();

        onWillStart(async () => {
            const updateWebsiteId = (websiteId) => {
                const encodedPath = encodeURIComponent(this.path);
                this.initialUrl = `/website/force/${encodeURIComponent(
                    websiteId
                )}?path=${encodedPath}`;
                this.websiteService.currentWebsiteId = websiteId;
            };
            const proms = [
                this.websiteService.fetchWebsites(),
                this.websiteService.fetchUserGroups(),
            ];
            if (this.websiteId) {
                // the path depends on the groups of the user
                await Promise.all(proms);
                updateWebsiteId(this.websiteId);
            } else {
                const [backendWebsiteId] = await Promise.all([
                    rpc("/website/get_current_website_id"),
                    ...proms,
                ]);
                updateWebsiteId(backendWebsiteId);
            }
        });
        onMounted(() => {
            this.addListeners(document);
            this.addSystrayItems();
            const edition = !!(this.enableEditor || this.editTranslations);
            if (edition) {
                this.onEditPage({ isStarting: true });
            }
            if (!this.ui.isSmall) {
                // preload builder and snippets so clicking on "edit" is faster
                loadBundle("website.website_builder_assets").then(() => {
                    this.env.services["html_builder.snippets"]
                        .getSnippetModel(this.snippetsTemplate)
                        .reload({
                            lang: this.websiteService.currentWebsite?.default_lang_id.code,
                            website_id: this.websiteService.currentWebsite?.id,
                        });
                });
            }
        });
        onWillUnmount(() => {
            for (const fn of this.cleanups) {
                fn();
            }
        });
        this.publicRootReady = Promise.withResolvers();
        this.setIframeLoaded();
        this.addSystrayItems();
        onWillDestroy(() => {
            websiteSystrayRegistry.remove("website.WebsiteSystrayItem");
            this.websiteService.currentWebsiteId = null;
            websiteSystrayRegistry.trigger("EDIT-WEBSITE");
        });

        let isFrozenOffline = false;
        let isDestroyed = false;
        useEffect(() => {
            if (isDestroyed) {
                return;
            }
            const freeze = this.offlinePlugin.isOffline() && this.state.isEditing;
            if (freeze === isFrozenOffline) {
                return;
            }
            isFrozenOffline = freeze;
            if (freeze) {
                this.blockIframe();
                this.ui.block();
            } else {
                this.unblockIframe();
                this.ui.unblock();
            }
        });
        onWillDestroy(() => {
            isDestroyed = true;
            if (isFrozenOffline) {
                this.ui.unblock();
            }
        });

        useEffect(() => {
            this.websiteContext.edition = this.state.isEditing;
            if (!this.state.isEditing) {
                this.addSystrayItems();
            }
        });
        const updateBuilderOpen = (isEditing) => {
            document.querySelector("body").classList.toggle("o_builder_open", isEditing);
            if (isEditing) {
                // When entering edit mode, the navbar animates upwards.
                // To avoid an abrupt disappearance, we delay adding the
                // 'd-none' class
                this.navBarTimeout = setTimeout(() => {
                    if (!this.state.isEditing) {
                        return;
                    }
                    websiteSystrayRegistry.remove("website.WebsiteSystrayItem");
                    websiteSystrayRegistry.trigger("EDIT-WEBSITE");
                    document
                        .querySelector(".o_builder_open .o_main_navbar")
                        .classList.add("d-none");
                }, 200);
            } else {
                document.querySelector(".o_main_navbar")?.classList.remove("d-none");
            }
        };
        onMounted(() => {
            this.lastIsEditing = this.state.isEditing;
            updateBuilderOpen(this.lastIsEditing);
        });
        onPatched(() => {
            if (this.state.isEditing !== this.lastIsEditing) {
                this.lastIsEditing = this.state.isEditing;
                clearTimeout(this.navBarTimeout);
                updateBuilderOpen(this.lastIsEditing);
            }
        });
        onWillUnmount(() => clearTimeout(this.navBarTimeout));
        onMounted(() => {
            document.body.classList.add("o_website_o_website_preview");
        });
        onWillUnmount(() => {
            document.body.classList.remove("o_website_o_website_preview");
        });
    }

    get testMode() {
        return false;
    }

    get websiteBuilderProps() {
        const iframeLoaded = this.iframeLoaded.then((el) =>
            this.waitForIframeReady().then(() => el)
        );
        const builderProps = {
            closeEditor: this.closeEditor.bind(this),
            editableSelector: "#wrapwrap",
            reloadEditor: this.reloadEditor.bind(this),
            snippetsName: this.snippetsTemplate,
            toggleMobile: this.toggleMobile.bind(this),
            installSnippetModule: this.installSnippetModule.bind(this),
            overlayRef: this.overlayRef,
            iframeLoaded: iframeLoaded,
            isMobile: this.websiteContext.isMobile,
            initialTab: this.reloadContext?.initialTab,
            onlyCustomizeTab: this.translation,
            newInstalledModule: this.newInstalledModule,
            config: {
                reloadContext: this.reloadContext,
                builderSidebar: {
                    withHiddenSidebar: async (cb) => {
                        try {
                            this.state.showSidebar = false;
                            return await cb();
                        } finally {
                            this.state.showSidebar = true;
                        }
                    },
                },
            },
            localOverlayContainerKey: this.localOverlayContainerKey,
        };
        return { translation: this.translation, builderProps };
    }

    get systrayProps() {
        return {
            onNewPage: this.onNewPage.bind(this),
            onEditPage: () => this.onEditPage(),
            iframeLoaded: this.iframeLoaded,
            newInstalledModule: this.newInstalledModule,
        };
    }

    addSystrayItems() {
        if (!websiteSystrayRegistry.contains("website.WebsiteSystrayItem")) {
            websiteSystrayRegistry.add(
                "website.WebsiteSystrayItem",
                {
                    Component: WebsiteSystrayItem,
                    props: this.systrayProps,
                    isDisplayed: () => true,
                },
                { sequence: -100 }
            );
            websiteSystrayRegistry.trigger("EDIT-WEBSITE");
        }
    }

    onNewPage(keepUrl = false) {
        const params = {
            websiteId: this.websiteService.currentWebsite.id,
        };
        if (keepUrl) {
            params.forcedURL = this.websiteService.currentLocation;
        }
        this.dialog.add(AddPageDialog, params);
    }

    /**
     * @param {Object} [options]
     * @param {boolean} [options.isStarting] the action starts in edition, so
     *   its first page is still loading, and is already the draft one
     */
    async onEditPage({ isStarting = false } = {}) {
        if (!this.websiteContent()) {
            await this.iframeLoaded;
        }
        this.websiteContext.showResourceEditor = false;
        this.websiteContext.showVersionHistory = false;
        this.blockIframe();

        // Wait for navigation to complete if currently navigating
        if (this.websiteService.isNavigatingToAnotherPage) {
            await this.websiteService.isNavigatingToAnotherPage.promise;
        }

        // Edits are always saved in the draft, so they are made on top of it.
        if (
            !isStarting &&
            this.websiteService.isDraftEnabled &&
            !this.websiteService.isDraftPreview
        ) {
            this.showDraft();
        }

        await this.loadIframeAndBundles(true);
        window.document.dispatchEvent(
            new CustomEvent("edit_page", {
                detail: {
                    iframeDocument: this.websiteContent().contentDocument.document,
                },
            })
        );
        this.unblockIframe();
        this.state.isEditing = true;
    }
    /**
     * @param {Boolean} isEditing
     */
    async loadIframeAndBundles(isEditing) {
        await this.iframeLoaded;
        if (isEditing) {
            await this.publicRootReady.promise;
            await this.loadAssetsEditBundle();
        }
    }

    async loadAssetsEditBundle() {
        // at this point, the iframe should be loaded. In a normal user flow, the
        // iframe had the time to load and start the js, and has an environment
        // with services. But it could happen (most likely in tours or tests) that
        // the js is not loaded yet. If we load the assets_inside_builder_iframe bundle
        // now, and if it comes first, we'll get a crash. So we make sure that we
        // properly wait for the iframe to be completely ready.
        await this.waitForIframeReady();
        const iframeWindow = this.websiteContent().contentWindow;
        const editServiceStarted = new Promise((resolve) =>
            iframeWindow.addEventListener("WEBSITE-EDIT-SERVICE-STARTED", resolve, { once: true })
        );
        await loadBundle("website.assets_inside_builder_iframe", {
            targetDoc: iframeWindow.document,
        });
        // The iframe starts the services of a loaded bundle only after the
        // ones still starting, and the editor needs website_edit to be
        // listening when its plugins start.
        if (!this.websiteService.websiteRootInstance?.env.services.website_edit) {
            await editServiceStarted;
        }
    }

    /**
     * This replaces the browser url (/odoo/website...) with
     * the iframe's url (it is clearer for the user).
     */
    replaceBrowserUrl() {
        const iframe = this.websiteContent();
        if (!iframe || !iframe.contentWindow) {
            return;
        }

        if (
            !isHTTPSorNakedDomainRedirection(
                iframe.contentWindow.location.origin,
                window.location.origin
            )
        ) {
            // If another domain ends up loading in the iframe (for example,
            // if the iframe is being redirected and has no initial URL, so it
            // loads "about:blank"), do not push that into the history
            // state as that could prevent the user from going back and could
            // trigger a traceback.
            history.replaceState(history.state, document.title, "/odoo");
            return;
        }
        const currentTitle = iframe.contentDocument.title;
        history.replaceState(history.state, currentTitle, iframe.contentDocument.location.href);
        this.title.setParts({ action: currentTitle });
        const frontendIconEl = iframe.contentDocument.querySelector("link[rel~='icon']");
        if (frontendIconEl) {
            document.querySelector("link[rel~='icon']").href = frontendIconEl.href;
        }
    }

    onIframeLoad(ev) {
        // FIX Chrome-only. If you have the backend in a language A but the
        // website in English only, you can 1) modify a record's (event,
        // product...) name in language A (say "New Name").
        // 2) visit the page `/new-name-11` => the server will redirect you to
        // the English page `/origin-11`, which is the only one existing.
        // Chrome caches the redirection.
        // 3) give the same name in English as in language A, try to visit
        // => the server now wants to access `/new-name-11`
        // => Chrome uses the cache to redirect `/new-name-11` to `/origin-11`,
        // => the server tries to redirect to `/new-name-11` => loop.
        // Chrome injects a "Too many redirects" layout in the iframe, which in
        // turn raises a CORS error when the app tries to update the iframe.
        // If we detect that behavior, we reload the iframe with a new query
        // parameter, so that it's not cached for Chrome.
        const iframe = this.websiteContent();
        if (isBrowserChrome() && !iframe.src.includes("iframe_reload")) {
            try {
                /* eslint-disable no-unused-expressions */
                iframe.contentWindow.location.href;
            } catch (err) {
                if (err.name === "SecurityError") {
                    ev.stopImmediatePropagation();
                    // Note that iframe's `src` is the URL used to start the
                    // website preview, it's not sync'd with iframe navigation.
                    const srcUrl = new URL(iframe.src);
                    const pathUrl = new URL(srcUrl.searchParams.get("path"), srcUrl.origin);
                    pathUrl.searchParams.set("iframe_reload", "1");
                    srcUrl.searchParams.set("path", `${pathUrl.pathname}${pathUrl.search}`);
                    // We could inject `pathUrl` directly but keep the same
                    // expected URL format `/website/force/1?path=..`
                    iframe.src = srcUrl.toString();
                    return;
                } else {
                    throw err;
                }
            }
        }
        iframe.contentDocument.body.setAttribute("is-ready", "false");
        if (this.lastPageURL !== iframe.contentWindow.location.href) {
            // Hide Ace Editor when moving to another page.
            this.websiteService.context.showResourceEditor = false;
        }
        this.websiteService.pageDocument = this.websiteContent().contentDocument;
        const url = new URL(this.websiteService.contentWindow.location.href);
        if (url.searchParams.has("edit_translations")) {
            deleteQueryParam("edit_translations", this.websiteService.contentWindow, true);
        }

        this.toggleIsMobile(this.websiteContext.isMobile);
        this.preparePublicRootReady();
        this.setupClickListener();
        this.replaceBrowserUrl();
        this.resolveIframeLoaded();
        this.addWelcomeMessage();
        this.websiteService.hideLoader();
        this.lastPageURL = iframe.contentWindow.location.href;
        this.websiteService.lastUrl = this.lastPageURL;

        if (this.websiteService.isNavigatingToAnotherPage) {
            this.websiteService.isNavigatingToAnotherPage.resolve();
            this.websiteService.isNavigatingToAnotherPage = null;
        }
    }

    blockIframe() {
        this.websiteContent().setAttribute("inert", "");
    }
    unblockIframe() {
        this.websiteContent().removeAttribute("inert");
    }

    setupClickListener() {
        // The clicks on the iframe are listened, so that links with external
        // redirections can be opened in the top window.
        this.websiteContent().contentDocument.addEventListener("click", async (ev) => {
            if (this.state.isEditing) {
                // When in edit mode, prevent the default behaviours of clicks
                // as to avoid DOM changes not handled by the editor.
                // (Such as clicking on a link that triggers navigating to
                // another page.)
                // Don't prevent the click in the error dialog.
                if (!ev.target.closest(".o_error_dialog summary")) {
                    ev.preventDefault();
                }
                return;
            }

            // Forward clicks to close backend client action's navbar
            // dropdowns.
            this.websiteContent().dispatchEvent(new MouseEvent("click", ev));

            const closestEl = ev.target.closest("[href], [action]");
            let url;

            if (closestEl?.action) {
                const { action, method } = closestEl;
                if (isTopWindowURL(new URL(action))) {
                    if (method === "post") {
                        // Prevent the default form submission before awaiting
                        // post(). Otherwise, the browser may submit the form
                        // before the later preventDefault() call.
                        ev.preventDefault();
                        const href = await post(action, { csrf_token: odoo.csrf_token }, "url");
                        url = new URL(href);
                    } else {
                        url = new URL(action);
                    }
                }
            } else if (closestEl?.href) {
                const { href, target } = closestEl;
                if (target !== "_blank") {
                    if (isTopWindowURL(closestEl)) {
                        url = new URL(href);
                    } else {
                        // This scenario triggers a navigation inside the iframe.
                        if (
                            this.websiteContent().contentWindow.location.pathname !==
                            new URL(href).pathname
                        ) {
                            this.websiteService.websiteRootInstance = undefined;
                            if (this.websiteService.isNavigatingToAnotherPage) {
                                this.websiteService.isNavigatingToAnotherPage.resolve();
                            }
                            this.websiteService.isNavigatingToAnotherPage = Promise.withResolvers();
                        }
                        // Keep showing the draft or the version: inject its
                        // param before the browser navigates
                        const { isDraftPreview: draft, previewVersion: version } =
                            this.websiteService;
                        if (
                            !ev.defaultPrevented &&
                            (draft || version) &&
                            new URL(href).origin === window.location.origin
                        ) {
                            ev.preventDefault();
                            showPreview(this.websiteContent().contentWindow, {
                                href,
                                isNewEntry: true,
                                draft,
                                version,
                            });
                            return;
                        }
                    }
                }
            }

            if (url) {
                ev.preventDefault();
                try {
                    location.assign(url);
                } catch {
                    this.notification.add(_t("%s is not a valid URL.", url), {
                        title: _t("Invalid URL"),
                        type: "danger",
                    });
                }
            }
        });
    }

    get editTranslations() {
        return this.props.editTranslations || !!router.current.edit_translations;
    }

    get enableEditor() {
        return this.props.enableEditor || !!router.current.enable_editor;
    }

    get path() {
        let path = this.isRestored
            ? this.websiteService.lastUrl
            : this.props.path || router.current.path;
        if (path) {
            const url = new URL(path, window.location.origin);
            if (isTopWindowURL(url)) {
                // If the client action is initialized with a path that should
                // not be opened inside the iframe (= something we would want to
                // open on the top window), we consider that this is not a valid
                // flow. Instead of trying to open it on the top window, we
                // initialize the iframe with the website homepage...
                path = "/";
            } else {
                // ... otherwise, the path still needs to be normalized (as it
                // would be if the given path was used as an href of a  <a/>
                // element).
                path = url.pathname + url.search;
            }
        } else {
            path = "/";
        }
        if (this.websiteService.isDraftEnabled && (this.enableEditor || this.editTranslations)) {
            path = withDraftParam(path);
        }
        return path;
    }

    get websiteId() {
        return (
            this.props.websiteId ||
            router.current.website_id ||
            this.websiteService.currentWebsiteId ||
            false
        );
    }

    waitForIframeReady() {
        return new Promise((resolve) => {
            const doc = this.websiteContent().contentDocument;
            if (doc.body.getAttribute("is-ready") === "true") {
                resolve();
            } else {
                const observer = new MutationObserver(() => {
                    if (doc.body.getAttribute("is-ready") === "true") {
                        observer.disconnect();
                        resolve();
                    }
                });
                observer.observe(doc.body, { attributes: true, attributeFilter: ["is-ready"] });
            }
        });
    }

    async reloadEditor(url, reloadContext) {
        this.reloadContext = reloadContext || null;
        this.newInstalledModule = undefined;
        await this.reloadIframe(this.state.isEditing, url);
        // Disable the current instance of the builder and trigger a new
        // instance of it with `t-key`
        this.builderSidebarRef().firstElementChild.classList.add("o_builder_disabled");
        this.state.key++;
    }

    async closeEditor(reloadIframe = true) {
        this.reloadContext = null;
        // Don't reopen the snippet dialog on the next builder mount.
        this.newInstalledModule = undefined;
        const isEditing = false;
        this.state.isEditing = isEditing;
        this.addSystrayItems();
        if (reloadIframe) {
            await this.reloadIframe(isEditing);
            // Pop the builder's guard entry only once the iframe has reloaded:
            // Firefox keeps a stale entry if it is popped during the reload.
            if (history.state?.skipRouteChange) {
                router.skipLoad = true;
                const popped = new Promise((resolve) =>
                    window.addEventListener("popstate", resolve, { once: true })
                );
                history.back();
                await popped;
                // The reloaded iframe URL was written on the guard entry.
                this.replaceBrowserUrl();
            }
        }
    }

    showDraft() {
        const contentWindow = this.websiteContent().contentWindow;
        this.preparePublicRootReady();
        this.setIframeLoaded();
        this.websiteService.websiteRootInstance = undefined;
        showPreview(contentWindow, { draft: true });
    }

    async reloadIframe(isEditing = true, url) {
        this.ui.block();
        this.preparePublicRootReady();
        this.setIframeLoaded();
        this.websiteService.websiteRootInstance = undefined;
        if (url) {
            const baseUrl = new URL(this.websiteContent().contentWindow.location);
            const urlObj = new URL(url, baseUrl);
            const pathSegments = urlObj.pathname.split("/").map(encodeURIComponent);
            const encodedPath = pathSegments.join("/");
            const newUrl = new URL(encodedPath, baseUrl);
            newUrl.search = urlObj.search;
            newUrl.hash = urlObj.hash;
            if (newUrl.origin !== baseUrl.origin) {
                console.error("Tried to change the iframe's origin. Reloading instead");
                this.websiteContent().contentWindow.location.reload();
            } else {
                if (history.state?.skipRouteChange) {
                    // Going back to this entry must stay in the website
                    // preview, so it holds its state.
                    history.pushState({ nextState: router.current }, "", newUrl);
                }
                this.websiteContent().contentWindow.location.href = newUrl;
            }
        } else {
            this.websiteContent().contentWindow.location.reload();
        }
        await this.loadIframeAndBundles(isEditing);
        this.ui.unblock();
    }

    reloadWebClient(snippetTitle) {
        const currentPath = encodeURIComponent(window.location.pathname);
        const websiteId = this.websiteService.currentWebsite.id;
        const data = { snippetTitle: snippetTitle };
        const encodedData = encodeURIComponent(JSON.stringify(data));
        redirect(
            `/odoo/action-website.website_preview?website_id=${encodeURIComponent(
                websiteId
            )}&path=${currentPath}&enable_editor=1&module_installed=${encodedData}`
        );
    }

    async installSnippetModule(snippet, beforeInstall) {
        this.dialog.closeAll();
        try {
            await beforeInstall();
            this.websiteService.showLoader({
                title: _t("Install modules, unlock the potential of your website."),
            });
            await this.orm.silent.call("ir.module.module", "button_immediate_install", [
                [parseInt(snippet.moduleId)],
            ]);
            this.websiteService.redirectOutFromLoader({
                redirectAction: () => {
                    this.reloadWebClient(snippet.title);
                },
            });
        } catch (e) {
            this.websiteService.hideLoader({ completeRemainingProgress: false });
            if (e instanceof RPCError) {
                const message = _t("Could not install module %s", snippet.moduleDisplayName);
                this.notification.add(message, {
                    type: "danger",
                    sticky: true,
                });
                return;
            }
            throw e;
        }
    }

    preparePublicRootReady() {
        const deferred = Promise.withResolvers();
        this.publicRootReady = deferred;
        this.websiteContent().contentWindow.addEventListener(
            "PUBLIC-ROOT-READY",
            (event) => {
                this.websiteService.websiteRootInstance = event.detail.rootInstance;
                deferred.resolve();
            },
            { once: true }
        );
    }

    async addWelcomeMessage() {
        if (this.websiteService.isRestrictedEditor && !this.state.isEditing) {
            const wrapEl = this.websiteContent().contentDocument.querySelector(
                "#wrapwrap.homepage #wrap"
            );
            if (wrapEl && !wrapEl.innerHTML.trim()) {
                this.welcomeMessageEl = renderToElement("website.homepage_editor_welcome_message");
                wrapEl.replaceChildren(this.welcomeMessageEl);
            }
        }
    }

    setIframeLoaded() {
        this.iframeLoaded = new Promise((resolve) => {
            this.resolveIframeLoaded = () => {
                this.hotkeyService.registerIframe(this.websiteContent());
                this.websiteContent().contentWindow.addEventListener(
                    "beforeunload",
                    this.onPageUnload.bind(this)
                );

                this.addListeners(this.websiteContent().contentDocument);
                this.iframefallback()?.contentDocument.documentElement.replaceChildren();
                resolve(this.websiteContent());
            };
        });
    }

    onPageUnload() {
        // If the iframe is currently displaying an XML file, the body does not
        // exist, so we do not replace the iframefallback content.
        const websiteDoc = this.websiteContent()?.contentDocument;
        const fallBackDoc = this.iframefallback()?.contentDocument;
        if (!this.state.isEditing && websiteDoc && fallBackDoc) {
            fallBackDoc.documentElement.replaceWith(websiteDoc.documentElement.cloneNode(true));
            const currentScrollEl = getScrollingElement(websiteDoc);
            const scrollElement = getScrollingElement(fallBackDoc);
            scrollElement.scrollTop = currentScrollEl.scrollTop;
            this.cleanIframeFallback();
        }
    }

    cleanIframeFallback() {
        // Remove autoplay in all iframes urls so videos are not
        const iframesEl = this.iframefallback().contentDocument.querySelectorAll(
            'iframe[src]:not([src=""])'
        );
        for (const iframeEl of iframesEl) {
            const url = new URL(iframeEl.src);
            url.searchParams.delete("autoplay");
            iframeEl.src = url.toString();
        }
    }

    toggleMobile() {
        // Adding the mobile class directly, to not wait for the component
        // re-rendering.
        this.websiteService.context.isMobile = !this.websiteService.context.isMobile;
    }

    toggleIsMobile(isMobile) {
        this.websitePreviewRef()?.classList.toggle("o_is_mobile", isMobile);
        this.iframeContainerRef()?.classList.toggle("o_mobile_phone", isMobile);
        this.websiteContent()?.contentDocument.documentElement.classList.toggle(
            "o_is_mobile",
            isMobile
        );
    }

    get aceEditorWidth() {
        const storedWidth = localStorage.getItem("ace_editor_width");
        return storedWidth ? parseInt(storedWidth) : 720;
    }

    onResourceEditorResize(width) {
        localStorage.setItem("ace_editor_width", width);
    }

    get translation() {
        return this.websiteService.currentWebsite.metadata.translatable;
    }

    /**
     * Handles refreshing while the website preview is active.
     * Makes it possible to stay in the backend after an F5 or CTRL-R keypress.
     * Cannot be done through the hotkey service due to F5.
     *
     * @param {KeyboardEvent} ev
     */
    onKeydownRefresh(ev) {
        const hotkey = getActiveHotkey(ev);
        if (hotkey !== "control+r" && hotkey !== "f5") {
            return;
        }
        // The iframe isn't loaded yet: fallback to default refresh.
        if (this.websiteService.contentWindow === undefined) {
            return;
        }
        ev.preventDefault();
        const path = this.websiteService.contentWindow.location;
        const debugMode = this.debugMode.isActive() ? `&debug=${this.debugMode.toString()}` : "";
        redirect(
            `/odoo/action-website.website_preview?path=${encodeURIComponent(path)}${debugMode}`
        );
    }

    /**
     * Registers listeners on both the main document and the iframe document.
     * It can mostly be done through the hotkey service, but not all keys are
     * whitelisted, specifically F5 which we want to override.
     *
     * @param {HTMLElement} target - document or iframe document
     */
    addListeners(target) {
        const listener = (ev) => this.onKeydownRefresh(ev);
        target.addEventListener("keydown", listener);
        this.cleanups.push(() => {
            target.removeEventListener("keydown", listener);
        });
    }

    get isMicrosoftEdge() {
        return isBrowserMicrosoftEdge();
    }
}

function deleteQueryParam(param, target = window, adaptBrowserUrl = false) {
    const url = new URL(target.location.href);
    url.searchParams.delete(param);
    // TODO: maybe to use in the action service
    target.history.replaceState(target.history.state, null, url);
    if (adaptBrowserUrl) {
        deleteQueryParam(param);
    }
}

/**
 * Returns true if the url should be opened in the top
 * window.
 *
 * @param host {string} host of the route.
 * @param pathname {string} path of the route.
 */
function isTopWindowURL({ host, pathname }) {
    for (const fn of registry.category("isTopWindowURL").getAll()) {
        if (fn({ host, pathname })) {
            return true;
        }
    }
    return false;
}

registry
    .category("isTopWindowURL")
    .add("html_builder.website_builder_action", ({ host, pathname }) => {
        const backendRoutes = ["/web", "/web/session/logout", "/odoo"];
        return (
            host !== window.location.host ||
            (pathname &&
                (backendRoutes.includes(pathname) ||
                    pathname.startsWith("/@/") ||
                    pathname.startsWith("/odoo/") ||
                    pathname.startsWith("/web/content/") ||
                    pathname.startsWith("/document/share/")))
        );
    });

registry.category("actions").add("website_preview", WebsiteBuilderClientAction);
