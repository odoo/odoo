import { renderToElement, renderToFragment } from "@web/core/utils/render";
import { user } from "@web/core/user";
import { nbsp } from "@web/core/utils/strings";
import { children } from "@html_editor/utils/dom_traversal";
import { registry } from "@web/core/registry";

const { DateTime } = luxon;

async function getSnippetsRenderingContext(orm, context) {
    const companyData = await orm.call("res.company", "get_mailing_snippet_info", [
        user.defaultCompany.id,
    ]);
    const renderingContext = {
        ...context,
        user_id: {
            ...user,
            id: user.userId,
        },
        company_id: {
            ...user.defaultCompany,
            ...companyData,
        },
        now: DateTime.now(),
        nbsp,
    };

    return renderingContext;
}

/**
 * The attribute `title` is translated in owl, but not the attribute `name` or
 * `string`, which are the expected attribute for the snippet document. To have
 * translated names for snippets and categories, the attribute `title` is used
 * in the template, but it is replaced when computing the snippet document.
 *
 * @param {HTMLElement} el
 * @param {string} attrName
 */
function replaceTitleAttribute(el, attrName) {
    if (el.hasAttribute("title")){
        el.setAttribute(attrName, el.getAttribute("title"));
        el.removeAttribute("title");
    }
}

registry
    .category("html_builder.snippetsPreprocessor")
    .add("email_designer_snippets", async (snippetsName, snippetsDoc, options) => {
        if (snippetsName !== "mass_mailing.email_designer_snippets") {
            return;
        }
        const { orm, context } = options;

        const renderingContext = await getSnippetsRenderingContext(orm, context);
        const snippets = renderToFragment(snippetsName, renderingContext);

        // Modify fragment's categories and snippets' attributes to match expected document format
        snippets.querySelectorAll("group[snippet-group]").forEach((el) => {
            el.dataset.oSnippetGroup = el.getAttribute("snippet-group");
            if (el.hasAttribute("thumbnail")) {
                el.dataset.oeThumbnail = el.getAttribute("thumbnail");
            }
            replaceTitleAttribute(el, "name");
            el.append(renderToElement("mass_mailing.s_snippet_group"));
        });
        snippets.querySelectorAll("snippet[snippet]").forEach((el) => {
            const snippetTemplateId = el.getAttribute("snippet");
            el.dataset.oeType = "snippet";
            const [module, key] = snippetTemplateId.split(".");
            el.dataset.module = module;
            el.dataset.oeSnippetKey = key;
            if (el.hasAttribute("thumbnail")) {
                el.dataset.oeThumbnail = el.getAttribute("thumbnail");
            } else {
                el.dataset.oeThumbnail = "oe-thumbnail";
            }
            if (el.hasAttribute("group")) {
                el.dataset.oGroup = el.getAttribute("group");
            }
            if (el.hasAttribute("label")) {
                el.dataset.oLabel = el.getAttribute("label");
            }
            replaceTitleAttribute(el, "name");
            el.append(renderToElement(snippetTemplateId, renderingContext));
            el.firstElementChild.dataset.snippet = el.dataset.oeSnippetKey;
        });
        snippets.querySelectorAll("snippets").forEach((el) => {
            replaceTitleAttribute(el, "string");
        });
        snippets.querySelectorAll("names > div").forEach((el) => {
            replaceTitleAttribute(el, "string");
        });

        // Insert MM categories into snippets document
        for (const category of snippets.querySelectorAll("snippets")) {
            const documentCategoryElement = snippetsDoc.getElementById(category.id);
            if (!documentCategoryElement) {
                snippetsDoc.body.append(category);
            } else {
                documentCategoryElement.append(children(category));
            }
        }
        for (const names of snippets.querySelectorAll("names")) {
            snippetsDoc.body.append(names);
        }
    });
