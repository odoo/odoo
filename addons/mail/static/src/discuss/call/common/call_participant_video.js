import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { Component, signal, t, useEffect, useListener, useScope } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

export class CallParticipantVideo extends Component {
    static template = "discuss.CallParticipantVideo";

    root = signal.ref();

    scope = useScope();

    setup() {
        super.setup();
        this.rtc = useService("discuss.rtc");
        this.store = useService("mail.store");
        this.props = usePropsPlus({
            inset: t.boolean().optional(),
            isCropped: t.boolean().optional(),
            session: propStatic(t.instanceOf(this.store["discuss.channel.rtc.session"])),
            type: propStatic(t.selection(["camera", "screen"])),
        });
        useEffect(() => {
            const el = this.root();
            if (!el) {
                return;
            }
            el.srcObject = this.props.session.getStream(this.props.type) || null;
            el.load();
            return () => {
                el.srcObject = null;
                el.load();
            };
        });
        useListener(this.env.bus, "RTC-SERVICE:PLAY_MEDIA", async () => {
            await this.play();
        });
    }

    async play() {
        try {
            await this.root()?.play?.();
            this.props.session.videoError = undefined;
        } catch (error) {
            if (this.scope.isDestroyed()) {
                return;
            }
            this.props.session.videoError = error.name;
        }
    }

    async onVideoLoadedMetaData() {
        await this.play();
    }
}
