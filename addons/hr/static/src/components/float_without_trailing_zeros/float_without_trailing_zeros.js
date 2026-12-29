import { registry } from "@web/core/registry";
import { floatField, FloatField } from "@web/views/fields/float/float_field";

const fieldRegistry = registry.category("fields");

export class FloatWithoutTrailingZeros extends FloatField {
    getFormatOptions() {
        return { ...super.getFormatOptions(), trailingZeros: false };
    }
}

export const floatWithoutTrailingZeros = { ...floatField, component: FloatWithoutTrailingZeros };

fieldRegistry.add("float_without_trailing_zeros", floatWithoutTrailingZeros);
