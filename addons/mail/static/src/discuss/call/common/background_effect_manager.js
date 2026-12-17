import { getBackgroundImage } from "@mail/discuss/call/common/background_effects";
import { closeStream } from "@mail/utils/common/misc";

import { _t } from "@web/core/l10n/translation";

const FPS = 30; // Frames per second for the background effect stream
const BLUR_AMOUNTS = { hard: 20, soft: 10 };

function drawAndBlurImageOnCanvas(image, blurAmount, canvas) {
    canvas.width = image.width;
    canvas.height = image.height;
    if (blurAmount === 0) {
        canvas.getContext("2d").drawImage(image, 0, 0, image.width, image.height);
        return;
    }
    canvas.getContext("2d").clearRect(0, 0, image.width, image.height);
    canvas.getContext("2d").save();
    // FIXME : Does not work on safari https://bugs.webkit.org/show_bug.cgi?id=198416
    canvas.getContext("2d").filter = `blur(${blurAmount}px)`;
    canvas.getContext("2d").drawImage(image, 0, 0, image.width, image.height);
    canvas.getContext("2d").restore();
}

/**
 * Draws the image centered on the canvas, scaled to fill it with its aspect kept.
 *
 * @param {ImageBitmap} image
 * @param {number} width of the canvas, in px
 * @param {number} height of the canvas, in px
 * @param {HTMLCanvasElement} canvas
 */
function drawImageToCoverCanvas(image, width, height, canvas) {
    canvas.width = width;
    canvas.height = height;
    const scale = Math.max(width / image.width, height / image.height);
    const scaledWidth = image.width * scale;
    const scaledHeight = image.height * scale;
    canvas
        .getContext("2d")
        .drawImage(
            image,
            (width - scaledWidth) / 2,
            (height - scaledHeight) / 2,
            scaledWidth,
            scaledHeight
        );
}

/** Replaces the background of a video stream with a blur or an image. */
export class BackgroundEffectManager {
    /** @type {ImageBitmap|undefined} image of `backgroundEffect`, once loaded */
    backgroundImage;
    backgroundImageLoadId = 0;
    canvas = document.createElement("canvas");
    canvasBackground = document.createElement("canvas");
    canvasMask = document.createElement("canvas");
    canvasStream;
    /** @type {ImageBitmap|undefined} image drawn on `canvasBackground` */
    drawnBackgroundImage;
    isVideoDataLoaded = false;
    rejectStreamPromise;
    resolveStreamPromise;
    selfieSegmentation = new window.SelfieSegmentation({
        locateFile: (file) =>
            `https://cdn.jsdelivr.net/npm/@mediapipe/selfie_segmentation@0.1/${file}`,
    });
    /**
     * Promise or undefined, based on the input stream, resolved when selfieSegmentation has started painting on the canvas,
     * resolves into a web.MediaStream that is the input stream with its background effect.
     */
    stream;
    video = document.createElement("video");
    worker;

    /**
     * @param {MediaStream} stream
     * @param {Object} options
     * @param {{ type: string, value: string }} options.backgroundEffect
     * @param {number} [options.edgeBlur] blur around the person, in px
     * @param {number} [options.modelSelection] model used by SelfieSegmentation
     * @param {boolean} [options.selfieMode] whether SelfieSegmentation flips the video
     */
    constructor(
        stream,
        { backgroundEffect, edgeBlur = 10, modelSelection = 1, selfieMode = false } = {}
    ) {
        this.edgeBlur = edgeBlur;
        this.backgroundEffect = backgroundEffect;
        this._loadBackgroundImage();
        this._onVideoPlay = this._onVideoPlay.bind(this);
        this.video.addEventListener("loadeddata", this._onVideoPlay);
        this.canvas.getContext("2d"); // canvas.captureStream() doesn't work on firefox before getContext() is called.
        this.canvasStream = this.canvas.captureStream();
        let rejectStreamPromise;
        let resolveStreamPromise;
        Object.assign(this, {
            stream: new Promise((resolve, reject) => {
                rejectStreamPromise = reject;
                resolveStreamPromise = resolve;
            }),
            rejectStreamPromise,
            resolveStreamPromise,
        });
        if (!("requestVideoFrameCallback" in HTMLVideoElement.prototype)) {
            try {
                this.worker = new Worker("/mail/static/src/discuss/call/common/tick_worker.js");
                this.worker.onmessage = (e) => this._handleWorkerMessage(e);
                this.worker.onerror = () => {
                    this._terminateWorker();
                    this._requestAnimationFrame();
                };
            } catch {
                this.worker = null;
            }
        }
        this.video.srcObject = stream;
        this.video.load();
        this.selfieSegmentation.setOptions({
            selfieMode,
            modelSelection,
        });
        this.selfieSegmentation.onResults((r) => this._onSelfieSegmentationResults(r));
        this.video.autoplay = true;
        Promise.resolve(this.video.play()).catch(() => {});
    }

    close() {
        this.video.removeEventListener("loadeddata", this._onVideoPlay);
        this.video.srcObject = null;
        this.isVideoDataLoaded = false;
        this.selfieSegmentation?.close();
        this.selfieSegmentation = null;
        this.backgroundImage?.close();
        this.backgroundImage = undefined;
        closeStream(this.canvasStream);
        this.canvasStream = null;
        this._terminateWorker();
        if (this.rejectStreamPromise) {
            this.rejectStreamPromise(
                new Error("The source stream was removed before the background effect started")
            );
        }
    }

    /**
     * Changes the background effect of the running stream.
     *
     * @param {{ type: string, value: string }} backgroundEffect
     */
    setBackgroundEffect(backgroundEffect) {
        if (
            backgroundEffect.type === this.backgroundEffect.type &&
            backgroundEffect.value === this.backgroundEffect.value
        ) {
            return;
        }
        this.backgroundEffect = backgroundEffect;
        this._loadBackgroundImage();
    }

    /**
     * @private
     * @param {MessageEvent} e
     */
    async _handleWorkerMessage(e) {
        if (e.data.command === "tick") {
            await this._onFrame();
            this.worker?.postMessage({ command: "tock" });
        }
    }

    /**
     * @private
     */
    _terminateWorker() {
        if (this.worker) {
            this.worker.postMessage({ command: "stop" });
            this.worker.terminate();
        }
        this.worker = null;
    }

    _drawWithCompositing(image, compositeOperation) {
        this.canvas.getContext("2d").globalCompositeOperation = compositeOperation;
        this.canvas.getContext("2d").drawImage(image, 0, 0);
    }

    /**
     * Loads the image of `backgroundEffect`, keeping the previous one drawn meanwhile. A failed
     * load leaves the background blurred.
     *
     * @private
     */
    async _loadBackgroundImage() {
        const loadId = ++this.backgroundImageLoadId;
        let image;
        try {
            image = await getBackgroundImage(this.backgroundEffect);
        } catch (error) {
            console.warn(error);
        }
        if (loadId !== this.backgroundImageLoadId || !this.selfieSegmentation) {
            image?.close();
            return;
        }
        this.backgroundImage?.close();
        this.backgroundImage = image;
    }

    /**
     * @private
     */
    _onVideoPlay() {
        this.isVideoDataLoaded = true;
        if (this.worker) {
            this.worker.postMessage({ command: "start", fps: FPS });
        } else if ("requestVideoFrameCallback" in HTMLVideoElement.prototype) {
            this._requestVideoFrameCallback();
        } else {
            this._requestAnimationFrame();
        }
    }

    /**
     * @private
     */
    async _onFrame() {
        if (!this.selfieSegmentation) {
            return;
        }
        if (!this.video) {
            return;
        }
        if (!this.isVideoDataLoaded) {
            return;
        }
        try {
            await this.selfieSegmentation.send({ image: this.video });
        } catch (error) {
            console.warn(error);
            this.rejectStreamPromise(new Error(_t("Background effect could not be loaded")));
            this.close();
        }
    }

    /**
     * @private
     */
    _onSelfieSegmentationResults(results) {
        const { height, width } = results.image;
        if (this.backgroundEffect.type === "local-image" && this.backgroundImage) {
            if (
                this.drawnBackgroundImage !== this.backgroundImage ||
                this.canvasBackground.width !== width ||
                this.canvasBackground.height !== height
            ) {
                drawImageToCoverCanvas(this.backgroundImage, width, height, this.canvasBackground);
                this.drawnBackgroundImage = this.backgroundImage;
            }
        } else {
            let backgroundBlur = 0;
            if (this.backgroundEffect.type === "blur") {
                backgroundBlur = BLUR_AMOUNTS[this.backgroundEffect.value];
            } else if (this.backgroundEffect.type === "local-image") {
                backgroundBlur = BLUR_AMOUNTS.hard; // image not loaded yet, or missing
            }
            drawAndBlurImageOnCanvas(results.image, backgroundBlur, this.canvasBackground);
        }
        this.canvas.width = width;
        this.canvas.height = height;
        drawAndBlurImageOnCanvas(results.segmentationMask, this.edgeBlur, this.canvasMask);
        this.canvas.getContext("2d").save();
        this.canvas
            .getContext("2d")
            .drawImage(results.image, 0, 0, this.canvas.width, this.canvas.height);
        this._drawWithCompositing(this.canvasMask, "destination-in");
        this._drawWithCompositing(this.canvasBackground, "destination-over");
        this.canvas.getContext("2d").restore();
        if (this.resolveStreamPromise) {
            this.resolveStreamPromise(this.canvasStream);
            this.resolveStreamPromise = null;
        }
    }

    /**
     * @private
     */
    _requestAnimationFrame() {
        if (!this.isVideoDataLoaded) {
            return;
        }
        window.requestAnimationFrame(async () => {
            await this._onFrame();
            if (!this.worker) {
                window.setTimeout(() => this._requestAnimationFrame(), Math.floor(1000 / FPS));
            }
        });
    }
    _requestVideoFrameCallback() {
        if (!this.isVideoDataLoaded) {
            return;
        }
        this.video.requestVideoFrameCallback(async () => {
            await this._onFrame();
            this._requestVideoFrameCallback();
        });
    }
}
