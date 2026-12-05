import { describe, expect, runAllTimers, test } from "@odoo/hoot";
import { Component, xml } from "@odoo/owl";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { SlideUploadCategory } from "@website_slides/js/public/components/slide_upload_dialog/slide_upload_category";
import { defineWebsiteSlidesModels } from "@website_slides/../tests/website_slides_test_helpers";

describe.current.tags("desktop");
defineWebsiteSlidesModels();

class Parent extends Component {
    static components = { SlideUploadCategory };
    static props = ["*"];
    static template = xml`
        <div id="o_w_slide_upload_btns"/>
        <SlideUploadCategory
            channelId="1"
            slideCategory="'article'"
            canPublish="true"
            canUpload="true"
            upload="() => {}"
        >
            <t t-set-slot="tutorial"/>
        </SlideUploadCategory>
    `;
}

onRpc("/slides/category/search_read", () => ({ read_results: [] }));
onRpc("/slides/tag/search_read", () => ({ read_results: [{ id: 1, name: "Practice" }] }));

test("create a new tag from the upload dialog", async () => {
    await mountWithCleanup(Parent);
    await contains(".o_w_slide_upload_tags input").edit("Newtag", { confirm: false });
    await runAllTimers();
    await contains(".o_w_slide_upload_create_tag").click();
    expect(".o_w_slide_upload_tags .o_tag_badge_text").toHaveText("Newtag");
});
