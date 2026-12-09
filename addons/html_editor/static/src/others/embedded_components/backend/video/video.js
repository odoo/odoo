import { PLATFORMS } from "@html_editor/main/media/media_dialog/video_selector";
import {
    getEmbeddedProps,
    StateChangeManager,
    useEmbeddedState,
} from "@html_editor/others/embedded_component_utils";
import { ReadonlyEmbeddedVideoComponent } from "@html_editor/others/embedded_components/core/video/readonly_video";
import {
    Component,
    onMounted,
    onWillDestroy,
    onWillUnmount,
    signal,
    t,
    useListener,
    useProps,
} from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";

export class VideoSettings extends Component {
    static template = "html_editor.VideoSettings";
    static components = { Dropdown, DropdownItem };
    props = useProps({
        videoBlock: t.instanceOf(HTMLElement),
        overlay: t.object().optional(),
        replaceVideo: t.function(),
        removeVideo: t.function(),
        focusEditable: t.function(),
        dropdown: t.object(),
    });

    menuRef = signal.ref();

    setup() {
        if (!hasTouch()) {
            onMounted(() => {
                this.menuRef()?.addEventListener("pointerleave", () => {
                    if (!this.props.dropdown.isOpen) {
                        this.props.overlay.close();
                    }
                });
            });

            useListener(document, "pointerdown", () => {
                if (this.props.dropdown.isOpen) {
                    return;
                }
                this.props.overlay.close();
            });
        }

        onWillUnmount(() => {
            if (!this.props.videoBlock.isConnected) {
                this.props.focusEditable();
            }
        });
    }
}

export class EmbeddedVideoComponent extends ReadonlyEmbeddedVideoComponent {
    static template = "html_editor.EditableEmbeddedVideo";
    static components = { VideoSettings };

    videoEmbedProps = useProps({
        host: t.instanceOf(HTMLElement),
        createOverlay: t.function().optional(),
        focusEditable: t.function().optional(),
        commit: t.function().optional(),
        openVideoSelectorDialog: t.function().optional(),
    });

    playerRef = signal.ref();

    setup() {
        super.setup();
        this.videoBlock = this.videoEmbedProps.host;
        this.hasTouch = hasTouch();
        this.state = useEmbeddedState(this.videoBlock);

        if (!this.state.platform || !this.state.videoId) {
            if (!this.props.src) {
                console.error("Video data missing to mount video embedded Component");
                return;
            }
            const videoData = this.getVideoDataFromSrc(this.props.src);
            if (videoData) {
                this.state.platform = videoData.platform;
                this.state.videoId = videoData.videoId;
                this.state.baseUrl = videoData.baseUrl;
                this.state.params = videoData.options;
            } else {
                console.error("Provided src is not a valid url or supported platform");
            }
        }

        this.dropdown = useDropdownState();
        this.videoSettingsProps = {
            videoBlock: this.videoBlock,
            replaceVideo: () => {
                this.videoEmbedProps.openVideoSelectorDialog((media) => {
                    this.replaceVideo(media);
                }, this.playerRef());
            },
            removeVideo: () => {
                this.videoBlock.remove();
                this.videoEmbedProps.commit();
            },
            focusEditable: this.videoEmbedProps.focusEditable,
            dropdown: this.dropdown,
        };

        // On touch devices, the video settings are rendered by the template.
        if (!this.hasTouch) {
            this.videoSettingsOverlay = this.videoEmbedProps.createOverlay(VideoSettings, {
                positionOptions: {
                    position: "right-start",
                },
                className: "video-overlay",
                closeOnPointerdown: false,
            });

            useListener(this.videoBlock, "pointerenter", () => {
                this.videoSettingsOverlay.open({
                    target: this.videoBlock,
                    props: {
                        ...this.videoSettingsProps,
                        overlay: this.videoSettingsOverlay,
                    },
                });
            });

            useListener(this.videoBlock, "pointerleave", (e) => {
                if (this.dropdown.isOpen || e.relatedTarget?.closest(".video-overlay")) {
                    return;
                }
                this.videoSettingsOverlay.close();
            });

            onWillDestroy(() => {
                this.videoSettingsOverlay.close();
            });
        }
    }

    get embedUrl() {
        const platFormClass = PLATFORMS[this.state.platform];
        return platFormClass.getEmbedUrl(this.state.videoId, this.state.params);
    }

    /**
     * Replace a video in the editor
     * @param {Object} media
     */
    replaceVideo(media) {
        this.state.baseUrl = media.baseUrl;
        this.state.embedUrl = media.embedUrl;
        this.state.platform = media.platform;
        this.state.videoId = media.videoId;
        this.state.params = media.options;
        const isVertical = !!media.options?.isVertical;
        if (isVertical) {
            this.videoBlock.dataset.isVertical = "true";
        } else {
            delete this.videoBlock.dataset.isVertical;
        }
        this.videoBlock.classList.toggle("media_iframe_video_size_for_vertical", isVertical);
        this.videoEmbedProps.focusEditable();
    }
}

export const videoEmbedding = {
    name: "video",
    Component: EmbeddedVideoComponent,
    getProps: (host) => ({ host, ...getEmbeddedProps(host) }),
    getStateChangeManager: (config) => new StateChangeManager(config),
};
