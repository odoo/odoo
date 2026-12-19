import { Component, onMounted, onPatched, status, useExternalListener, useRef } from "@odoo/owl";
import { isIOS } from "@web/core/browser/feature_detection";
import { useService } from "@web/core/utils/hooks";

/**
 * @typedef {Object} Props
 * @property {import("models").RtcSession} session
 * @extends {Component<Props, Env>}
 */
export class CallParticipantVideo extends Component {
    static props = ["session", "type", "inset?"];
    static template = "discuss.CallParticipantVideo";

    setup() {
        super.setup();
        this.rtc = useService("discuss.rtc");
        this.store = useService("mail.store");
        this.root = useRef("root");
        this.isIOS = isIOS();
        onMounted(() => {
            if (this.isIOS) {
                // iOS 27 issue when painting a MediaStream <video> cloned from a <template>
                // (WebKit bugs 320979 / 323213). Replace it by a document-created one for now.
                const root = this.root;
                const video = document.createElement("video");
                for (const { name, value } of root.el.attributes) {
                    video.setAttribute(name, value);
                }
                video.addEventListener("loadedmetadata", () => this.onVideoLoadedMetaData());
                root.el.replaceWith(video);
                this.root = { el: video };
            }
            this._update();
        });
        onPatched(() => this._update());
        useExternalListener(this.env.bus, "RTC-SERVICE:PLAY_MEDIA", async () => {
            await this.play();
        });
    }

    _update() {
        if (!this.root.el) {
            return;
        }
        if (!this.props.session || !this.props.session.getStream(this.props.type)) {
            this.root.el.srcObject = undefined;
        } else {
            this.root.el.srcObject = this.props.session.getStream(this.props.type);
        }
        this.root.el.load();
    }

    async play() {
        try {
            await this.root.el?.play?.();
            this.props.session.videoError = undefined;
        } catch (error) {
            if (status(this) === "destroyed") {
                return;
            }
            this.props.session.videoError = error.name;
        }
    }

    async onVideoLoadedMetaData() {
        await this.play();
    }
}
