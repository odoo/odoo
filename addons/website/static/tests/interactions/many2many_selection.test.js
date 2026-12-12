import { describe, expect, test } from "@odoo/hoot";
import { queryAllAttributes, queryAllTexts, queryOne } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { contains, onRpc } from "@web/../tests/web_test_helpers";

setupInteractionWhiteList(["website.form", "website.many2many_selection"]);

describe.current.tags("interaction_dev");

/**
 * Starts a form with a multi-selection field of two options: 1 ("One") and
 * 2 ("Two").
 *
 * @param {number[]} selectedIds ids of the initially selected options
 */
async function startForm(selectedIds) {
    const records = [
        { id: 1, name: "One" },
        { id: 2, name: "Two" },
    ];
    const options = records
        .map(({ id, name }) => {
            const selected = selectedIds.includes(id) ? "selected" : "";
            return `<option value="${id}" ${selected}>${name}</option>`;
        })
        .join("");
    const pills = records
        .map(
            ({ id, name }) => `
                <span class="s_website_form_m2m_pill" data-value="${id}">
                    ${name}<button type="button" class="s_website_form_m2m_pill_remove"></button>
                </span>`
        )
        .join("");
    const items = records
        .map(
            ({ id, name }) =>
                `<button type="button" class="dropdown-item" data-value="${id}">${name}</button>`
        )
        .join("");
    const { core } = await startInteractions(`
        <section class="s_website_form">
            <form action="/website/form/" data-model_name="mail.mail">
                <div class="s_website_form_field" data-type="many2many_selection">
                    <label class="s_website_form_label" for="m2m_toggle">Pick some</label>
                    <div class="s_website_form_m2m_selection dropdown">
                        <select multiple="multiple" class="s_website_form_input d-none" name="m2m_field">
                            ${options}
                        </select>
                        <span class="s_website_form_m2m_placeholder">Pick</span>
                        ${pills}
                        <button type="button" class="s_website_form_m2m_remove_all"></button>
                        <button id="m2m_toggle" type="button" data-bs-toggle="dropdown" data-bs-auto-close="outside">
                        </button>
                        <div class="dropdown-menu">
                            <button type="button" class="s_website_form_m2m_toggle_all dropdown-item">
                                Select all
                            </button>
                            ${items}
                        </div>
                    </div>
                </div>
                <span id="s_website_form_result"></span>
                <a href="#" class="s_website_form_send">Submit</a>
            </form>
        </section>
    `);
    return core;
}

const openDropdown = () => contains("[data-bs-toggle='dropdown']").click();
const clickOption = (id) => contains(`.dropdown-item[data-value='${id}']`).click();
const expectPills = (names) =>
    expect(queryAllTexts(".s_website_form_m2m_pill:not(.d-none)")).toEqual(names);

test("options toggle their selection, pills follow the selection order", async () => {
    await startForm([1]);
    expectPills(["One"]);
    await openDropdown();
    await clickOption(2);
    expectPills(["One", "Two"]);
    expect(".dropdown-item[data-value='2']").toHaveAttribute("aria-checked", "true");
    await clickOption(1);
    expectPills(["Two"]);
    expect(".dropdown-item[data-value='1']").toHaveAttribute("aria-checked", "false");
    await clickOption(1);
    expectPills(["Two", "One"]);
});

test("'Select all' adds the missing pills last, 'Deselect all' removes them", async () => {
    await startForm([2]);
    await openDropdown();
    await contains(".s_website_form_m2m_toggle_all").click();
    expectPills(["Two", "One"]);
    expect(".s_website_form_m2m_toggle_all").toHaveText("Deselect all");
    await contains(".s_website_form_m2m_toggle_all").click();
    expectPills([]);
    expect(".s_website_form_m2m_toggle_all").toHaveText("Select all");
});

test("pill and 'Remove all' buttons deselect options, focus stays in the field", async () => {
    await startForm([1, 2]);
    expect(".s_website_form_m2m_placeholder").toHaveClass("d-none");
    await contains(".s_website_form_m2m_pill[data-value='1'] button").click();
    expectPills(["Two"]);
    expect("#m2m_toggle").toBeFocused();
    await contains(".s_website_form_m2m_remove_all").click();
    expectPills([]);
    expect("#m2m_toggle").toBeFocused();
    expect(".s_website_form_m2m_remove_all").toHaveClass("d-none");
    expect(".s_website_form_m2m_placeholder").not.toHaveClass("d-none");
});

test("form reset and cleanup restore the saved selection, in option order", async () => {
    const core = await startForm([1, 2]);
    // Reselect 1 (its pill moves after 2's one), then deselect 2.
    const changeSelection = async () => {
        await clickOption(1);
        await clickOption(1);
        await clickOption(2);
        expectPills(["One"]);
    };
    await openDropdown();
    await changeSelection();
    queryOne("form").reset();
    await animationFrame();
    expectPills(["One", "Two"]);

    await changeSelection();
    core.stopInteractions();
    expect(queryAllAttributes("option:checked", "value")).toEqual(["1", "2"]);
    expect(queryAllAttributes(".s_website_form_m2m_pill", "data-value")).toEqual(["1", "2"]);
    expect(".dropdown-menu").not.toHaveClass("show");
});

test("form submits the selected values, in option order", async () => {
    onRpc("/website/form/mail.mail", async (request) => {
        expect((await request.formData()).getAll("m2m_field")).toEqual(["1,2"]);
        expect.step("submitted");
    });
    await startForm([2]);
    await openDropdown();
    await clickOption(1);
    await contains(".s_website_form_send").click();
    expect.verifySteps(["submitted"]);
});

test("submitting while required and empty focuses the visible toggle", async () => {
    await startForm([]);
    queryOne("select").required = true;
    await contains(".s_website_form_send").click();
    expect(".s_website_form_field").toHaveClass("o_has_error");
    expect("#m2m_toggle").toBeFocused();
});

test("selection changes dispatch a bubbling input event from the select", async () => {
    await startForm([]);
    queryOne("form").addEventListener("input", (ev) => expect.step(ev.target.tagName));
    await openDropdown();
    await clickOption(1);
    await contains(".s_website_form_m2m_remove_all").click();
    expect.verifySteps(["SELECT", "SELECT"]);
});
