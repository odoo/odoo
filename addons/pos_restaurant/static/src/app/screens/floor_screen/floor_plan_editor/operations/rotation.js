import {
    getEventCoords,
    normDeg,
    setElementTransform,
    toDeg,
    toRad,
} from "@pos_restaurant/app/services/floor_plan/utils/utils";
import { calculateBoundsFromTransform } from "@pos_restaurant/app/services/floor_plan/utils/bounds_calculator";

const SNAP_ANGLE = 45;
const SNAP_THRESHOLD = 5; // threshold to snap to the nearest 45-degree angle

export function rotateElementGeometry(floorElement, pivotX, pivotY, deg) {
    const { left, top, width, height, rotation, isLine } = floorElement;
    const rad = toRad(deg);
    const anchorX = isLine ? left : left + width / 2;
    const anchorY = top + height / 2;
    const dx = anchorX - pivotX;
    const dy = anchorY - pivotY;
    const newAnchorX = pivotX + dx * Math.cos(rad) - dy * Math.sin(rad);
    const newAnchorY = pivotY + dx * Math.sin(rad) + dy * Math.cos(rad);
    return {
        left: Math.round(isLine ? newAnchorX : newAnchorX - width / 2),
        top: Math.round(newAnchorY - height / 2),
        rotation: Math.round(normDeg((rotation || 0) + deg)),
    };
}

export class RotationOperation {
    constructor({ el, floorElement, elements, selectionGroup, event, canvasEl, handles }) {
        this.box = selectionGroup || floorElement;
        this.items = elements || [{ el, floorElement }];
        this.handles = handles;

        const { centerX, centerY } = calculateBoundsFromTransform(this.box);
        this.pivotX = centerX;
        this.pivotY = centerY;
        const canvasRect = canvasEl.getBoundingClientRect();
        this.clientPivotX = canvasRect.left + centerX;
        this.clientPivotY = canvasRect.top + centerY;

        this.startRotation = this.box.rotation || 0;
        this.startAngle = this.getMouseAngle(event);
        this.deg = 0;
        this.rafId = null;

        handles.startAction("rotate");
    }

    getMouseAngle(event) {
        const { clientX, clientY } = getEventCoords(event);
        return toDeg(Math.atan2(clientY - this.clientPivotY, clientX - this.clientPivotX));
    }

    isStarted() {
        return true;
    }

    onMove(event) {
        const rotation = this.startRotation + this.getMouseAngle(event) - this.startAngle;
        this.deg = snapAngle(rotation) - this.startRotation;
        this.rafId ??= requestAnimationFrame(() => {
            this.rafId = null;
            this.applyAngle(this.deg);
        });
    }

    applyAngle(deg) {
        for (const { el, floorElement } of this.items) {
            const geo = rotateElementGeometry(floorElement, this.pivotX, this.pivotY, deg);
            setElementTransform(el, geo.left, geo.top, geo.rotation, floorElement.scale);
        }
        this.handles.follow(rotateElementGeometry(this.box, this.pivotX, this.pivotY, deg));
    }

    stop() {
        cancelAnimationFrame(this.rafId);
        this.handles.endAction();
        if (!normDeg(this.deg)) {
            return false;
        }
        return {
            updates: this.items.map(({ floorElement }) => ({
                uuid: floorElement.uuid,
                data: rotateElementGeometry(floorElement, this.pivotX, this.pivotY, this.deg),
            })),
        };
    }
}

function snapAngle(degrees) {
    const normalized = normDeg(degrees);
    const nearestSnapAngle = Math.round(normalized / SNAP_ANGLE) * SNAP_ANGLE;
    const distance = Math.abs(normalized - nearestSnapAngle);
    if (distance <= SNAP_THRESHOLD) {
        return nearestSnapAngle;
    }

    return normalized;
}
