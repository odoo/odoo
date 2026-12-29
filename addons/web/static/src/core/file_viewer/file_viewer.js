import {
    Component,
    onPatched,
    onWillPatch,
    proxy,
    signal,
    t,
    toRaw,
    useEffect,
    useListener,
    useOnChange,
    useProps,
} from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { downloadFile } from "@web/core/network/download";
import { useAutofocus, useBackButton, useService } from "@web/core/utils/hooks";
import { clamp } from "@web/core/utils/numbers";
import { hidePDFJSButtons } from "@web/core/utils/pdfjs";

const IMAGE_BUFFER_PADDING = 20;

/**
 * @typedef {Object} File
 * @property {string} name
 * @property {string} downloadUrl
 * @property {string} [checksum]
 * @property {boolean} [isImage]
 * @property {boolean} [isPdf]
 * @property {boolean} [isVideo]
 * @property {boolean} [isText]
 * @property {string} [defaultSource]
 * @property {boolean} [isUrlYoutube]
 * @property {string} [mimetype]
 * @property {boolean} [isViewable]
 * @typedef {Object} Props
 * @property {File[] | import("@odoo/owl").Signal<File[]>} files
 * @property {number} startIndex
 * @property {function} close
 * @property {boolean} [modal]
 * @extends {Component<Props, Env>}
 */
export class FileViewer extends Component {
    static template = "web.FileViewer";
    static components = {};
    props = useProps({
        files: t.or([t.array(t.object()), t.signal(t.array(t.object()))]),
        startIndex: t.any(),
        close: t.any().optional(),
        modal: t.any().optional(true),
        onUnlink: t.function().optional(),
        canUnlink: t.function().optional(() => () => false),
    });

    autofocusRef = signal.ref();
    iframeViewerPdfRef = signal.ref();
    imageRef = signal.ref();
    imageToolbarRef = signal.ref();
    zoomerRef = signal.ref();

    setup() {
        useAutofocus({ ref: this.autofocusRef });
        // The root owns the keyboard shortcuts, but focus moves to the buttons
        // when they are clicked or tabbed to. If the focused button is removed
        // (e.g. the image toolbar when switching to a PDF), focus falls back to
        // the body and the shortcuts stop working: give it back to the root.
        // Only when the focus was in the viewer, not to steal it from elsewhere.
        let hadFocus = false;
        onWillPatch(() => {
            hadFocus = this.autofocusRef()?.contains(document.activeElement);
        });
        onPatched(() => {
            if (hadFocus && document.activeElement === document.body) {
                this.autofocusRef()?.focus();
            }
        });
        this.hasTouch = hasTouch();
        this.pressAppliesCounterDraft = false;

        this.isDragging = false;
        this.dragStartX = 0;
        this.dragStartY = 0;
        this.dragTouchIdentifier = null;
        this.initialPinchDistance = null;
        this.initialScale = 1;

        this.scrollZoomStep = 0.1;
        this.zoomStep = 0.5;
        this.minScale = 0.5;
        this.translate = {
            dx: 0,
            dy: 0,
            x: 0,
            y: 0,
        };

        this.state = proxy({
            index: this.props.startIndex,
            file: this.getFiles()[this.props.startIndex],
            imageLoaded: false,
            scale: 1,
            angle: 0,
            isIframeLoaded: false,
            /** @type {string | null} text typed in the counter, not yet applied */
            counterDraft: null,
        });
        this.ui = useService("ui");
        useEffect(() => {
            if (this.iframeViewerPdfRef()) {
                hidePDFJSButtons(this.iframeViewerPdfRef(), {
                    hideDownload: true,
                });
            }
        });
        useBackButton(() => this.close());
        // on touch devices the blur applies the typed position before the click: drop it first
        // when a button or anything outside the viewer is pressed, to act on the file shown
        useListener(
            window,
            "pointerdown",
            (ev) => {
                const path = ev.composedPath();
                const isInViewer = path.includes(this.autofocusRef());
                if (!isInViewer || path[0].closest("a, button")) {
                    this.discardCounterDraft();
                }
                this.pressAppliesCounterDraft = this.hasTouch && this.state.counterDraft !== null;
            },
            { capture: true }
        );
        if (typeof this.props.files === "function") {
            this.followedFiles = this.getFiles().map((file) => toRaw(file));
            useOnChange(
                () => [this.props.files()],
                (files) => this.onFilesChange(files),
                { initialRun: false }
            );
        }
    }

    /** @returns {File[]} */
    getFiles() {
        return typeof this.props.files === "function" ? this.props.files() : this.props.files;
    }

    /**
     * Called when the list given as a function changes. The shown file stays shown and its position
     * is updated. If it left the list, the viewer shows the copy that replaces it, or else the next
     * file still listed, or else the last one. It closes when no file is left.
     *
     * @param {File[]} files
     */
    onFilesChange(files) {
        if (files.length === 0) {
            this.close();
            return;
        }
        if (files.length === 1) {
            // the counter is hidden: don't show stale text if it comes back
            this.state.counterDraft = null;
        }
        const previousFiles = this.followedFiles;
        const rawFiles = files.map((file) => toRaw(file));
        this.followedFiles = rawFiles;
        const index = rawFiles.indexOf(toRaw(this.state.file));
        if (index !== -1) {
            this.state.index = index;
            return;
        }
        // in a list that groups copies, one that was not listed takes the place of the shown one
        const { checksum } = this.state.file;
        const newCopyIndex = files.findIndex(
            (file) => checksum && file.checksum === checksum && !previousFiles.includes(toRaw(file))
        );
        if (newCopyIndex !== -1) {
            this.activateFile(newCopyIndex);
            return;
        }
        const laterFiles = previousFiles.slice(this.state.index + 1);
        const nextFile = laterFiles.find((file) => rawFiles.includes(file));
        this.activateFile(nextFile ? rawFiles.indexOf(nextFile) : files.length - 1);
    }

    onImageLoaded() {
        this.state.imageLoaded = true;
    }

    onIframeLoaded(ev) {
        requestAnimationFrame(() => {
            this.state.isIframeLoaded = true;
        });
    }

    close() {
        this.props.close && this.props.close();
    }

    onClickBackdrop() {
        // a tap that applies the typed position keeps the viewer open
        if (!this.pressAppliesCounterDraft) {
            this.close();
        }
    }

    next() {
        const last = this.getFiles().length - 1;
        this.activateFile(this.state.index === last ? 0 : this.state.index + 1);
    }

    previous() {
        const last = this.getFiles().length - 1;
        this.activateFile(this.state.index === 0 ? last : this.state.index - 1);
    }

    activateFile(index) {
        this.state.index = index;
        this.state.file = this.getFiles()[index];
    }

    getCounterDigits() {
        return String(this.getFiles().length).length;
    }

    getCounterValue() {
        return this.state.counterDraft ?? String(this.state.index + 1);
    }

    jumpToCounterDraft() {
        if (this.state.counterDraft === null) {
            return;
        }
        const position = Number(this.state.counterDraft.trim());
        this.state.counterDraft = null;
        const fileCount = this.getFiles().length;
        if (Number.isInteger(position) && position >= 1 && position <= fileCount) {
            this.activateFile(position - 1);
        }
    }

    discardCounterDraft() {
        this.state.counterDraft = null;
    }

    onCounterBlur() {
        // touch keypads have no Enter key: leaving the counter is how a position is applied
        if (this.hasTouch) {
            this.jumpToCounterDraft();
        } else {
            this.discardCounterDraft();
        }
    }

    /** @param {KeyboardEvent} ev */
    onCounterKeydown(ev) {
        if (ev.key === "Tab") {
            // applied before the blur, which discards what is typed
            this.jumpToCounterDraft();
            return;
        }
        if (ev.key === "Enter") {
            this.jumpToCounterDraft();
        } else if (ev.key === "Escape") {
            this.discardCounterDraft();
        } else {
            return;
        }
        this.autofocusRef().focus();
    }

    onKeydown(ev) {
        switch (ev.key) {
            case "ArrowRight":
                this.next();
                break;
            case "ArrowLeft":
                this.previous();
                break;
            case "Escape":
                this.close();
                break;
            case "q":
                this.close();
                break;
        }
        if (this.state.file.isImage) {
            switch (ev.key) {
                case "r":
                    this.rotate();
                    break;
                case "+":
                    this.zoomIn();
                    break;
                case "-":
                    this.zoomOut();
                    break;
                case "0":
                    this.resetZoom();
                    break;
            }
        }
    }

    /**
     * @param {Event} ev
     */
    onWheelImage(ev) {
        if (ev.deltaY > 0) {
            this.zoomOut({ scroll: true });
        } else {
            this.zoomIn({ scroll: true });
        }
    }

    startImageDrag({ clientX, clientY }) {
        this.dragStartX = clientX;
        this.dragStartY = clientY;
    }

    updateImageDrag({ clientX, clientY }) {
        this.translate.dx = clientX - this.dragStartX;
        this.translate.dy = clientY - this.dragStartY;
        this.updateZoomerStyle();
    }

    endImageDrag() {
        this.translate.x += this.translate.dx;
        this.translate.y += this.translate.dy;
        this.translate.dx = 0;
        this.translate.dy = 0;
        this.updateZoomerStyle();
    }

    /** @param {DragEvent} ev */
    onMouseDownImage(ev) {
        if (this.isDragging) {
            return;
        }
        if (ev.button !== 0) {
            return;
        }
        this.isDragging = true;
        this.startImageDrag(ev);
    }

    /** @param {DragEvent} ev */
    onMouseMoveImage(ev) {
        if (!this.isDragging) {
            return;
        }
        this.updateImageDrag(ev);
    }

    onMouseUpImage() {
        if (!this.isDragging) {
            return;
        }
        this.endImageDrag();
        this.isDragging = false;
    }

    /** @param {TouchEvent} ev */
    onTouchStartImage(ev) {
        if (ev.touches.length === 1) {
            if (this.dragTouchIdentifier !== null) {
                return;
            }
            this.dragTouchIdentifier = ev.touches[0].identifier;
            this.startImageDrag(ev.touches[0]);
        } else if (ev.touches.length === 2) {
            this.initialPinchDistance = Math.hypot(
                ev.touches[0].clientX - ev.touches[1].clientX,
                ev.touches[0].clientY - ev.touches[1].clientY
            );
            this.initialScale = this.state.scale;
        }
    }

    /** @param {TouchEvent} ev */
    onTouchMoveImage(ev) {
        if (!this.state.file.isImage) {
            return;
        }
        if (ev.touches.length === 1) {
            if (ev.touches[0].identifier !== this.dragTouchIdentifier) {
                return;
            }
            this.updateImageDrag(ev.touches[0]);
        } else if (ev.touches.length === 2 && this.initialPinchDistance !== null) {
            const currentPinchDistance = Math.hypot(
                ev.touches[0].clientX - ev.touches[1].clientX,
                ev.touches[0].clientY - ev.touches[1].clientY
            );
            const scaleFactor = currentPinchDistance / this.initialPinchDistance;
            this.state.scale = Math.max(this.minScale, this.initialScale * scaleFactor);
            this.updateZoomerStyle();
        }
    }

    /** @param {TouchEvent} ev */
    onTouchEndImage(ev) {
        if (ev.touches.length < 2) {
            this.initialPinchDistance = null;
        }
        if (this.dragTouchIdentifier === null) {
            return;
        }
        for (let index = 0; index < ev.touches.length; index++) {
            if (ev.touches[index].identifier === this.dragTouchIdentifier) {
                return;
            }
        }
        this.endImageDrag();
        this.dragTouchIdentifier = null;
    }

    resetZoom() {
        this.state.scale = 1;
        this.updateZoomerStyle();
    }

    rotate() {
        this.state.angle += 90;
        this.updateZoomerStyle();
    }

    /**
     * @param {{ scroll?: boolean }}
     */
    zoomIn({ scroll = false } = {}) {
        this.state.scale = this.state.scale + (scroll ? this.scrollZoomStep : this.zoomStep);
        this.updateZoomerStyle();
    }

    /**
     * @param {{ scroll?: boolean }}
     */
    zoomOut({ scroll = false } = {}) {
        if (this.state.scale === this.minScale) {
            return;
        }
        const unflooredAdaptedScale =
            this.state.scale - (scroll ? this.scrollZoomStep : this.zoomStep);
        this.state.scale = Math.max(this.minScale, unflooredAdaptedScale);
        this.updateZoomerStyle();
    }

    updateZoomerStyle() {
        const isImageRotated = this.state.angle % 180 !== 0;
        const { offsetWidth, offsetHeight } = this.imageRef();
        const imageWidth = (isImageRotated ? offsetHeight : offsetWidth) * this.state.scale;
        const imageHeight = (isImageRotated ? offsetWidth : offsetHeight) * this.state.scale;
        const diffX = imageWidth - this.zoomerRef().offsetWidth + IMAGE_BUFFER_PADDING;
        const diffY =
            imageHeight -
            this.zoomerRef().offsetHeight +
            2 * this.imageToolbarRef().clientHeight +
            IMAGE_BUFFER_PADDING;
        let tx = diffX > 0 ? this.translate.x + this.translate.dx : 0;
        let ty = diffY > 0 ? this.translate.y + this.translate.dy : 0;
        if (diffX > 0) {
            const limitX = diffX / 2;
            tx = clamp(tx, -limitX, limitX);
            this.translate.dx = tx - this.translate.x;
        }
        if (diffY > 0) {
            const limitY = diffY / 2;
            ty = clamp(ty, -limitY, limitY);
            this.translate.dy = ty - this.translate.y;
        }
        if (tx === 0) {
            this.translate.x = 0;
        }
        if (ty === 0) {
            this.translate.y = 0;
        }
        this.zoomerRef().style = "transform: " + `translate(${tx}px, ${ty}px)`;
    }

    get canUnlink() {
        return this.props.onUnlink && this.props.canUnlink(this.state.file);
    }

    get imageStyle() {
        let style =
            "transform: " +
            `scale3d(${this.state.scale}, ${this.state.scale}, 1) ` +
            `rotate(${this.state.angle}deg);`;

        if (this.state.angle % 180 !== 0) {
            style += `max-height: ${window.innerWidth}px; max-width: ${window.innerHeight}px;`;
        } else {
            style += "max-height: 100%; max-width: 100%;";
        }
        style += `background: repeating-conic-gradient(#ccc 0deg 90deg, #fff 90deg 180deg) 50% / 20px 20px;`;
        return style;
    }

    async onClickUnlink() {
        if (await this.props.onUnlink(this.state.file)) {
            this.close();
        }
    }

    onClickPrint() {
        const printWindow = window.open();
        const image = printWindow.document.createElement("img");
        image.setAttribute("onload", "window.print(); setTimeout(window.close, 10)");
        image.setAttribute("onerror", "window.print(); setTimeout(window.close, 10)");
        image.src = this.state.file.defaultSource;
        printWindow.document.body.appendChild(image);
    }

    onClickDownload() {
        downloadFile(this.state.file.downloadUrl);
    }
}
