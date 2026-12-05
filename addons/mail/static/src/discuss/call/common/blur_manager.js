import { closeStream } from "@mail/utils/common/misc";

import { _t } from "@web/core/l10n/translation";

const FPS = 30; // Frames per second for the blurred background stream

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
 * Draws the image on a canvas of the given size, scaled to cover it entirely while keeping its
 * aspect ratio (the overflowing part is cropped, centered).
 */
function drawImageCoveringCanvas(image, width, height, canvas) {
    canvas.width = width;
    canvas.height = height;
    const scale = Math.max(width / image.naturalWidth, height / image.naturalHeight);
    const drawWidth = image.naturalWidth * scale;
    const drawHeight = image.naturalHeight * scale;
    const x = (width - drawWidth) / 2;
    const y = (height - drawHeight) / 2;
    canvas.getContext("2d").drawImage(image, x, y, drawWidth, drawHeight);
}

export class BlurManager {
    canvas = document.createElement("canvas");
    /**
     * Image drawn behind the person instead of the blurred background, or null to blur.
     *
     * @type {HTMLImageElement|null}
     */
    backgroundImageElement = null;
    canvasBlur = document.createElement("canvas");
    canvasMask = document.createElement("canvas");
    canvasStream;
    isVideoDataLoaded = false;
    rejectStreamPromise;
    resolveStreamPromise;
    selfieSegmentation = new window.SelfieSegmentation({
        locateFile: (file) =>
            `https://cdn.jsdelivr.net/npm/@mediapipe/selfie_segmentation@0.1/${file}`,
    });
    /**
     * Promise or undefined, based on the input stream, resolved when selfieSegmentation has started painting on the canvas,
     * resolves into a web.MediaStream that is the blurred version of the input stream.
     */
    stream;
    video = document.createElement("video");
    worker;

    constructor(
        stream,
        {
            backgroundBlur = 10,
            backgroundImage = "",
            edgeBlur = 10,
            modelSelection = 1,
            selfieMode = false,
        } = {}
    ) {
        this.edgeBlur = edgeBlur;
        this.backgroundBlur = backgroundBlur;
        this.backgroundImage = backgroundImage;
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

    /**
     * Source (URL or data URL) of the image replacing the background. Falsy to blur the
     * background instead. The blur is kept until the image is loaded.
     *
     * @param {string} src
     */
    set backgroundImage(src) {
        this._backgroundImageSrc = src;
        this.backgroundImageElement = null;
        if (!src) {
            return;
        }
        const image = new Image();
        image.src = src;
        image
            .decode()
            .then(() => {
                if (this._backgroundImageSrc === src) {
                    this.backgroundImageElement = image;
                }
            })
            .catch(() => {});
    }

    get backgroundImage() {
        return this._backgroundImageSrc;
    }

    close() {
        this.video.removeEventListener("loadeddata", this._onVideoPlay);
        this.video.srcObject = null;
        this.isVideoDataLoaded = false;
        this.selfieSegmentation?.close();
        this.selfieSegmentation = null;
        closeStream(this.canvasStream);
        this.canvasStream = null;
        this._terminateWorker();
        if (this.rejectStreamPromise) {
            this.rejectStreamPromise(
                new Error("The source stream was removed before the beginning of the blur process")
            );
        }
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
            this.rejectStreamPromise(new Error(_t("Background blur could not be loaded")));
            this.close();
        }
    }

    /**
     * @private
     */
    _onSelfieSegmentationResults(results) {
        if (this.backgroundImageElement) {
            drawImageCoveringCanvas(
                this.backgroundImageElement,
                results.image.width,
                results.image.height,
                this.canvasBlur
            );
        } else {
            drawAndBlurImageOnCanvas(results.image, this.backgroundBlur, this.canvasBlur);
        }
        this.canvas.width = this.canvasBlur.width;
        this.canvas.height = this.canvasBlur.height;
        drawAndBlurImageOnCanvas(results.segmentationMask, this.edgeBlur, this.canvasMask);
        this.canvas.getContext("2d").save();
        this.canvas
            .getContext("2d")
            .drawImage(results.image, 0, 0, this.canvas.width, this.canvas.height);
        this._drawWithCompositing(this.canvasMask, "destination-in");
        this._drawWithCompositing(this.canvasBlur, "destination-over");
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
