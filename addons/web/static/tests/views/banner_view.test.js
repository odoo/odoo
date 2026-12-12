import { expect, test } from "@odoo/hoot";
import { Component, t, useProps, xml } from "@odoo/owl";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    toggleMenuItem,
    toggleSearchBarMenu,
} from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";

class Foo extends models.Model {
    foo = fields.Char();
    state = fields.Selection({
        selection: [
            ["draft", "Draft"],
            ["done", "Done"],
        ],
    });
    _records = [
        { id: 1, foo: "a", state: "draft" },
        { id: 2, foo: "b", state: "done" },
        { id: 3, foo: "b", state: "draft" },
    ];
    get_banner_data(domain) {
        expect.step(`get_banner_data ${JSON.stringify(domain)}`);
        return { count: 3, label: "Total" };
    }

    action_object() {
        expect.step("action_object");
        return false;
    }
}

const SEARCH_ARCH = `
    <search>
        <filter name="is_a" string="Is A" domain="[('foo', '=', 'a')]"/>
        <filter name="is_b" string="Is B" domain="[('foo', '=', 'b')]"/>
        <separator/>
        <filter name="draft" string="Draft" domain="[('state', '=', 'draft')]"/>
        <filter name="done" string="Done" domain="[('state', '=', 'done')]"/>
    </search>`;

class User extends models.Model {
    _name = "res.users";

    has_group() {
        return true;
    }
}

defineModels([Foo, User]);

// The server inlines the banner view referenced by the `banner_id`
// attribute of the view root node as a <banner> child of that node (see
// `_inline_banner_view`).
const LIST_ARCH = (banner) => `<list><field name="foo"/>${banner}</list>`;

test.tags("desktop");
test(`list: banner displayed above the renderer`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`<banner><p class="o_title">Hello</p></banner>`),
    });
    expect(`.o_content > .o_view_banner .o_title`).toHaveText("Hello");
    expect(`.o_view_banner + .o_list_renderer`).toHaveCount(1);
    // the banner isn't considered as part of the list
    expect(`.o_list_renderer thead th:not(.o_list_record_selector)`).toHaveCount(1);
});

test.tags("desktop");
test(`kanban: banner displayed above the renderer`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "kanban",
        arch: `
            <kanban>
                <templates><t t-name="card"><field name="foo"/></t></templates>
                <banner><p class="o_title">Hello</p></banner>
            </kanban>`,
    });
    expect(`.o_view_banner + .o_kanban_renderer`).toHaveCount(1);
    expect(`.o_view_banner .o_title`).toHaveText("Hello");
});

test.tags("desktop");
test(`banner: data of the data_method, cumulated with the search`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner data_method="get_banner_data">
                <span class="o_count" t-out="data.count"/>
                <span class="o_zero" t-if="!data.count">Nothing</span>
                <span class="o_label" invisible="not data.get('label')" t-out="data.label"/>
            </banner>`),
    });
    expect.verifySteps(["get_banner_data []"]);
    expect(`.o_view_banner .o_count`).toHaveText("3");
    expect(`.o_view_banner .o_label`).toHaveText("Total");
    expect(`.o_view_banner .o_zero`).toHaveCount(0);
});

test(`banner: refresh="False" never fetches the data again`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(
            `<banner data_method="get_banner_data" refresh="False"><b t-out="data.label"/></banner>`
        ),
    });
    expect.verifySteps(["get_banner_data []"]);
    await toggleSearchBarMenu();
    await toggleMenuItem("Is A");
    expect.verifySteps([]);
});

test(`banner: fetches the data when the model reloads`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`<banner data_method="get_banner_data"><b t-out="data.label"/></banner>`),
    });
    expect.verifySteps(["get_banner_data []"]);
    await toggleSearchBarMenu();
    await toggleMenuItem("Is A");
    expect.verifySteps([`get_banner_data [["foo","=","a"]]`]);
});

test.tags("desktop");
test(`banner: filters toggle the named search filters`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <div class="o_card_a" filters="is_a">A</div>
                <div class="o_card_b_draft" filters="is_b,draft">B draft</div>
            </banner>`),
    });
    expect(`.o_data_row`).toHaveCount(3);
    await contains(`.o_card_a`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_card_a`).toHaveClass("active");
    expect(`.o_card_b_draft`).not.toHaveClass("active");
    // toggled off by a second click
    await contains(`.o_card_a`).click();
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_card_a`).not.toHaveClass("active");
    // several filters
    await contains(`.o_card_b_draft`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_card_b_draft`).toHaveClass("active");
    expect(`.o_card_a`).not.toHaveClass("active");
});

test.tags("desktop");
test(`banner: the filters can come from an expression`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <t t-foreach="['is_a', 'draft']" t-as="name" t-key="name">
                    <div t-att-class="'o_card_' + name" t-att-filters="name">Card</div>
                </t>
            </banner>`),
    });
    expect(`.o_data_row`).toHaveCount(3);
    await contains(`.o_card_is_a`).click();
    expect(`.o_data_row`).toHaveCount(1);
    await contains(`.o_card_is_a`).click();
    await contains(`.o_card_draft`).click();
    expect(`.o_data_row`).toHaveCount(2);
});

test.tags("desktop");
test(`banner: clear removes the other facets first`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <div class="o_plain" filters="draft">Draft</div>
                <div class="o_clear" filters="done" clear="1">Done</div>
            </banner>`),
    });
    await contains(`.o_plain`).click();
    expect(`.o_data_row`).toHaveCount(2);
    await toggleSearchBarMenu();
    await toggleMenuItem("Is B");
    expect(`.o_data_row`).toHaveCount(1);
    await contains(`.o_clear`).click();
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_searchview .o_facet_value`).toHaveCount(1);
    expect(`.o_searchview .o_facet_value`).toHaveText("Done");
});

test.tags("desktop");
test(`banner: filters can toggle invisible search items`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: `
            <search>
                <filter name="draft" string="Draft" invisible="1" domain="[('state', '=', 'draft')]"/>
            </search>`,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <div class="o_draft" filters="draft">Draft</div>
            </banner>`),
    });
    await contains(`.o_draft`).click();
    expect(`.o_data_row`).toHaveCount(2);
    expect(`.o_searchview .o_facet_value`).toHaveText("Draft");
    expect(`.o_draft`).toHaveClass("active");
});

test.tags("desktop");
test(`banner: exclusive deactivates the filters of the same field first`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <div class="o_draft" filters="draft" exclusive="state">Draft</div>
                <div class="o_done" filters="done" exclusive="state">Done</div>
            </banner>`),
    });
    await contains(`.o_draft`).click();
    expect(`.o_data_row`).toHaveCount(2);
    await contains(`.o_done`).click();
    // draft is replaced by done, not added to it
    expect(`.o_data_row`).toHaveCount(1);
    expect(`.o_searchview .o_facet_value`).toHaveCount(1);
    expect(`.o_searchview .o_facet_value`).toHaveText("Done");
});

test.tags("desktop");
test(`banner: turning off a card with clear restores the default filters`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        context: { search_default_is_b: 1 },
        arch: LIST_ARCH(`
            <banner>
                <div class="o_draft" filters="draft" clear="1">Draft</div>
            </banner>`),
    });
    expect(`.o_searchview .o_facet_value`).toHaveText("Is B");
    await contains(`.o_draft`).click();
    expect(`.o_searchview .o_facet_value`).toHaveText("Draft");
    await contains(`.o_draft`).click();
    expect(`.o_searchview .o_facet_value`).toHaveText("Is B");
});

test.tags("desktop");
test(`banner: clicking a card again turns its filters off`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <div class="o_draft" filters="draft" exclusive="state">Draft</div>
            </banner>`),
    });
    await contains(`.o_draft`).click();
    expect(`.o_data_row`).toHaveCount(2);
    await contains(`.o_draft`).click();
    expect(`.o_data_row`).toHaveCount(3);
    expect(`.o_searchview .o_facet_value`).toHaveCount(0);
});

test.tags("desktop");
test(`banner: object buttons are called, then the data are fetched again`, async () => {
    onRpc("/web/dataset/call_button/*", async (request) => {
        const { params } = await request.json();
        expect.step(`${params.method} ${JSON.stringify(params.args)}`);
        return false;
    });
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner data_method="get_banner_data" refresh="False">
                <a name="action_object" type="object" class="o_object_button">Do it</a>
            </banner>`),
    });
    expect.verifySteps(["get_banner_data []"]);
    await contains(`.o_object_button`).click();
    expect.verifySteps([`action_object [[]]`, "get_banner_data []"]);
});

test.tags("desktop");
test(`banner: buttons reload the view, and the data only once`, async () => {
    onRpc("/web/dataset/call_button/*", async (request) => {
        const { params } = await request.json();
        expect.step(params.method);
        return false;
    });
    onRpc("web_search_read", () => {
        expect.step("web_search_read");
    });
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner data_method="get_banner_data">
                <a name="action_object" type="object" class="o_object_button">Do it</a>
            </banner>`),
    });
    expect.verifySteps(["web_search_read", "get_banner_data []"]);
    await contains(`.o_object_button`).click();
    expect.verifySteps(["action_object", "web_search_read", "get_banner_data []"]);
});

test.tags("desktop");
test(`banner: clear="0" doesn't clear the search`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner>
                <div class="o_no_clear" filters="done" clear="0">Done</div>
            </banner>`),
    });
    await toggleSearchBarMenu();
    await toggleMenuItem("Is B");
    await contains(`.o_no_clear`).click();
    expect(`.o_data_row`).toHaveCount(1);
});

test.tags("desktop");
test(`banner: the model of the view gives parameters to the data_method`, async () => {
    onRpc("foo", "get_banner_data", ({ kwargs }) => {
        expect.step(`get_banner_data ${JSON.stringify(kwargs.count)}`);
        return { count: 3 };
    });
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner data_method="get_banner_data"
                    params="{'count': model.root.count}">
                <span class="o_records" t-out="model.root.count"/>
            </banner>`),
    });
    expect.verifySteps(["get_banner_data 3"]);
    expect(`.o_records`).toHaveText("3");
    await toggleSearchBarMenu();
    await toggleMenuItem("Is B");
    expect(`.o_records`).toHaveText("2");
    expect.verifySteps(["get_banner_data 2"]);
});

test.tags("mobile");
test(`banner: folded by default on small screens, until the toggle is clicked`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`<banner string="Key figures"><p class="o_title">Hello</p></banner>`),
    });
    expect(`.o_banner_toggle`).toHaveText("Key figures");
    expect(`.o_banner_toggle`).toHaveAttribute("aria-expanded", "false");
    expect(`.o_title`).toHaveCount(0);
    await contains(`.o_banner_toggle`).click();
    expect(`.o_banner_toggle`).toHaveAttribute("aria-expanded", "true");
    expect(`.o_title`).toBeVisible();
    await contains(`.o_banner_toggle`).click();
    expect(`.o_title`).toHaveCount(0);
});

test.tags("desktop");
test(`banner: never folded on large screens`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`<banner><p class="o_title">Hello</p></banner>`),
    });
    expect(`.o_banner_toggle`).toHaveCount(0);
    expect(`.o_title`).toBeVisible();
});

test.tags("desktop");
test(`banner: widgets are rendered without record`, async () => {
    class MyWidget extends Component {
        static template = xml`<span class="o_my_widget" t-out="this.props.label"/>`;
        props = useProps({
            readonly: t.boolean().optional(),
            record: t.object().optional(),
            label: t.string(),
        });
    }
    registry.category("view_widgets").add("my_banner_widget", {
        component: MyWidget,
        extractProps: ({ attrs }) => ({ label: attrs.label }),
    });
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`<banner><widget name="my_banner_widget" label="Hello"/></banner>`),
    });
    expect(`.o_view_banner .o_my_widget`).toHaveText("Hello");
});
