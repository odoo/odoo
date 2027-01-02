import { Plugin } from "@html_editor/plugin";

import { htmlToTextContentInline } from "@mail/utils/common/format";
import { compareDatetime, compareStartsWithTerm } from "@mail/utils/common/misc";

import { localeCompare, normalize } from "@web/core/l10n/utils";
import { createDocumentFragmentFromContent } from "@web/core/utils/html";

/** Matches the formatting that the standard composer would lose, such as links and lists. */
const RICH_FORMAT_SELECTOR = ":not(p, div, br)";

/** Suggests the canned responses to insert after `::`. */
export class CannedResponseSuggestionPlugin extends Plugin {
    static id = "cannedResponseSuggestion";
    /** @type {import("plugins").EditorResources} */
    resources = {
        keep_inserted_format_predicates: () => {
            if (this.keepNextInsertedFormat) {
                this.keepNextInsertedFormat = false;
                return true;
            }
        },
        suggestion_sources: {
            delimiter: "::",
            // guests have no canned responses
            fetch: () =>
                this.services["mail.store"].self_user &&
                this.services["mail.store"].cannedReponses.fetch(),
            search: (cleanedTerm) => this.search(cleanedTerm),
            toOptions: (cannedResponses) => ({
                optionTemplate: "mail.Composer.suggestionCannedResponse",
                options: cannedResponses.map((cannedResponse) => ({
                    cannedResponse,
                    label: htmlToTextContentInline(cannedResponse.substitution),
                    source: cannedResponse.source,
                    title: htmlToTextContentInline(cannedResponse.substitution),
                })),
            }),
            toNode: (option) => this.toNode(option),
        },
    };

    /**
     * A formatted canned response switches to the advanced composer, so that its
     * format is kept (not stripped by the text composer) and can be edited. Where
     * the advanced composer is not available, the URLs of its links are kept.
     *
     * @param {import("@mail/core/common/navigable_list").Option} option
     * @returns {DocumentFragment}
     */
    toNode(option) {
        const { body } = createDocumentFragmentFromContent(option.cannedResponse.substitution);
        const fragment = this.document.createDocumentFragment();
        fragment.replaceChildren(...body.childNodes);
        const { enableAdvancedComposer } = this.config.composerPluginDependencies ?? {};
        if (!enableAdvancedComposer || !fragment.querySelector(RICH_FORMAT_SELECTOR)) {
            // Other editors always keep the format, and unformatted text has none to keep.
            return fragment;
        }
        if (enableAdvancedComposer()) {
            // Keep the format while the advanced composer replaces the standard one.
            this.keepNextInsertedFormat = true;
        } else {
            for (const link of fragment.querySelectorAll("a[href]")) {
                const url = link.getAttribute("href").replace(/^(mailto|tel):/, "");
                if (link.textContent !== url) {
                    link.after(` (${url})`);
                }
            }
        }
        return fragment;
    }

    /** @param {string} cleanedTerm */
    search(cleanedTerm) {
        const cannedResponses = [
            ...this.services["mail.store"]["mail.canned.response"].records.values(),
        ].filter((cannedResponse) => normalize(cannedResponse.source).includes(cleanedTerm));
        return cannedResponses.sort(
            (c1, c2) =>
                compareStartsWithTerm(c1.source, c2.source, cleanedTerm) ||
                compareDatetime(c2.last_used, c1.last_used) ||
                localeCompare(c1.source, c2.source) ||
                c1.id - c2.id
        );
    }
}
