import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { queryAll, waitUntil } from "@odoo/hoot-dom";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { onRpc } from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";
import { Events } from "@website_event/snippets/s_events/events";
import { switchToEditMode } from "@website/../tests/helpers";

class TestItem extends Interaction {
    static selector = ".s_test_item";
    dynamicContent = {
        _root: {
            "t-att-data-started": (el) => `*${el.dataset.testParam}*`,
        },
    };
}

setupInteractionWhiteList(["website_event.events", "website_event.test_events_item"]);
beforeEach(() => {
    registry.category("public.interactions").add("website_event.test_events_item", TestItem);
});

describe.current.tags("interaction_dev");

test("dynamic snippet loads items and displays them through template", async () => {
    onRpc("/website/snippet/filters", async (args) => {
        const json = JSON.parse(new TextDecoder().decode(await args.arrayBuffer()));
        expect(json.params.filter_id).toBe(1);
        expect(json.params.template_key).toBe(
            "website_event.dynamic_filter_template_event_event_picture"
        );
        expect(json.params.limit).toBe(3);
        expect(json.params.search_domain).toEqual([["tag_ids", "in", [5]]]);
        return [
            `
            <div class="s_test_item" data-test-param="test">
                Some test record
            </div>
        `,
            `
            <div class="s_test_item" data-test-param="test2">
                Another test record
            </div>
        `,
        ];
    });
    const { core } = await startInteractions(`
      <div id="wrapwrap">
          <section data-snippet="s_events" class="s_events s_event_upcoming_snippet s_event_event_picture s_dynamic pt32 pb32 o_colored_level"
                  data-custom-template-data="{&quot;events_event_time_active&quot;:true}"
                  data-name="Events"
                  data-filter-id="1"
                  data-filter-by-tag-ids="[{&quot;id&quot;:5,&quot;name&quot;:&quot;Culture&quot;,&quot;display_name&quot;:&quot;Culture&quot;,&quot;category_id&quot;:&quot;2,Activity&quot;}]"
                  data-template-key="website_event.dynamic_filter_template_event_event_picture"
                  data-number-of-records="3"
                  data-extra-classes="g-3"
                  data-column-classes="col-12 col-sm-6 col-lg-4"
          >
              <div class="container">
                  <div class="row s_nb_column_fixed">
                      <section class="s_dynamic_snippet_content oe_unremovable oe_unmovable o_not_editable col o_colored_level">
                          <div class="css_non_editable_mode_hidden">
                              <div class="missing_option_warning alert alert-info fade show d-none d-print-none rounded-0">
                              Your Dynamic Snippet will be displayed here... This message is displayed because you did not provide both a filter and a template to use.
                                  <br/>
                              </div>
                          </div>
                          <div class="dynamic_snippet_template"></div>
                      </section>
                  </div>
              </div>
          </section>
      </div>
    `);
    expect(core.interactions).toHaveLength(3);
    const itemEls = queryAll(".dynamic_snippet_template .s_test_item");
    expect(itemEls[0]).toHaveAttribute("data-test-param", "test");
    expect(itemEls[1]).toHaveAttribute("data-test-param", "test2");
    // Make sure element interactions are started.
    expect(itemEls[0]).toHaveAttribute("data-started", "*test*");
    expect(itemEls[1]).toHaveAttribute("data-started", "*test2*");
    core.stopInteractions();
    // Make sure element interactions are stopped.
    expect(core.interactions).toHaveLength(0);
});

test("single record dynamic snippets are hidden outside editor", async () => {
    // Only the events snippet is needed here; this also makes switchToEditMode
    // find an edit builder for every white-listed interaction.
    setupInteractionWhiteList("website_event.events");

    onRpc("/website/snippet/filters", async (request) => {
        const json = JSON.parse(new TextDecoder().decode(await request.arrayBuffer()));
        expect(json.params.res_model).toBe("event.event");
        expect(json.params.res_id).toBe(42);
        expect.step("fetch event 42");
        // The server flags unpublished records with data-publish="off" and an
        // "Unpublished" badge, which the edit-mode overlay relies on.
        return [
            `<div class="position-relative" data-publish="off">
                <small class="o_unpublished_badge badge bg-black-75">Unpublished</small>
                <div class="s_test_item" data-test-param="event42">Event 42</div>
            </div>`,
        ];
    });

    // Single-record mode: one record and no data-filter-id.
    const { core } = await startInteractions(
        `
        <section class="s_event_upcoming_snippet"
            data-number-of-records="1"
            data-template-key="website_event.dynamic_filter_template_event_event_single_aside"
            data-snippet-model="event.event"
            data-snippet-res-id="42">
            <div class="dynamic_snippet_template"></div>
        </section>
    `,
        { waitForStart: true, editMode: true }
    );

    // 1. Record 42 is accessed.
    await switchToEditMode(core);
    expect.verifySteps(["fetch event 42"]);

    // 2. In edit mode the record is shown, with the "not published" overlay.
    expect(".dynamic_snippet_template .s_test_item").toHaveCount(1);
    expect(".dynamic_snippet_template [data-publish='off']").toHaveCount(1);
    expect(".dynamic_snippet_template .o_unpublished_badge").toBeVisible();

    // 3. Save: the editor is left and the page is shown to visitors. The
    // record is fetched again. The snippet then has the two markers that the
    // CSS rule in s_dynamic_snippet/000.scss uses to hide it outside the
    // editor: data-snippet-res-id on the snippet and data-publish="off" on
    // the record. The CSS itself is not loaded in unit tests, so a tour must
    // check that the snippet is really hidden.
    core.stopInteractions();
    core.activate([Events]);
    // Wait until the record is fetched and rendered again.
    await waitUntil(() => queryAll(".dynamic_snippet_template .s_test_item").length);
    expect.verifySteps(["fetch event 42"]);
    expect(".s_event_upcoming_snippet").toHaveAttribute("data-snippet-res-id", "42");
    expect(".dynamic_snippet_template [data-publish='off']").toHaveCount(1);
});
