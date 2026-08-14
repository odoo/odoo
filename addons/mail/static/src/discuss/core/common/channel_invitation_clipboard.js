/**
 * Splits one pasted line or cell on semicolons when it has any outside quotes (Outlook separates
 * its entries with them, so commas belong to the names), else on commas. Never splits inside
 * quotes, e.g. "Doe, John" <john@x.com>.
 * @param {string} text
 */
export function splitEntries(text) {
    const separator = text.replace(/"[^"]*"/g, "").includes(";") ? ";" : ",";
    const entries = text.match(new RegExp(`(?:"[^"]*"|[^${separator}])+`, "g")) ?? [];
    return entries.map((entry) => entry.trim()).filter(Boolean);
}

export function parseClipboard(clipboardData) {
    if (clipboardData.types.includes("text/html")) {
        const htmlData = parseHtmlClipboard(clipboardData.getData("text/html"));
        if (htmlData !== null) {
            return htmlData;
        }
    }
    if (clipboardData.types.includes("text/plain")) {
        const textData = clipboardData.getData("text/plain");
        return parseTextClipboard(textData);
    }
    return null;
}

/**
 * Returns the non-empty cells of the clipboard rows.
 * @param {string} clipboardDataHtml - The raw HTML content from the clipboard.
 */
export function parseHtmlClipboard(clipboardDataHtml) {
    const tableDiv = window.DOMPurify.sanitize(clipboardDataHtml, {
        ALLOWED_TAGS: ["table", "tr", "td", "th"],
        RETURN_DOM: true,
    });
    if (!tableDiv) {
        return null;
    }
    const tables = tableDiv.querySelectorAll("table");
    if (tables.length !== 1) {
        return null;
    }
    if (tableDiv.textContent.trim() !== tables[0].textContent.trim()) {
        return null;
    }
    let rows = Array.from(tables[0].querySelectorAll("tr"));
    if (rows.length) {
        const firstRowWithHeader = rows[0].querySelectorAll("th").length > 0;
        if (firstRowWithHeader && rows.length < 2) {
            return [];
        }
        rows = rows.slice(firstRowWithHeader ? 1 : 0);
    }
    return rows.reduce((acc, row) => {
        const cells = Array.from(row.querySelectorAll("td"));
        const cellTexts = cells
            .map((cell) => cell.textContent.trim())
            .filter((text) => text.length > 0);
        return acc.concat(cellTexts);
    }, []);
}

/**
 * Returns the non-empty lines of the clipboard, splitting only on line breaks so a multi-word
 * value on a single line (e.g. a full name) is kept as one term.
 * @param {string} clipboardText - The raw text content from the clipboard.
 */
export function parseTextClipboard(clipboardText) {
    return clipboardText
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter((s) => s.length);
}
