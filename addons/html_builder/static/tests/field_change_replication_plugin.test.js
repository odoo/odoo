import { addBuilderPlugin, setupHTMLBuilder } from "@html_builder/../tests/helpers";
import { undo } from "@html_editor/../tests/_helpers/user_actions";
import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { execCommand } from "@html_editor/../tests/_helpers/userCommands";
import { Plugin } from "@html_editor/plugin";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");

const allowedRootAttrsConfig = { allowedRootAttrs: ["style", "class", "target", "href"] };

describe("replicate changes", () => {
    test("translated elements", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
            <div class="test-1">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
            <div class="test-2">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
        `,
        });
        queryOne(":iframe .test-2 span").append(" ici");
        const editor = getEditor();
        editor.shared.history.commit();
        expect(":iframe span:contains(Contactez-nous ici)").toHaveCount(2);
    });

    test("menu items", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
            <div class="test-1">
                <span data-oe-model="website.menu" data-oe-id="5" data-oe-field="name" data-oe-type="char" data-oe-expression="submenu.name">Home</span>
            </div>
            <div class="test-2">
                <span data-oe-model="website.menu" data-oe-id="5" data-oe-field="name" data-oe-type="char" data-oe-expression="submenu.name">Home</span>
            </div>
        `,
        });
        queryOne(":iframe .test-1 span").append("y");
        const editor = getEditor();
        editor.shared.history.commit();
        expect(":iframe span:contains(Homey)").toHaveCount(2);
    });

    test("contact", async () => {
        onRpc(
            "ir.qweb.field.contact",
            "get_record_to_html",
            ({ args: [[id]] }) => `<span>The contact info of ${id}</span>`
        );
        await setupHTMLBuilder("", {
            headerContent: `
            <div class="test-1">
                <span data-oe-xpath="/t[1]/div[1]/div[2]/span[1]" data-oe-model="blog.post" data-oe-id="1" data-oe-field="author_id" data-oe-type="contact" data-oe-expression="blog_post.author_id" data-oe-many2one-id="3" data-oe-many2one-model="res.partner" data-oe-contact-options="{&quot;widget&quot;: &quot;contact&quot;, &quot;fields&quot;: [&quot;name&quot;], &quot;tagName&quot;: &quot;span&quot;, &quot;expression&quot;: &quot;blog_post.author_id&quot;, &quot;type&quot;: &quot;contact&quot;, &quot;inherit_branding&quot;: true, &quot;translate&quot;: false}">
                    <address class="o_portal_address mb-0">
                        <div>
                                <span itemprop="name">YourCompany, Mitchell Admin</span>
                        </div>
                        <div class="gap-2" itemscope="itemscope" itemtype="http://schema.org/PostalAddress">
                            <div itemprop="telephone"></div>
                        </div>
                    </address>
                </span>
            </div>
            <div class="test-2">
                <span data-oe-xpath="/t[1]/div[1]/div[2]/span[1]" data-oe-model="blog.post" data-oe-id="1" data-oe-field="author_id" data-oe-type="contact" data-oe-expression="blog_post.author_id" data-oe-many2one-id="3" data-oe-many2one-model="res.partner" data-oe-contact-options="{&quot;widget&quot;: &quot;contact&quot;, &quot;fields&quot;: [&quot;name&quot;], &quot;tagName&quot;: &quot;span&quot;, &quot;expression&quot;: &quot;blog_post.author_id&quot;, &quot;type&quot;: &quot;contact&quot;, &quot;inherit_branding&quot;: true, &quot;translate&quot;: false}">
                    <address class="o_portal_address mb-0">
                        <div>
                                <span itemprop="name">YourCompany, Mitchell Admin</span>
                        </div>
                        <div class="gap-2" itemscope="itemscope" itemtype="http://schema.org/PostalAddress">
                            <div itemprop="telephone"></div>
                        </div>
                    </address>
                </span>
            </div>
        `,
        });
        await contains(":iframe .test-1 > span").click();
        await contains("button.btn.dropdown").click();
        await contains("span.o-dropdown-item.dropdown-item").click();

        expect(":iframe .test-1 > *").toHaveAttribute("data-oe-many2one-id", 1);
        expect(":iframe .test-2 > *").toHaveAttribute("data-oe-many2one-id", 1);
    });

    test("should not add o_dirty marks on the ones receiving the replicated changes", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
            <div class="test-1">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
            <div class="test-2">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
            <div class="test-3">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
        `,
        });
        const span1 = queryOne(":iframe .test-1 span");
        const span2 = queryOne(":iframe .test-2 span");
        const span3 = queryOne(":iframe .test-3 span");

        const editor = getEditor();
        span2.append(" ici");
        editor.shared.history.commit();
        expect(span1).not.toHaveClass("o_dirty");
        expect(span2).toHaveClass("o_dirty");
        expect(span3).not.toHaveClass("o_dirty");
        expect([span1, span2, span3]).toHaveText("Contactez-nous ici");

        span1.append("!");
        editor.shared.history.commit();
        expect(span1).toHaveClass("o_dirty");
        expect(span2).toHaveClass("o_dirty");
        expect(span3).not.toHaveClass("o_dirty");
        expect([span1, span2, span3]).toHaveText("Contactez-nous ici!");

        undo(editor);
        expect(span1).not.toHaveClass("o_dirty");
        expect(span2).toHaveClass("o_dirty");
        expect(span3).not.toHaveClass("o_dirty");
        expect([span1, span2, span3]).toHaveText("Contactez-nous ici");
    });

    test("changing several of occurences at the same time should converge to the same value", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
            <div class="test-1">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
            <div class="test-2">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
            <div class="test-3">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
            </div>
        `,
        });
        const span1 = queryOne(":iframe .test-1 span");
        const span2 = queryOne(":iframe .test-2 span");
        const span3 = queryOne(":iframe .test-3 span");

        span2.append(" ici");
        span1.append("!");
        const editor = getEditor();
        editor.shared.history.commit();
        expect(span1).toHaveClass("o_dirty");
        expect(span2).toHaveClass("o_dirty");
        expect(span3).not.toHaveClass("o_dirty");
        expect([span2, span3]).toHaveText(span1.textContent); // all the same text
    });

    test("should replicate a delete of a full text node", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
        <div class="test-1">
            <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
        </div>
        <div class="test-2">
            <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db" data-oe-translation-state="translated" data-oe-translation-source-sha="4242">Contactez-nous</span>
        </div>
    `,
        });
        const span = queryOne(":iframe .test-2 span");
        setSelection({ anchorNode: span, anchorOffset: span.childNodes.length });
        const editor = getEditor();
        editor.shared.dom.insert("x");
        editor.shared.history.commit();
        expect(":iframe span:contains(Contactez-nousx)").toHaveCount(2);
        execCommand(editor, "deleteBackward");
        expect(":iframe span:contains(Contactez-nousx)").toHaveCount(0);
    });

    test("attribute and class changes should be replicated", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
                <div>
                    <table>
                        <tbody>
                            <tr>
                                <td class="data_1">
                                    <a class="btn btn-sm btn-primary" role="button" data-oe-model="ir.ui.view" data-oe-id="2986" data-oe-field="arch" data-oe-xpath="/data/xpath[2]/td[2]/a[1]"><span class="d-none">Pay Now</span></a>
                                </td>
                            </tr>
                            <tr>
                                <td class="data_2">
                                    <a class="btn btn-sm btn-primary" role="button" data-oe-model="ir.ui.view" data-oe-id="2986" data-oe-field="arch" data-oe-xpath="/data/xpath[2]/td[2]/a[1]"><span class="d-none">Pay Now</span></a>
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            `,
            config: allowedRootAttrsConfig,
        });
        const button1 = queryOne(":iframe .data_1 .btn");
        const button2 = queryOne(":iframe .data_2 .btn");
        expect(button1).not.toHaveClass("btn-secondary");
        expect(button2).not.toHaveClass("btn-secondary");
        await contains(":iframe .data_1 .btn").click();
        await contains(".o_hb_select_toggle").click();
        await contains(".o_hb_select_dropdown_item[data-action-value='secondary']").click();
        expect(button1).toHaveClass("btn-secondary");
        expect(button2).toHaveClass("btn-secondary");
        expect(button1).toHaveClass("o_dirty");
        expect(button2).not.toHaveClass("o_dirty");

        const editor = getEditor();
        button1.setAttribute("target", "_blank");
        editor.shared.history.commit();
        expect(button2).toHaveAttribute("target", "_blank");

        button1.removeAttribute("target");
        editor.shared.history.commit();
        expect(button2).not.toHaveAttribute("target");
    });

    test("descendant class changes should not be replicated on root", async () => {
        const { getEditor } = await setupHTMLBuilder(
            `
            <div class="data_1">
                <a class="btn" data-oe-model="ir.ui.view" data-oe-id="2986" data-oe-field="arch" data-oe-xpath="/data/a[1]"><span>Pay Now</span></a>
            </div>
            <div class="data_2">
                <a class="btn" data-oe-model="ir.ui.view" data-oe-id="2986" data-oe-field="arch" data-oe-xpath="/data/a[1]"><span>Pay Now</span></a>
            </div>
        `,
            { config: allowedRootAttrsConfig }
        );
        queryOne(":iframe .data_1 span").classList.add("text-danger");
        getEditor().shared.history.commit();
        expect(":iframe .data_2 span").toHaveClass("text-danger");
        expect(":iframe .data_1 .btn").not.toHaveClass("text-danger");
        expect(":iframe .data_2 .btn").not.toHaveClass("text-danger");
    });

    test("embedded fields should keep their own record when their view part is replicated", async () => {
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
            <ul>
                <li class="test-1">
                    <a href="/blog/1" data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch" data-oe-xpath="/t[1]/ul[1]/li[2]/a[1]"><span data-oe-model="blog.blog" data-oe-id="1" data-oe-field="name" data-oe-type="char" data-oe-expression="nav_blog.name" data-oe-render-type="field">Blog 1</span></a>
                </li>
                <li class="test-2">
                    <a href="/blog/2" data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch" data-oe-xpath="/t[1]/ul[1]/li[2]/a[1]"><span data-oe-model="blog.blog" data-oe-id="2" data-oe-field="name" data-oe-type="char" data-oe-expression="nav_blog.name" data-oe-render-type="field">Blog 2</span></a>
                </li>
            </ul>
        `,
        });
        queryOne(":iframe .test-1 a").prepend("New ");
        getEditor().shared.history.commit();
        expect(":iframe .test-1 a").toHaveText("New Blog 1");
        expect(":iframe .test-2 a").toHaveText("New Blog 2");

        // removing the field from the source removes it from the targets
        queryOne(":iframe .test-1 span").remove();
        getEditor().shared.history.commit();
        expect(":iframe .test-2 a").toHaveText("New");
    });

    test("mutations made by normalization should not be replicated", async () => {
        addBuilderPlugin(
            class extends Plugin {
                static id = "testNormalizeMutation";
                static dependencies = ["domObserver"];
                resources = {
                    normalize_processors: (root) => {
                        for (const el of selectElements(root, ".test-1 b")) {
                            el.dataset.counter = parseInt(el.dataset.counter || 0) + 1;
                        }
                        // `ignore` stages pending mutations, sending these automatic
                        // ones to `on_pending_mutations_staged_handlers`.
                        this.dependencies.domObserver.ignore(() => {});
                        return root;
                    },
                };
            }
        );
        const { getEditor } = await setupHTMLBuilder("", {
            headerContent: `
            <div class="test-1">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db"><b>Hello</b></span>
            </div>
            <div class="test-2">
                <span data-oe-model="ir.ui.view" data-oe-id="600" data-oe-field="arch_db"><b>Hello</b></span>
            </div>
        `,
        });

        queryOne(":iframe .test-1").dataset.changed = "true";
        getEditor().shared.history.commit();
        expect(":iframe .test-1 b").toHaveAttribute("data-counter");
        expect(":iframe .test-2 b").not.toHaveAttribute("data-counter");
    });
});
