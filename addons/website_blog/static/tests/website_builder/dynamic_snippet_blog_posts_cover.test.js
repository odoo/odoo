import { beforeEach, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

const SINGLE_TEMPLATE = "website_blog.dynamic_filter_template_blog_post_single_aside";
const MULTI_TEMPLATE = "website_blog.dynamic_filter_template_blog_post_big_picture";
const COVER_ROW = "[data-label='Cover Image']";

beforeEach(() => {
    // Minimal RPCs needed to mount the blog dynamic-snippet option panel.
    // `isSingleMode` requires at least one "_single_" template to be available.
    onRpc("/website/snippet/options_filters", () => [
        { id: 1, name: "Newest Posts", model_name: "blog.post", limit: 16 },
    ]);
    onRpc("/website/snippet/filter_templates", () => [
        { key: SINGLE_TEMPLATE },
        { key: MULTI_TEMPLATE },
    ]);
    onRpc("blog.blog", "search_read", () => [{ id: 1, name: "Travel" }]);
});

function blogPostsSnippet({ customTemplateData, numberOfRecords = 1, templateKey = SINGLE_TEMPLATE }) {
    return `
        <section data-snippet="s_blog_posts"
                 class="s_blog_posts s_dynamic_snippet_blog_posts s_blog_post_single_aside"
                 data-name="Blog Posts"
                 data-snippet-model="blog.post"
                 data-filter-id="1"
                 data-template-key="${templateKey}"
                 data-number-of-records="${numberOfRecords}"
                 data-custom-template-data='${customTemplateData}'>
            <div class="container">
                <div class="row s_nb_column_fixed">
                    <section class="s_dynamic_snippet_content oe_unremovable oe_unmovable o_not_editable col">
                        <div class="dynamic_snippet_template">
                            <div class="s_blog_posts_post">
                                <div class="o_record_cover_container">cover</div>
                            </div>
                        </div>
                    </section>
                </div>
            </div>
        </section>`;
}

function coverActive() {
    return JSON.parse(
        queryOne(":iframe .s_dynamic_snippet_blog_posts").dataset.customTemplateData
    ).blog_posts_post_cover_active;
}

test("cover image option defaults to enabled when the flag is absent (snippet dropped on 19.0)", async () => {
    // No `blog_posts_post_cover_active` key, like a snippet saved before the option existed.
    await setupWebsiteBuilder(
        blogPostsSnippet({ customTemplateData: '{"blog_posts_post_author_active":true}' })
    );
    await contains(":iframe .s_dynamic_snippet_blog_posts").click();

    expect(COVER_ROW).toHaveCount(1); // single mode => the row is shown
    // The default value makes the checkbox come up checked even without the key.
    expect(`${COVER_ROW} input[type='checkbox']`).toBeChecked();
    // Position buttons are shown because the cover is considered active.
    expect(`${COVER_ROW} button[title='Left']`).toHaveCount(1);
});

test("cover image can be deactivated and the choice persists after save", async () => {
    const saved = [];
    onRpc("ir.ui.view", "save", ({ args }) => {
        saved.push(args[1]);
        return true;
    });
    await setupWebsiteBuilder(
        blogPostsSnippet({ customTemplateData: '{"blog_posts_post_cover_active":true}' })
    );
    await contains(":iframe .s_dynamic_snippet_blog_posts").click();
    expect(`${COVER_ROW} input[type='checkbox']`).toBeChecked();

    // Disable the cover.
    await contains(`${COVER_ROW} .o_hb_checkbox`).click();
    expect(`${COVER_ROW} input[type='checkbox']`).not.toBeChecked();
    // The position buttons disappear once the cover is off.
    expect(`${COVER_ROW} button[title='Left']`).toHaveCount(0);
    expect(coverActive()).toBe(false);

    // Save and make sure the disabled choice is persisted (did not come back).
    await contains(".o_hb_snippets_top_actions button:contains(Save)").click();
    expect(saved[0]).toInclude("blog_posts_post_cover_active");
    expect(saved[0]).toMatch(/blog_posts_post_cover_active(&quot;|")\s*:\s*false/);
});

test("cover image option is hidden in multi-record mode", async () => {
    await setupWebsiteBuilder(
        blogPostsSnippet({
            customTemplateData: '{"blog_posts_post_cover_active":true}',
            numberOfRecords: 3,
        })
    );
    await contains(":iframe .s_dynamic_snippet_blog_posts").click();

    expect(COVER_ROW).toHaveCount(0);
});
