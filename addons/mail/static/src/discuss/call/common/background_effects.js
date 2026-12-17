import { NO_BACKGROUND_EFFECT } from "@mail/core/common/settings_model";
import { StorePlugin } from "@mail/core/common/store_plugin";

import {
    Component,
    computed,
    onWillDestroy,
    onWillStart,
    proxy,
    signal,
    usePlugin,
} from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { resizeBlobImg } from "@web/core/utils/files";
import { IndexedDB } from "@web/core/utils/indexed_db";

const IMAGE_TABLE = "call_background_images";
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_IMAGE_COUNT = 8;

/**
 * @typedef {Object} BackgroundEffectTile
 * @property {string} id unique id
 * @property {string} label
 * @property {"none"|"blur"|"local-image"} type type of effect to be applied
 * @property {string} value
 * @property {string} [disabledTitle] string describing why the effect cannot be used here.
 * @property {string} [icon] tile icon
 * @property {string} [url] tile's image url for image type effect
 */

/**
 * Decodes the image of an image background effect.
 *
 * @param {{ type: string, value: string }} effect
 * @returns {Promise<ImageBitmap|undefined>} undefined when the effect has no image. Rejects when
 *   the image is missing or cannot be decoded.
 */
export async function getBackgroundImage({ type, value }) {
    if (type !== "local-image") {
        return;
    }
    const blob = await new IndexedDB("mail").read(IMAGE_TABLE, value);
    if (!blob) {
        throw new Error(`Background image "${value}" not found`);
    }
    return createImageBitmap(blob);
}

/**
 * @param {string} key of the image in IndexedDB
 * @param {Blob} blob the image
 * @returns {BackgroundEffectTile}
 */
function localImageEffect(key, blob) {
    return {
        id: key,
        label: _t("Image"),
        type: "local-image",
        url: URL.createObjectURL(blob),
        value: key,
    };
}

export class BackgroundEffects extends Component {
    static template = "discuss.BackgroundEffects";

    db = new IndexedDB("mail");
    fileInputRef = signal.ref();
    IMAGE_TYPES = IMAGE_TYPES;

    setup() {
        this.notification = usePlugin(NotificationPlugin);
        this.store = usePlugin(StorePlugin);
        const disabledTitle = this.store.settings.hasCanvasFilterSupport
            ? undefined
            : _t("Blur is not supported in this browser");
        this.state = proxy({
            /** @type {BackgroundEffectTile[]} */
            effects: [
                { icon: "block", id: "none", label: _t("None"), ...NO_BACKGROUND_EFFECT },
                {
                    disabledTitle,
                    icon: "grain",
                    id: "blur-soft",
                    label: _t("Soft blur"),
                    type: "blur",
                    value: "soft",
                },
                {
                    disabledTitle,
                    icon: "grain",
                    id: "blur-hard",
                    label: _t("Hard blur"),
                    type: "blur",
                    value: "hard",
                },
            ],
            hasImageStorage: true,
            isUploading: false,
        });
        this.hasReachedImageLimit = computed(
            () =>
                this.state.effects.filter(({ type }) => type === "local-image").length >=
                MAX_IMAGE_COUNT
        );
        this.canUploadImage = computed(
            () =>
                this.state.hasImageStorage &&
                !this.state.isUploading &&
                !this.hasReachedImageLimit()
        );
        /** Effect matching `store.settings.backgroundEffect`, None when there is no match. */
        this.selectedEffect = computed(
            () =>
                this.state.effects.find(
                    ({ type, value }) =>
                        type === this.store.settings.backgroundEffect.type &&
                        value === this.store.settings.backgroundEffect.value
                ) ?? this.state.effects[0]
        );
        this.uploadTitle = computed(() => {
            if (!this.state.hasImageStorage) {
                return _t("Images cannot be saved in this browser");
            }
            return this.hasReachedImageLimit()
                ? _t("Remove an image to add a new one")
                : _t("Upload an image");
        });
        onWillStart(async () => {
            await this.loadBackgroundImages();
            // the selected image no longer exists
            if (
                this.store.settings.backgroundEffect.type === "local-image" &&
                this.selectedEffect() === this.state.effects[0]
            ) {
                this.selectEffect(this.state.effects[0]);
            }
        });
        onWillDestroy(() => {
            for (const { url } of this.state.effects) {
                if (url) {
                    URL.revokeObjectURL(url);
                }
            }
        });
    }

    /** Adds an effect for each image uploaded earlier. */
    async loadBackgroundImages() {
        const entries = await this.db.getAllEntries(IMAGE_TABLE).catch(() => undefined);
        if (!entries) {
            this.state.hasImageStorage = false;
            return;
        }
        this.state.effects.push(...entries.map(({ key, value }) => localImageEffect(key, value)));
    }

    /** @param {Event & { target: HTMLInputElement }} ev */
    async onChangeFile(ev) {
        const [file] = ev.target.files;
        ev.target.value = "";
        if (file) {
            await this.uploadBackgroundImage(file);
        }
    }

    /** @param {Event & { target: HTMLInputElement }} ev */
    onInputEdgeBlurAmount(ev) {
        this.store.settings.edgeBlurAmount = Number(ev.target.value);
    }

    /**
     * Deletes the uploaded image of the given effect, and falls back to None when it was selected.
     *
     * @param {BackgroundEffectTile} effect
     */
    async removeBackgroundImage(effect) {
        const index = this.state.effects.indexOf(effect);
        if (index === -1) {
            return;
        }
        if (effect === this.selectedEffect()) {
            this.selectEffect(this.state.effects[0]);
        }
        this.state.effects.splice(index, 1);
        URL.revokeObjectURL(effect.url);
        await this.db.delete(IMAGE_TABLE, effect.value);
    }

    /**
     * Saves the effect as the user's choice.
     *
     * @param {{ type: string, value: string }} effect
     */
    selectEffect({ type, value }) {
        if (
            this.store.settings.backgroundEffect.type !== type ||
            this.store.settings.backgroundEffect.value !== value
        ) {
            this.store.settings.backgroundEffect =
                type === "none" ? NO_BACKGROUND_EFFECT : { type, value };
        }
    }

    /**
     * Stores a shrunk copy of the uploaded image as a local image effect, then selects it.
     *
     * @param {File} file
     */
    async uploadBackgroundImage(file) {
        if (!IMAGE_TYPES.includes(file.type)) {
            this.notification.add(_t("Only JPG, PNG and WebP images are supported"), {
                type: "warning",
            });
            return;
        }
        if (!this.canUploadImage()) {
            return;
        }
        const key = String(Date.now());
        let image;
        this.state.isUploading = true;
        try {
            const bitmap = await createImageBitmap(file);
            const { height, width } = bitmap;
            bitmap.close();
            // the shorter side covers the longer side of the camera's frame
            const scale = Math.min(
                1,
                this.store.settings.cameraConstraints.width / Math.min(height, width)
            );
            image = await resizeBlobImg(file, {
                height: height * scale,
                quality: 0.75,
                type: "image/jpeg",
                width: width * scale,
            });
            if (!image) {
                this.notification.add(_t("The image could not be saved"), { type: "danger" });
                return;
            }
            await this.db.write(IMAGE_TABLE, key, image);
        } catch {
            this.notification.add(_t("The image could not be saved"), { type: "danger" });
            return;
        } finally {
            this.state.isUploading = false;
        }
        this.state.effects.push(localImageEffect(key, image));
        this.selectEffect({ type: "local-image", value: key });
    }
}
