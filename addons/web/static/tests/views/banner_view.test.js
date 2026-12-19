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
    _records = [
        { id: 1, foo: "a" },
        { id: 2, foo: "b" },
        { id: 3, foo: "b" },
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
test(`banner: displayed above the renderer, with the data of data_method`, async () => {
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner data_method="get_banner_data">
                <p class="o_title" t-out="data.label"/>
                <span class="o_count" invisible="not data.count" t-out="data.count"/>
                <span class="o_zero" t-if="!data.count">Nothing</span>
            </banner>`),
    });
    expect.verifySteps(["get_banner_data []"]);
    expect(`.o_content > .o_view_banner + .o_list_renderer`).toHaveCount(1);
    expect(`.o_list_renderer thead th:not(.o_list_record_selector)`).toHaveCount(1);
    expect(`.o_view_banner .o_title`).toHaveText("Total");
    expect(`.o_view_banner .o_count`).toHaveText("3");
    expect(`.o_view_banner .o_zero`).toHaveCount(0);
});

test.tags("desktop");
test(`banner: fetches the data again after a search or a button`, async () => {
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
    await toggleSearchBarMenu();
    await toggleMenuItem("Is A");
    expect.verifySteps([`get_banner_data [["foo","=","a"]]`, "web_search_read"]);
    await contains(`.o_object_button`).click();
    expect.verifySteps(["action_object", `get_banner_data [["foo","=","a"]]`, "web_search_read"]);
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
test(`banner: widgets are rendered without record`, async () => {
    class MyWidget extends Component {
        static template = xml`<span class="o_my_widget" t-out="this.props.label"/>`;
        props = useProps({
            label: t.string(),
        });
    }
    registry.category("view_widgets").add("my_banner_widget", {
        component: MyWidget,
        extractProps: ({ attrs }, dynamicInfo, dynamicProps) => ({
            label: dynamicProps.label ?? attrs.label,
        }),
    });
    await mountView({
        resModel: "foo",
        searchViewArch: SEARCH_ARCH,
        type: "list",
        arch: LIST_ARCH(`
            <banner data_method="get_banner_data">
                <widget name="my_banner_widget" label="Hello"/>
                <widget name="my_banner_widget" t-att-label="data.label"/>
            </banner>`),
    });
    expect.verifySteps(["get_banner_data []"]);
    expect(`.o_view_banner .o_my_widget:first`).toHaveText("Hello");
    expect(`.o_view_banner .o_my_widget:last`).toHaveText("Total");
});
