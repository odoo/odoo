import { NO_BACKGROUND_EFFECT } from "@mail/core/common/settings_model";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { closeStream } from "@mail/utils/common/misc";

import { onWillDestroy, Plugin, proxy, useOnChange, usePlugin } from "@odoo/owl";

import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { services } from "@web/core/services";

export class CameraPreviewPlugin extends Plugin {
    /**
     * The CameraPreviewPlugin depends on NotificationPlugin and StorePlugin.
     * Start it after both.
     */
    static sequence = 120;

    notification = usePlugin(NotificationPlugin);
    store = usePlugin(StorePlugin);
    state = proxy({
        backgroundEffectManager: null,
        backgroundEffectRequestId: 0,
        backgroundEffectStream: null,
        cameraRequestId: 0,
        cameraErrorCount: 0,
        isEnablingCamera: false,
        isRestartQueued: false,
        videoStream: null,
    });

    setup() {
        this.rtc = this.store.rtc;
        this.consumerCount = 0;
        useOnChange(
            () => [this.rtc.cameraPermission],
            (cameraPermission) => {
                if (cameraPermission !== "granted" && this.consumerCount) {
                    this.failCamera();
                } else if (
                    cameraPermission === "granted" &&
                    this.consumerCount &&
                    !this.state.videoStream
                ) {
                    this.enableCamera();
                }
            },
            { initialRun: false }
        );
        useOnChange(
            () => [this.store.settings.cameraInputDeviceId],
            () => {
                if (!this.consumerCount) {
                    return;
                }
                if (this.state.isEnablingCamera) {
                    this.state.isRestartQueued = true;
                    this.cancelBackgroundEffect();
                } else if (this.state.videoStream) {
                    this.restartCamera();
                }
            },
            { initialRun: false }
        );
        useOnChange(
            () => [this.store.settings.hasBackgroundEffect],
            (hasBackgroundEffect) => {
                if (!this.consumerCount || !this.state.videoStream) {
                    return;
                }
                if (hasBackgroundEffect) {
                    this.enableBackgroundEffect();
                } else {
                    this.cancelBackgroundEffect();
                }
            },
            { initialRun: false }
        );
        useOnChange(
            () => [this.store.settings.edgeBlurAmount, this.store.settings.backgroundEffect],
            (edgeBlurAmount, backgroundEffect) => {
                if (this.state.backgroundEffectManager) {
                    this.state.backgroundEffectManager.edgeBlur = edgeBlurAmount;
                    this.state.backgroundEffectManager.setBackgroundEffect(backgroundEffect);
                }
            },
            { initialRun: false }
        );
        onWillDestroy(() => this.stopPreviewCapture());
    }

    acquire() {
        this.consumerCount++;
        if (this.state.videoStream) {
            return;
        }
        if (this.state.isEnablingCamera) {
            if (this.consumerCount === 1) {
                this.state.isRestartQueued = true;
            }
            return;
        }
        this.enableCamera();
    }

    release() {
        if (!this.consumerCount) {
            return;
        }
        this.consumerCount--;
        if (!this.consumerCount) {
            this.state.isRestartQueued = false;
            this.stopPreviewCapture();
        }
    }

    cancelBackgroundEffect() {
        this.state.backgroundEffectRequestId++;
        this.state.backgroundEffectManager?.close();
        this.state.backgroundEffectManager = null;
        this.state.backgroundEffectStream = null;
    }

    stopPreviewCapture() {
        this.state.cameraRequestId++;
        closeStream(this.state.videoStream);
        this.state.videoStream = null;
        this.cancelBackgroundEffect();
    }

    failCamera() {
        this.state.isRestartQueued = false;
        this.stopPreviewCapture();
        this.state.cameraErrorCount++;
    }

    async enableBackgroundEffect() {
        const videoStream = this.state.videoStream;
        if (!videoStream || this.state.backgroundEffectManager) {
            return;
        }
        const requestId = ++this.state.backgroundEffectRequestId;
        try {
            const backgroundEffectManager = this.rtc.applyBackgroundEffect(videoStream);
            this.state.backgroundEffectManager = backgroundEffectManager;
            const backgroundEffectStream = await backgroundEffectManager.stream;
            if (requestId === this.state.backgroundEffectRequestId) {
                this.state.backgroundEffectStream = backgroundEffectStream;
            }
        } catch (error) {
            if (requestId === this.state.backgroundEffectRequestId) {
                this.notification.add(error.message, { type: "warning" });
                this.store.settings.backgroundEffect = NO_BACKGROUND_EFFECT;
            }
        }
    }

    async enableCamera() {
        if (this.state.videoStream || this.state.isEnablingCamera || !this.consumerCount) {
            return;
        }
        this.state.isEnablingCamera = true;
        const requestId = ++this.state.cameraRequestId;
        try {
            const hasPermission =
                this.rtc.cameraPermission === "granted" ||
                (await this.rtc.askForBrowserPermission({ video: true }));
            if (!this.consumerCount || requestId !== this.state.cameraRequestId) {
                return;
            }
            if (!hasPermission) {
                this.failCamera();
                return;
            }
            const cameraInputDeviceId = this.store.settings.cameraInputDeviceId;
            const stream = await navigator.mediaDevices.getUserMedia({
                video: this.store.settings.cameraConstraints,
            });
            if (
                !this.consumerCount ||
                requestId !== this.state.cameraRequestId ||
                this.store.settings.cameraInputDeviceId !== cameraInputDeviceId
            ) {
                closeStream(stream);
                if (this.consumerCount && requestId === this.state.cameraRequestId) {
                    this.state.isRestartQueued = true;
                }
                return;
            }
            this.state.videoStream = stream;
            if (this.store.settings.hasBackgroundEffect) {
                await this.enableBackgroundEffect();
            }
        } catch {
            if (
                this.consumerCount &&
                requestId === this.state.cameraRequestId &&
                !this.state.isRestartQueued
            ) {
                this.failCamera();
            }
        } finally {
            this.state.isEnablingCamera = false;
            const isRestartQueued = this.state.isRestartQueued;
            this.state.isRestartQueued = false;
            if (isRestartQueued && this.consumerCount) {
                this.restartCamera();
            }
        }
    }

    restartCamera() {
        this.stopPreviewCapture();
        this.enableCamera();
    }
}

services.add(CameraPreviewPlugin);
