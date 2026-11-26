/** How the panel and the hover cards show a term, with its text and where it is shown. */
import { describe, expect, test } from "@odoo/hoot";
import { displayText } from "@test_translation_mode/ui/display_text";

describe.current.tags("headless");

test("terms are displayed without their markup", () => {
    expect(displayText("Plain text")).toBe("Plain text");
    expect(displayText("Click <b>here</b>  to\n start")).toBe("Click here to start");
    // Line breaks and blocks separate words, inline elements don't.
    expect(displayText("Line one<br>Line two")).toBe("Line one Line two");
    expect(displayText("<p>First</p><p>Second</p><ul><li>A</li><li>B</li></ul>")).toBe(
        "First Second A B"
    );
    expect(displayText("un<b>believ</b>able")).toBe("unbelievable");
    expect(
        displayText(
            '<span class="fa fa-building-o" title="Values set here are company-specific."/>'
        )
    ).toBe("Values set here are company-specific.");
});
