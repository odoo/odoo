import { registry } from "@web/core/registry";
import { getDataURLFromFile } from "@web/core/utils/urls";
import {
    changeImage,
    clickOnEditAndWaitEditMode,
    clickOnSave,
    clickToolbarButton,
    waitForEditMode,
} from "@website/js/tours/tour_utils";

const testPngImage =
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAACXBIWXMAAC4jAAAuIwF4pT92AAAAD0lEQVQIHQEEAPv/AIdaewLIAV0IjhGPAAAAAElFTkSuQmCC";
const testPdf =
    "JVBERi0xLjEKJWPDtsO2bW1lbnQKMSAwIG9iago8PC9UeXBlIC9DYXRhbG9nCi9QYWdlcyAyIDAgUgo+PgplbmRvYmoKMiAwIG9iago8PC9UeXBlIC9QYWdlcwovS2lkcyBbMyAwIFJdCi9Db3VudCAxCi9NZWRpYUJveCBbMCAwIDIxMCAyOTddCj4+CmVuZG9iagozIDAgb2JqCjw8L1R5cGUgL1BhZ2UKL1BhcmVudCAyIDAgUgovUmVzb3VyY2VzCjw8L0ZvbnQKPDwvRjEKPDwvVHlwZSAvRm9udAovU3VidHlwZSAvVHlwZTEKL0Jhc2VGb250IC9UaW1lcy1Sb21hbgo+Pgo+Pgo+PgovQ29udGVudHMgNCAwIFIKPj4KZW5kb2JqCjQgMCBvYmoKPDwvTGVuZ3RoIDQ4Pj4Kc3RyZWFtCkJUCi9GMSA0OCBUZgo1MCAxMzAgVGQKKFRFU1QpIFRqCkVUCmVuZHN0cmVhbQplbmRvYmoKeHJlZgowIDUKMDAwMDAwMDAwMCA2NTUzNSBmCjAwMDAwMDAwMjEgMDAwMDAgbgowMDAwMDAwMDY5IDAwMDAwIG4KMDAwMDAwMDE0OSAwMDAwMCBuCjAwMDAwMDAyOTggMDAwMDAgbgp0cmFpbGVyCjw8L1Jvb3QgMSAwIFIKL1NpemUgNQo+PgpzdGFydHhyZWYKMzgxCiUlRU9G";

const createFileFromBase64 = async (name, type, content) => {
    const blob = await (await fetch(`data:${type};base64,${content}`)).blob();
    return new File([blob], name, { type });
};

const compareBase64Content = async (url, name, type, expectedContent) => {
    const blob = await (await fetch(url)).blob();
    const file = new File([blob], name, { type: type });
    const actualContent = await getDataURLFromFile(file).then(
        (dataURL) => dataURL.split(",", 2)[1]
    );
    return expectedContent === actualContent;
};

async function checkChatterNotBooted({ anchor }) {
    const iframeWindow = anchor.ownerDocument.defaultView;
    // Let a rendering frame pass, so that the layout observers ran.
    await new Promise((resolve) =>
        iframeWindow.requestAnimationFrame(() => iframeWindow.setTimeout(resolve))
    );
    const { assets } = iframeWindow.odoo.loader.modules.get("@web/core/assets");
    if (assets.globalCache.has("portal.assets_chatter")) {
        throw new Error("portal.assets_chatter should not have been loaded");
    }
}

/**
 * Global use case:
 * a user (website publisher) highlights the text of a lesson, and edits it
    from its fullscreen view;
 * they create a course;
 * they update it;
 * they create some lessons in it;
 * they publish it;
 */
registry.category("web_tour.tours").add("course_publisher_standard", {
    steps: () => [
        {
            trigger: ':iframe a:contains("Basics of Gardening - Test")',
            run: "click",
        },
        {
            trigger: ':iframe a:contains("Article test")',
            run: "click",
        },
        {
            content: "The chatter of the inactive discuss tab must not boot on its own",
            trigger: ":iframe body[is-ready=true] #discuss .o_portal_chatter:hidden",
            run: checkChatterNotBooted,
        },
        ...clickOnEditAndWaitEditMode(),
        {
            content: "Reveal the discuss tab in edit mode",
            trigger: ":iframe a[href='#discuss']",
            run: "click",
        },
        {
            content: "The chatter must not boot in edit mode, even once revealed",
            trigger: ":iframe #discuss.active.show .o_portal_chatter:not(:visible)",
            run: checkChatterNotBooted,
        },
        {
            content: "Go back to the lesson tab",
            trigger: ":iframe a[href='#about']",
            run: "click",
        },
        ...clickToolbarButton("lesson text", ".s_text_block > p", "Apply highlight", true),
        {
            content: "Click on the first highlight effect proposed to activate it",
            trigger: "span.o_text_highlight",
            run: "click",
        },
        {
            content: "Check that the highlight was applied",
            trigger: ":iframe .o_wslides_lesson_content_type p span.o_text_highlight > svg",
        },
        {
            content: "Check that the highlight was applied",
            trigger:
                ":iframe .o_wslides_lesson_content_type p span.o_text_highlight > svg.o_text_highlight_svg",
        },
        ...clickOnSave(),
        {
            content: "Reveal the discuss tab",
            trigger: ":iframe a[href='#discuss']",
            run: "click",
        },
        {
            content:
                "Revealing the tab must boot the chatter that stayed dormant until now, so " +
                "that deferring the boot never costs the user the chatter itself",
            trigger: ":iframe #chatterRoot:shadow .o-mail-Chatter",
        },
        {
            content: "Click on the fullscreen button",
            trigger: ':iframe #wrapwrap a[aria-label="Fullscreen"]',
            run: "click",
        },
        {
            content: "Wait for fullscreen",
            trigger: ':iframe #wrapwrap a[title="Exit Fullscreen"]',
        },
        {
            content: "Check that the highlight was applied in fullscreen",
            trigger:
                ":iframe .o_wslides_fs_content p span.o_text_highlight > svg.o_text_highlight_svg",
        },
        ...clickOnEditAndWaitEditMode(),
        {
            content: "Check that editing from fullscreen opens the editor on the detailed view",
            trigger: ":iframe .o_wslides_lesson_main",
        },
        ...clickOnSave(),
        {
            content: "eLearning: click on New (top-menu)",
            trigger: "div.o_new_content_container button",
            run: "click",
        },
        {
            content: "eLearning: click on New Course",
            trigger: "button.o_new_content_element:contains('Course')",
            run: "click",
        },
        {
            content: "eLearning: set name",
            trigger: 'div[name="name"] input',
            run: "edit How to Déboulonnate",
        },
        {
            content: "eLearning: click on tags",
            trigger: ".o_field_many2many_tags input",
            run: "edit Gard",
        },
        {
            content: "eLearning: select Gardening tag",
            trigger: '.ui-autocomplete span:contains("Gardening")',
            run: "click",
        },
        {
            content: "eLearning: set description",
            trigger: '.o_field_html[name="description"] .odoo-editor-editable div.o-paragraph',
            run: "editor Déboulonnate is very common at Fleurus",
        },
        {
            content: "eLearning: we want reviews",
            trigger: '.o_field_boolean[name="allow_comment"] input',
            run: "click",
        },
        {
            content: "eLearning: seems cool, create it",
            trigger: ".modal-footer button.o_form_button_save",
            run: "click",
        },
        {
            trigger: "body:not(:has(.modal))",
        },
        {
            content: "wait the slide course main is in body before edition",
            trigger: ":iframe main .o_wslides_course_main",
        },
        ...clickOnEditAndWaitEditMode(),
        ...changeImage(":iframe img.o_wslides_course_pict"),
        {
            content: 'eLearning: click "Add URL" to trigger URL box',
            trigger: ".o_upload_media_url_button",
            run: "click",
        },
        {
            content: "eLearning: add a bioutifoul URL",
            trigger: "input.o_we_url_input",
            run: "edit https://upload.wikimedia.org/wikipedia/commons/thumb/1/12/ThreeTimeAKCGoldWinnerPembrookeWelshCorgi.jpg/800px-ThreeTimeAKCGoldWinnerPembrookeWelshCorgi.jpg",
        },
        {
            trigger: ".o_we_url_success",
        },
        {
            content: 'eLearning: click "Add URL" really adding image',
            trigger: ".o_upload_media_url_button",
            run: "click",
        },
        {
            content: "eLearning: is the Corgi set ?",
            trigger:
                ':iframe img.o_wslides_course_pict.o_modified_image_to_save[data-original-src$="GoldWinnerPembrookeWelshCorgi.jpg"][src^="data:image"]',
            run: "click",
        },
        ...clickOnSave(),
        {
            content: "eLearning: course create with current member",
            trigger: ':iframe .o_wslides_js_course_join:contains("You\'re enrolled")',
        },
        {
            content: "Wait content is loaded before continue to avoid miss click",
            trigger: ":iframe img[src*='boulonnate']",
        },
        {
            content: "eLearning: click on Add Tag",
            trigger: ":iframe a.o_wslides_js_channel_tag_add",
            run: "click",
        },
        {
            content: "eLearning: click on tag dropdown",
            trigger:
                ':iframe .modal button.o_select_menu_toggler:contains("Select or create a tag")',
            run: "click",
        },
        {
            content: "Wait dropdown items are loaded",
            trigger: ":iframe .o_popover:has(.o_select_menu_item)",
        },
        {
            content: "eLearning: select advanced tag",
            trigger: ':iframe .o_select_menu_item:contains("Advanced")',
            run: "click",
        },
        {
            content: "eLearning: add existing course tag",
            trigger: ':iframe footer.modal-footer a:contains("Add")',
            run: "click",
        },
        {
            content: "eLearning: check that modal is closed",
            trigger: ":iframe body[is-ready=true]:not(.modal-open)",
        },
        {
            content: "Wait content is loaded before continue to avoid miss click",
            trigger: ":iframe img[src*='boulonnate']",
        },
        {
            content: "eLearning: click on Add Tag",
            trigger: ":iframe a.o_wslides_js_channel_tag_add",
            run: "click",
        },
        {
            content: "eLearning: click on tag dropdown",
            trigger:
                ':iframe .modal button.o_select_menu_toggler:contains("Select or create a tag")',
            run: "click",
        },
        {
            content: "Wait dropdown items are loaded",
            trigger: ":iframe .o_popover:has(.o_select_menu_item)",
        },
        {
            content: "eLearning: add a new course tag",
            trigger: ":iframe .o_popover .o_select_menu_searchbox input",
            run: "edit 123",
        },
        {
            content: "eLearning: click on create this tag",
            trigger: ':iframe i:contains("123")',
            run: "click",
        },
        {
            content: "eLearning: click on tag group dropdown",
            trigger:
                ':iframe .modal button.o_select_menu_toggler:contains("Select or create a tag group")',
            run: "click",
        },
        {
            content: "eLearning: select Tags tag group",
            trigger: ':iframe .o_select_menu_item:contains("Tags")',
            run: "click",
        },
        {
            content: "eLearning: add new course tag",
            trigger: ':iframe footer.modal-footer a:contains("Add")',
            run: "click",
        },
        {
            content: "eLearning: check that modal is closed",
            trigger: ":iframe body[is-ready=true]:not(.modal-open)",
        },
        {
            content: "eLearning: click on Add Section",
            trigger: ":iframe a.o_wslides_js_slide_section_add",
            run: "click",
        },
        {
            content: "eLearning: set section name",
            trigger: ':iframe input[name="name"]',
            run: "edit Introduction",
        },
        {
            content: "eLearning: create section",
            trigger: ':iframe footer.modal-footer button:contains("Save")',
            run: "click",
        },
        {
            content: "eLearning: section created empty",
            trigger: ':iframe div.o_wslides_slide_list_category_header:contains("Introduction")',
            run: "click",
        },
        {
            content: "eLearning: click on add content for section Introduction",
            trigger:
                ":iframe div.o_wslides_slide_list_category_header:contains(Introduction) a:contains(Add Content)",
            run: "click",
        },
        {
            content: "eLearning: click on article",
            trigger: ":iframe a[data-slide-category=article]",
            run: "click",
        },
        {
            content: "eLearning: fill article title",
            trigger: ":iframe input[name=name]",
            run: "edit MyArticle",
        },
        {
            content: "eLearning: click on tags",
            trigger: ":iframe .o_w_slide_upload_tags .o_select_menu_toggler",
            run: "click",
        },
        {
            content: "eLearning: select Practice tag",
            trigger: ':iframe span.o_select_menu_item:contains("Practice")',
            run: "click",
        },
        {
            content: "eLearning: fill article completion time",
            trigger: ":iframe input[name=duration]",
            run: "edit 4",
        },
        {
            content: "eLearning: create and publish slide",
            trigger: ':iframe footer.modal-footer button:contains("Publish")',
            run: "click",
            expectUnloadPage: true,
        },
        waitForEditMode,
        ...clickOnSave(),
        {
            trigger:
                ":iframe main:has(.o_wslides_course_nav a:contains(Déboulonnate)):has(.o_wslides_lesson_header_container:contains(completed)):has(.o_wslides_lesson_content:contains(screen to edit))",
        },
        {
            content: "eLearning: use breadcrumb to go back to channel",
            trigger:
                ':iframe .o_wslides_course_nav a:contains("Déboulonnate")[href^="/slides/how-to-déboulonnate"]',
            run: "click",
        },
        {
            content: "eLearning: click on add content for section Introduction",
            trigger:
                ":iframe div.o_wslides_slide_list_category_header:contains(Introduction) a:contains(Add Content)",
            run: "click",
        },
        {
            content: "eLearning: click on image",
            trigger: ":iframe a[data-slide-category=infographic]",
            run: "click",
        },
        {
            content: "eLearning: choose upload from device",
            trigger: ":iframe #source_type_local_file",
            run: "click",
        },
        {
            content: "eLearning: load image",
            trigger: ":iframe #upload",
            async run({ fill }) {
                await fill(await createFileFromBase64("Overview.png", "image/png", testPngImage));
            },
        },
        {
            content:
                "eLearning: ensure that the preview is displayed which means that data is loaded and can be submitted",
            trigger: ':iframe #slide-image[src*="data:"]',
        },
        {
            content: "eLearning: create and publish slide",
            trigger: ':iframe footer.modal-footer button:contains("Publish")',
            run: "click",
        },
        {
            content: "eLearning: launch content",
            trigger:
                ':iframe a.o_wslides_js_slides_list_slide_link:contains("Overview")[href$="?fullscreen=1"]',
            run: "click",
        },
        {
            content: "eLearning: check uploaded image presence and perform comparison",
            trigger: ":iframe .o_wslides_fs_player img",
            async run({ anchor }) {
                if (
                    await compareBase64Content(
                        anchor.getAttribute("src"),
                        "Overview.png",
                        "image/png",
                        testPngImage
                    )
                ) {
                    anchor.classList.add("o_wslides_tour_img_upload_success");
                }
            },
        },
        {
            content: "eLearning: check uploaded image content",
            trigger: ":iframe .o_wslides_fs_player img.o_wslides_tour_img_upload_success",
            run: "click",
        },
        {
            content: "eLearning: back to course",
            trigger: ':iframe .o_wslides_fs_sidebar_header a:contains("Déboulonnate")',
            run: "click",
        },
        {
            content: "eLearning: check course page",
            trigger: ":iframe .o_wslides_course_main",
        },
        {
            content: "eLearning: click on add content for section Introduction",
            trigger:
                ":iframe div.o_wslides_slide_list_category_header:contains(Introduction) a:contains(Add Content)",
            run: "click",
        },
        {
            content: "eLearning: click on document",
            trigger: ":iframe a[data-slide-category=document]",
            run: "click",
        },
        {
            content: "eLearning: choose upload from device",
            trigger: ":iframe #source_type_local_file",
            run: "click",
        },
        {
            content: "eLearning: load pdf",
            trigger: ":iframe #upload",
            async run({ fill }) {
                await fill(await createFileFromBase64("Exercise.pdf", "application/pdf", testPdf));
            },
        },
        {
            content:
                "eLearning: ensure that the preview is displayed which means that data is loaded and can be submitted",
            trigger: ':iframe #slide-image[src*="data:"]',
            run: "click",
        },
        {
            content: "eLearning: create and publish slide",
            trigger: ':iframe footer.modal-footer button:contains("Publish")',
            run: "click",
        },
        {
            content: "eLearning: launch content",
            trigger:
                ':iframe a.o_wslides_js_slides_list_slide_link:contains(Exercise)[href$="?fullscreen=1"]',
            run: "click",
        },
        {
            content: "eLearning: check uploaded pdf presence and perform comparison",
            trigger: ":iframe .o_wslides_fs_content :iframe #PDFSlideViewer",
            async run({ anchor }) {
                if (
                    await compareBase64Content(
                        anchor.getAttribute("data-slideurl"),
                        "Exercise.pdf",
                        "application/pdf",
                        testPdf
                    )
                ) {
                    anchor.classList.add("o_wslides_tour_pdf_upload_success");
                }
            },
        },
        {
            content: "eLearning: check uploaded pdf content",
            trigger:
                ":iframe .o_wslides_fs_content :iframe #PDFSlideViewer.o_wslides_tour_pdf_upload_success",
            run: "click",
        },
        {
            content: "eLearning: back to course",
            trigger: ':iframe .o_wslides_fs_sidebar_header a:contains("Déboulonnate")',
            run: "click",
        },
        {
            content: "eLearning: check course page",
            trigger: ":iframe .o_wslides_course_main",
        },
    ],
});
