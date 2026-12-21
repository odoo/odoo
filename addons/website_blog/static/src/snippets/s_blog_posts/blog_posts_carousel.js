import { registry } from "@web/core/registry";
import { SIZES, utils as uiUtils } from "@web/core/ui/ui_utils";
import { DynamicSnippetCarousel } from "@website/snippets/s_dynamic_snippet_carousel/dynamic_snippet_carousel";
import { BlogPostsMixin } from "./blog_posts_mixin";

const BlogPostsCarouselBase = BlogPostsMixin(DynamicSnippetCarousel);

export class BlogPostsCarousel extends BlogPostsCarouselBase {
    static selector = ".s_blog_posts_carousel";

    /**
     * @override
     */
    getQWebRenderOptions() {
        const renderOptions = super.getQWebRenderOptions(...arguments);
        if (!this.el.classList.contains("s_blog_post_card")) {
            return renderOptions;
        }
        // Cards per slide follow the Card grid: col-sm-6 col-lg-4 col-xxl-3
        const size = uiUtils.getSize();
        const maxCards = size < SIZES.LG ? 2 : size < SIZES.XXL ? 3 : 4;
        if (renderOptions.chunkSize > maxCards) {
            renderOptions.chunkSize = maxCards;
            if (this.el.classList.contains("o_carousel_multi_items")) {
                renderOptions.scrollMode = renderOptions.data.length > maxCards ? "single" : "all";
            }
        }
        return renderOptions;
    }
}

registry.category("public.interactions.edit").add("website_blog.blog_posts_carousel_base", {
    Interaction: BlogPostsCarouselBase,
    isAbstract: true,
});

registry.category("public.interactions").add("website_blog.blog_posts_carousel", BlogPostsCarousel);

registry.category("public.interactions.edit").add("website_blog.blog_posts_carousel", {
    Interaction: BlogPostsCarousel,
});
