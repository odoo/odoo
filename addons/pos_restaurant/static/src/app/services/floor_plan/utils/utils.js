export const STATIC_IMG_BASE_URL = "/pos_restaurant/static/floor_plan";

export function getEventCoords(e) {
    if (e.touches && e.touches.length > 0) {
        return { clientX: e.touches[0].clientX, clientY: e.touches[0].clientY };
    }
    return { clientX: e.clientX, clientY: e.clientY };
}

export function setElementTransform(el, left = 0, top = 0, rotation = 0, scale = 1) {
    const translateX = left;
    const translateY = top;

    if (scale !== 1) {
        el.style.transform = `translate(${translateX}px,${translateY}px) rotate(${
            rotation || 0
        }deg) scale(${scale})`;
    } else {
        el.style.transform = `translate(${translateX}px,${translateY}px) rotate(${
            rotation || 0
        }deg)`;
    }
}

export function toRad(deg) {
    return (deg * Math.PI) / 180;
}
export function toDeg(rad) {
    return (rad * 180) / Math.PI;
}
export function normDeg(deg = 0) {
    return ((deg % 360) + 360) % 360;
}

export function removeNullishAndDefault(object, defaults = {}) {
    const result = {};
    for (const key in object) {
        const value = object[key];
        if (value !== null && value !== undefined && defaults[key] !== value) {
            result[key] = value;
        }
    }
    return result;
}

// Converts transparency (0 = opaque, 100 = fully transparent)
// to opacity (0 = transparent, 1 = opaque)
export function transparencyToOpacity(transparency = 0) {
    const t = Number(transparency);
    const clamped = Math.min(100, Math.max(0, t));
    return (100 - clamped) / 100;
}

// Converts opacity (0 = transparent, 1 = opaque)
// to transparency (0 = opaque, 100 = fully transparent)
export function opacityToTransparency(opacity = 1) {
    const o = Number(opacity);
    const clamped = Math.min(1, Math.max(0, o));
    return Math.round((1 - clamped) * 100);
}

export async function convertObjectUrlToDataUrl(objectUrl) {
    const response = await fetch(objectUrl);
    const blob = await response.blob();
    return await blobToDataUrl(blob);
}

export async function blobToDataUrl(blob) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onloadend = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(blob);
    });
}

export function loadImage(url) {
    return new Promise((resolve, reject) => {
        const img = new Image();

        img.onload = function () {
            const width = img.width;
            const height = img.height;
            resolve({ width, height, url });
        };

        img.onerror = function () {
            resolve(null);
        };

        img.src = url;
    });
}

export function applyDefaults(target, defaults) {
    for (const key in defaults) {
        if (target[key] == null) {
            // catches null AND undefined
            target[key] = defaults[key];
        }
    }
    return target;
}

const FLOOR_PLAN_MIN_SCALE = 0.5;
const MIN_TABLE_SIZE = 50;

export function computeFloorPlanView(size, container) {
    const { width, height, contentLeft, contentTop, smallestTableSize } = size;
    const fitsAsIs = width <= container.width && height <= container.height;
    if (fitsAsIs || !(container.width > 0 && container.height > 0)) {
        return { scale: 1, left: 0, top: 0 };
    }
    const fit = Math.min(
        container.width / (width - contentLeft),
        container.height / (height - contentTop)
    );
    const minScale = Math.max(
        FLOOR_PLAN_MIN_SCALE,
        smallestTableSize ? MIN_TABLE_SIZE / smallestTableSize : 0
    );
    const scale = Math.min(1, Math.max(minScale, fit));
    // On an axis that overflows, crop the margin, and split what's left of the screen evenly
    const shift = (contentStart, size, containerSize) => {
        if (Math.round(size * scale) <= containerSize) {
            return 0;
        }
        const free = containerSize - (size - contentStart) * scale;
        return Math.round(contentStart - Math.max(0, free) / 2 / scale);
    };
    return {
        scale,
        left: shift(contentLeft, width, container.width),
        top: shift(contentTop, height, container.height),
    };
}
