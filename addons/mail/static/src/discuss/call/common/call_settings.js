import {
    Component,
    onWillUnmount,
    signal,
    t,
    useListener,
    usePlugin,
    useProps,
    xml,
} from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { useService } from "@web/core/utils/hooks";
import { Tabs, Tab } from "@mail/core/common/tabs";
import { useMicrophoneVolume } from "@mail/utils/common/hooks";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { CameraPreview } from "@mail/discuss/call/common/camera_preview";
import { DeviceSelect } from "@mail/discuss/call/common/device_select";
import { Dialog } from "@web/core/dialog/dialog";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { PttExtensionPlugin } from "@mail/discuss/call/common/ptt_extension_plugin";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";

/** Largest side, in pixels, of a stored background image. */
const BACKGROUND_IMAGE_MAX_SIZE = 1280;

/**
 * Downscales the image file and encodes it as a JPEG data URL, small enough to be kept in the
 * local storage.
 *
 * @param {File} file
 * @returns {Promise<string>}
 */
async function resizeImageToDataURL(file) {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, BACKGROUND_IMAGE_MAX_SIZE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    return canvas.toDataURL("image/jpeg", 0.85);
}

export class CallSettings extends Component {
    static template = "discuss.CallSettings";
    static components = { ActionPanel, CameraPreview, DeviceSelect, Tabs, Tab };

    debugMode = usePlugin(DebugModePlugin);

    setup() {
        super.setup();
        this.props = useProps({
            close: t.function([t.instanceOf(MouseEvent)]).optional(),
            initialTab: t.string().optional(),
            isCompact: t.boolean().optional(),
            withActionPanel: t.boolean().optional(true),
        });
        this.notification = usePlugin(NotificationPlugin);
        this.showCameraPreview = signal(false);
        this.store = useService("mail.store");
        this.rtc = useService("discuss.rtc");
        this.microphoneVolume = useMicrophoneVolume();
        this.pttExtService = usePlugin(PttExtensionPlugin);
        useListener(window, "keydown", (ev) => this._onKeyDown(ev), { capture: true });
        useListener(window, "keyup", (ev) => this._onKeyUp(ev), { capture: true });
        onWillUnmount(() => (this.store.settings.isRegisteringKey = false));
        this.isMobileOS = isMobileOS;
    }

    get stopText() {
        return _t("Stop");
    }

    get testText() {
        return _t("Test");
    }

    _onKeyDown(ev) {
        if (!this.store.settings.isRegisteringKey) {
            return;
        }
        ev.stopPropagation();
        ev.preventDefault();
        this.store.settings.setPushToTalkKey(ev);
    }

    _onKeyUp(ev) {
        if (!this.store.settings.isRegisteringKey) {
            return;
        }
        ev.stopPropagation();
        ev.preventDefault();
        this.store.settings.isRegisteringKey = false;
    }

    onChangeLogRtc(ev) {
        this.store.settings.logRtc = ev.target.checked;
    }

    onClickDownloadLogs() {
        this.rtc.dumpLogs({ download: true });
    }

    onClickRegisterKeyButton() {
        this.store.settings.isRegisteringKey = !this.store.settings.isRegisteringKey;
    }

    onChangeDelay(ev) {
        this.store.settings.setDelayValue(ev.target.value);
    }

    onChangeBlur(ev) {
        this.store.settings.useBlur = ev.target.checked;
    }

    onChangeCallAutoFocus() {
        this.store.settings.useCallAutoFocus = !this.store.settings.useCallAutoFocus;
    }

    onChangePushToTalk(ev) {
        this.store.settings.usePushToTalk = ev.target.checked;
    }

    onChangeShowCameraPreview(ev) {
        this.showCameraPreview.set(ev.target.checked);
    }

    onCameraStateChange(isCameraActive) {
        if (!isCameraActive) {
            this.showCameraPreview.set(false);
            this.notification.add(
                _t("Couldn't show the camera preview. Check that your camera is available."),
                { type: "warning" }
            );
        }
    }

    onInputBackgroundBlurAmount(ev) {
        this.store.settings.backgroundBlurAmount = Number(ev.target.value);
    }

    onInputEdgeBlurAmount(ev) {
        this.store.settings.edgeBlurAmount = Number(ev.target.value);
    }

    async onChangeBackgroundImage(ev) {
        const file = ev.target.files[0];
        ev.target.value = "";
        if (!file) {
            return;
        }
        try {
            const image = await resizeImageToDataURL(file);
            this.store.settings.customBackgroundImage = image;
            this.store.settings.backgroundImage = image;
        } catch {
            this.notification.add(_t("This image could not be loaded."), { type: "warning" });
        }
    }

    /** Last image uploaded by the user, as a data URL, or empty. */
    get customBackgroundImage() {
        return this.store.settings.customBackgroundImage;
    }

    /**
     * Background image currently applied, or empty when the background is blurred. A company
     * background that was removed since it was picked counts as blurred, as it can't be loaded.
     */
    get activeBackgroundImage() {
        const image = this.store.settings.backgroundImage;
        const isCompanyBackground = this.store.call_backgrounds.some((background) =>
            this.isActiveBackground(background.url)
        );
        return (image && image === this.customBackgroundImage) || isCompanyBackground ? image : "";
    }

    /**
     * Whether the company background at this URL is the applied one. The `unique` query parameter
     * changes when the background is edited, but the stored URL still serves the current image.
     *
     * @param {string} url
     */
    isActiveBackground(url) {
        const image = this.store.settings.backgroundImage;
        return Boolean(image) && image.split("?")[0] === url.split("?")[0];
    }

    /** @param {string} image URL of the background image, or empty to blur the background. */
    selectBackgroundImage(image) {
        this.store.settings.backgroundImage = image;
    }
}

export class CallSettingsDialog extends Component {
    static template = xml`
        <Dialog size="'md'" footer="false" title.translate="Voice &amp; Video Settings">
            <CallSettings initialTab="this.props.initialTab" withActionPanel="false"/>
        </Dialog>
    `;
    props = useProps({ initialTab: t.string().optional() });
    static components = { CallSettings, Dialog };
}
