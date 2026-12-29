import { defineMailModels, start } from "@mail/../tests/mail_test_helpers";
import { EmailImageError } from "@mail/editor/plugins/email_image_format_plugin";

import { describe, expect, test, waitFor } from "@odoo/hoot";

describe.current.tags("desktop");
defineMailModels();

test("rejected EmailImageError shows the image processing notification", async () => {
    await start();
    expect.errors(1);
    Promise.reject(new EmailImageError("conversion failed"));
    await waitFor(
        ".o_notification:has(.o_notification_bar.bg-danger):text('Some images could not be processed. Try saving again or re-upload them.')"
    );
    expect.verifyErrors(["EmailImageError: conversion failed"]);
});
