import { defineMailModels, start } from "@mail/../tests/mail_test_helpers";
import { toRawValue } from "@mail/utils/common/local_storage";

import { describe, expect, test } from "@odoo/hoot";

import { getService } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("background blur becomes the matching background effect", async () => {
    localStorage.setItem("discuss.upgrade.version", toRawValue("saas~20.1"));
    localStorage.setItem("Settings:useBlur", toRawValue(true));
    localStorage.setItem("Settings:backgroundBlurAmount", toRawValue(18));
    await start();
    expect(localStorage.getItem("Settings:useBlur")).toBe(null);
    expect(localStorage.getItem("Settings:backgroundBlurAmount")).toBe(null);
    expect(getService("mail.store").settings.backgroundEffect).toEqual({
        type: "blur",
        value: "hard",
    });
});
