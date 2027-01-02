import { useEditor } from "@html_editor/editor";
import { LocalOverlayContainer } from "@html_editor/local_overlay_container";
import { isVisible } from "@html_editor/utils/dom_info";
import { loadIframe, loadIframeBundles } from "@mail/convert_inline/iframe_utils";
import {
    Component,
    onMounted,
    onPatched,
    onWillDestroy,
    onWillUnmount,
    useProps,
    signal,
    proxy,
    t,
    useEffect,
    useScope,
} from "@odoo/owl";
import { LazyComponent } from "@web/core/lazy_component";
import { isBrowserSafari } from "@web/core/browser/feature_detection";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { uniqueId } from "@web/core/utils/functions";
import { useBus, useService } from "@web/core/utils/hooks";
import { renderToFragment } from "@web/core/utils/render";
import { closestScrollableY } from "@web/core/utils/scrolling";
import { useThrottleForAnimation } from "@web/core/utils/timing";
import { loadGoogleFonts } from "./mass_mailing_iframe_utils";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { isBlock } from "@html_editor/utils/blocks";

const IFRAME_VALUE_SELECTOR = ".o_mass_mailing_value";

export class MassMailingIframe extends Component {
    static template = "mass_mailing.MassMailingIframe";
    static components = {
        LazyComponent,
        LocalOverlayContainer,
    };
    props = useProps({
        config: t.object(),
        saveRecord: t.function(),
        discardIframe: t.function(),
        showFullscreen: t.boolean().optional(),
        showThemeSelector: t.boolean().optional(),
        showCodeView: t.boolean().optional(),
        toggleCodeView: t.function().optional(),
        readonly: t.boolean().optional(),
        onEditorLoad: t.function().optional(() => () => {}),
        onFocus: t.function().optional(() => () => {}),
        extraClass: t.string().optional(),
        withBuilder: t.boolean().optional(),
    });

    sidebarRef = signal.ref();
    iframeRef = useProps.static("iframeRef", t.signal(t.ref()));
    iframeWrapperRef = useProps.static("iframeWrapperRef", t.signal(t.ref()));

    scope = useScope();

    setup() {
        this.ui = useService("ui");
        this.overlayRef = signal.ref();
        this.isRTL = localization.direction === "rtl";
        this.localOverlayContainerKey = uniqueId("mass_mailing_iframe");
        this.state = proxy({
            showFullscreen: this.props.showFullscreen && !this.ui.isSmall,
            isMobile: false,
            isSmall: this.ui.isSmall,
            ready: false,
            editorReady: false,
            emptyBody: false,
            fullscreenButtonLabel: "",
        });
        useBus(this.ui.bus, "resize", () => {
            if (this.state.isSmall !== this.ui.isSmall) {
                this.state.isSmall = this.ui.isSmall;
                this.toggleFullScreen(false);
            }
        });
        useEffect(() => {
            this.state.fullscreenButtonLabel = this.state.emptyBody
                ? _t("Start Designing")
                : _t("Edit Design");
        });
        this.iframeLoaded = Promise.withResolvers();
        useHotkey("escape", () => this.toggleFullScreen(false));
        onMounted(() => {
            this.setupIframe();
        });
        if (!this.props.readonly && !this.props.withBuilder) {
            this.editor = useEditor(this.props.config);
            this.props.onEditorLoad(this.editor);
            onWillDestroy(() => {
                this.editor.destroy(true);
            });
            this.setupBasicEditor();
        }
        const iframeResize = () => {
            const iframe = this.iframeRef();
            if (this.state.isMobile) {
                // aspect-ratio of internal screen of /html_builder/static/img/phone.svg
                iframe.style.height = "668px";
                iframe.style.width = "367px";
                return;
            }
            iframe.style.width = "";
            if (this.state.showFullscreen) {
                iframe.style.height = "100%";
            } else {
                const height = Math.trunc(
                    iframe.contentDocument.body
                        .querySelector(IFRAME_VALUE_SELECTOR)
                        .getBoundingClientRect().height
                );
                iframe.style.height = height + "px";
            }
        };
        const sidebarResize = () => {
            const sidebar = this.sidebarRef();
            if (!sidebar) {
                return;
            }
            if (this.state.showFullscreen) {
                sidebar.style.top = "0";
                sidebar.style.height = "100%";
            } else if (this.env.inDialog) {
                const scrollableY = closestScrollableY(sidebar);
                if (scrollableY) {
                    const rect = scrollableY.getBoundingClientRect();
                    sidebar.style.height = `${rect.height}px`;
                    sidebar.style.top = "0";
                }
            } else {
                const scrollableY = closestScrollableY(sidebar);
                let stickyHeight = 0;
                let stickyZindex = 0;
                if (scrollableY) {
                    const statusBar = scrollableY.querySelector(".o_form_statusbar");
                    if (statusBar) {
                        const statusBarStyle = getComputedStyle(statusBar);
                        if (statusBarStyle.position === "sticky") {
                            stickyHeight += statusBar.getBoundingClientRect().height;
                        }
                        stickyZindex = parseInt(statusBarStyle.zIndex) || 0;
                    }
                }
                const top = scrollableY
                    ? `${
                          -1 * (parseInt(getComputedStyle(scrollableY).paddingTop) || 0) +
                          stickyHeight
                      }px`
                    : `${stickyHeight}px`;
                const maxHeight = this.state.isMobile
                    ? 1000
                    : Math.max(
                          // height to fill remaining viewport space on an unscrolled page
                          window.innerHeight - sidebar.parentElement.getBoundingClientRect().y - 5,
                          // height of the parent element
                          sidebar.parentElement.clientHeight
                      );
                const offsetHeight =
                    window.innerHeight -
                    stickyHeight -
                    document.querySelector(".o_content").getBoundingClientRect().y;
                sidebar.style.height = `${Math.min(maxHeight, offsetHeight)}px`;
                sidebar.style.top = top;
                if (stickyZindex > 0) {
                    sidebar.style.zIndex = `${stickyZindex - 1}`;
                }
            }
        };
        this.throttledResize = useThrottleForAnimation(() => {
            if (this.scope.isDestroyed()) {
                return;
            }
            iframeResize();
            sidebarResize();
        });
        // Both run once the dom is updated: the resize measures the sidebar,
        // which is only shown in fullscreen.
        let shownFullscreen;
        const onFullscreenChange = () => {
            if (this.state.showFullscreen === shownFullscreen) {
                return;
            }
            shownFullscreen = this.state.showFullscreen;
            this.iframeLoaded.promise.then(() => {
                if (this.scope.isDestroyed()) {
                    return;
                }
                this.iframeRef().contentDocument.body.classList[
                    this.state.showFullscreen ? "add" : "remove"
                ]("o_mass_mailing_iframe_fullscreen");
                this.throttledResize();
                this.editor?.shared.builderOverlay?.refreshOverlays();
            });
        };
        onMounted(onFullscreenChange);
        onPatched(onFullscreenChange);
        let shownMobile;
        const onMobileChange = () => {
            if (this.state.isMobile === shownMobile) {
                return;
            }
            shownMobile = this.state.isMobile;
            this.iframeLoaded.promise.then(() => {
                if (this.scope.isDestroyed()) {
                    return;
                }
                this.iframeRef().contentDocument.body.classList[
                    this.state.isMobile ? "add" : "remove"
                ]("o_mass_mailing_iframe_mobile");
                this.throttledResize();
                this.editor?.shared.builderOverlay?.refreshOverlays();
            });
        };
        onMounted(onMobileChange);
        onPatched(onMobileChange);
        onWillUnmount(() => {
            if (this.htmlResizeObserver) {
                this.htmlResizeObserver.disconnect();
            }
        });
        onWillDestroy(() => {
            this.iframeLoaded.resolve(false);
        });
    }

    get isBrowserSafari() {
        return isBrowserSafari();
    }

    async setupIframe() {
        let loadingError;
        try {
            await loadIframe(this.iframeRef(), (iframe) => {
                iframe.contentDocument.head.appendChild(this.renderHeadContent());
                return this.loadIframeAssets();
            });
        } catch (error) {
            loadingError = error;
        }
        if (this.scope.isDestroyed()) {
            return;
        } else if (loadingError) {
            throw loadingError;
        }
        this.htmlResizeObserver = new ResizeObserver(this.throttledResize);
        this.iframeRef().contentDocument.body.classList.add("o_in_iframe");
        if (this.props.withBuilder) {
            this.iframeRef().contentDocument.body.classList.add("o_mass_mailing_with_builder");
        } else {
            this.iframeRef().contentDocument.body.classList.add("bg-white");
        }
        this.iframeRef().contentDocument.body.appendChild(this.renderBodyContent());
        this.htmlResizeObserver.observe(
            this.iframeRef().contentDocument.body.querySelector(IFRAME_VALUE_SELECTOR)
        );
        if (this.props.readonly) {
            this.retargetLinks(
                this.iframeRef().contentDocument.body.querySelector(IFRAME_VALUE_SELECTOR)
            );
            this.fixInlineDynamicPlaceholders(this.iframeRef());
        }
        // Set `ready` symbol for tours
        this.iframeRef().setAttribute("is-ready", "true");
        this.iframeRef().contentWindow.addEventListener("beforeUnload", () => {
            this.iframeRef().removeAttribute("is-ready");
        });
        this.iframeRef().contentWindow.addEventListener("focus", this.props.onFocus.bind(this));
        this.iframeLoaded.resolve(this.iframeRef());
        this.state.ready = true;
    }

    /**
     * As no plugins are loaded in readonly mode, we manually set inlining attributes to
     * any t-element that might be present in the document, provided its children are inline
     * (which should always be the case for mass_mailing).
     * TODO: move this to a readonly plugin once they are implemented
     * @param {HTMLElement} iframe
     */
    fixInlineDynamicPlaceholders(iframe) {
        const checkAllInline = function (el) {
            return [...el.children].every((child) => {
                if (child.tagName === "T") {
                    return checkAllInline(child);
                } else {
                    return !isBlock(child);
                }
            });
        };
        for (const el of iframe.contentDocument.body.querySelectorAll("t")) {
            if (checkAllInline(el)) {
                el.setAttribute("data-oe-t-inline", "true");
            }
        }
    }

    async setupBasicEditor() {
        await this.iframeLoaded.promise;
        if (this.scope.isDestroyed()) {
            return;
        }
        this.editor.config.localOverlayContainers = {
            key: this.localOverlayContainerKey,
            ref: this.overlayRef,
        };
        this.editor.attachTo(
            this.iframeRef().contentDocument.body.querySelector(IFRAME_VALUE_SELECTOR)
        );
    }

    async loadIframeAssets() {
        const { readonly, withBuilder } = this.props;
        let iframeBundles;
        if (readonly) {
            iframeBundles = ["mass_mailing.assets_iframe_style"];
        } else if (withBuilder) {
            iframeBundles = ["mass_mailing.assets_inside_builder_iframe"];
        } else {
            iframeBundles = ["mass_mailing.assets_inside_basic_editor_iframe"];
        }
        return Promise.all([
            loadIframeBundles(this.iframeRef(), iframeBundles),
            loadGoogleFonts(this.iframeRef().contentDocument),
        ]);
    }

    renderHeadContent() {
        return renderToFragment("mass_mailing.IframeHead", this);
    }

    renderBodyContent() {
        return renderToFragment("mass_mailing.IframeBody", this);
    }

    getBuilderProps() {
        const onEditorReady = this.props.config.onEditorReady;
        return {
            overlayRef: this.overlayRef,
            iframeLoaded: this.iframeLoaded.promise,
            snippetsName: "mass_mailing.email_designer_snippets",
            config: {
                ...this.props.config,
                onEditorReady: () => {
                    const updateEditorReady = () => {
                        if (this.editor?.editable) {
                            this.state.editorReady = true;
                            this.state.emptyBody = !isVisible(this.editor.editable);
                        }
                    };
                    return onEditorReady().then(updateEditorReady, updateEditorReady);
                },
            },
            isMobile: this.state.isMobile,
            toggleMobile: () => {
                this.iframeRef().contentDocument.body.scrollTop = 0;
                this.state.isMobile = !this.state.isMobile;
            },
            editableSelector: IFRAME_VALUE_SELECTOR,
            onEditorLoad: (editor) => {
                if (this.editor) {
                    this.editor.destroy();
                }
                this.editor = editor;
                this.props.onEditorLoad(editor);
            },
            getThemeTab: () =>
                odoo.loader.modules.get("@mass_mailing/builder/tabs/design_tab").DesignTab,
            themeTabDisplayName: _t("Design"),
            localOverlayContainerKey: this.localOverlayContainerKey,
        };
    }

    /**
     * Ensure all links are opened in a new tab.
     */
    retargetLinks(container) {
        for (const link of container.querySelectorAll("a")) {
            this.retargetLink(link);
        }
    }

    retargetLink(link) {
        link.setAttribute("target", "_blank");
        link.setAttribute("rel", "noreferrer");
    }

    async saveAndClose() {
        this.toggleFullScreen(false);
        await this.props.saveRecord();
    }

    async discardAndClose() {
        await this.props.discardIframe();
        this.toggleFullScreen(false);
    }

    toggleFullScreen(force = false) {
        if (this.state.showFullscreen === force) {
            return;
        }
        this.state.showFullscreen = force;
        if (!this.state.showFullscreen) {
            this.state.isMobile = false;
            if (this.editor?.editable) {
                this.state.emptyBody = !isVisible(this.editor.editable);
                this.iframeRef().contentDocument.getSelection().removeAllRanges();
                this.editor.shared.builderOptions.deactivateContainers();
            }
        }
        this.iframeRef().contentDocument.body.classList.toggle(
            "pe-none",
            this.state.isSmall ? false : !this.state.showFullscreen
        );
    }
}
