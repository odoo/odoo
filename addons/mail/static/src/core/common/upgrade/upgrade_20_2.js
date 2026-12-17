import { addUpgrade } from "@mail/core/common/upgrade/upgrade_helpers";

/** @typedef {import("@mail/core/common/upgrade/upgrade_helpers").UpgradeFnParam} UpgradeFnParam */
/** @typedef {import("@mail/core/common/upgrade/upgrade_helpers").UpgradeFnReturn} UpgradeFnReturn */

export const upgrade_20_2 = {
    /**
     * @param {string} key
     * @param {((param: UpgradeFnParam) => UpgradeFnReturn)|UpgradeFnReturn} upgrade
     * @returns {UpgradeFnReturn}
     */
    add(key, upgrade) {
        return addUpgrade({ key, version: "20.2.0", upgrade });
    },
    /**
     * Copy from parseRawValue at the time, so that these 20.2 scripts never change.
     *
     * @param {string|null} rawValue
     */
    parseRawValue(rawValue) {
        try {
            return JSON.parse(rawValue);
        } catch {
            return undefined;
        }
    },
};

upgrade_20_2.add("Settings:useBlur", ({ value }) => {
    const useBlur = upgrade_20_2.parseRawValue(value)?.value;
    const backgroundBlurAmount =
        upgrade_20_2.parseRawValue(localStorage.getItem("Settings:backgroundBlurAmount"))?.value ??
        10;
    localStorage.removeItem("Settings:backgroundBlurAmount");
    let backgroundEffect = { type: "none", value: "" };
    if (useBlur && backgroundBlurAmount > 0) {
        backgroundEffect = { type: "blur", value: backgroundBlurAmount > 15 ? "hard" : "soft" };
    }
    return { key: "Settings:backgroundEffect", value: backgroundEffect };
});
