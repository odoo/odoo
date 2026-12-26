import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { ResPartner } from "@point_of_sale/app/models/res_partner";
import { PartnerList } from "@point_of_sale/app/screens/partner_list/partner_list";

definePosModels();

test("PartnerList sorts the selected partner first, skips exactMatch on empty query, uses normalized searchString, and caps at 50 matches", async () => {
    const store = await setupPosEnv();
    const accented = store.models["res.partner"].create({
        id: 1001,
        name: "Élodie Café",
        barcode: "PARTNER-1001",
    });
    store.models["res.partner"].create({
        id: 1002,
        name: "Accented Barcode",
        barcode: "CAFÉ-1002",
    });
    for (let i = 0; i < 60; i++) {
        store.models["res.partner"].create({
            id: 2000 + i,
            name: `Bulk Match ${i}`,
        });
    }
    store.models["res.partner"].create({ id: 2101, name: "Twin Name" });
    store.models["res.partner"].create({ id: 2100, name: "Twin Name" });

    let exactMatchCalls = 0;
    patchWithCleanup(ResPartner.prototype, {
        exactMatch(searchWord) {
            exactMatchCalls++;
            return super.exactMatch(searchWord);
        },
    });

    const comp = await mountWithCleanup(PartnerList, {
        props: {
            partner: accented,
            getPayload: () => {},
            close: () => {},
        },
    });

    const sortedIds = comp.sortedInitialPartners.map((p) => p.id);
    expect(sortedIds[0]).toBe(1001);
    expect(sortedIds.indexOf(2100) + 1).toBe(sortedIds.indexOf(2101));
    expect(exactMatchCalls).toBe(0);
    expect(accented.searchString).toBe("elodie cafe partner-1001");

    comp.state.query = "elodie";
    const accentResults = comp.getPartners(comp.initialPartners);
    expect(accentResults.map((p) => p.id)).toEqual([1001]);

    comp.state.query = "PARTNER-1001";
    const barcodeResults = comp.getPartners(comp.initialPartners);
    expect(barcodeResults.map((p) => p.id)).toEqual([1001]);

    comp.state.query = "cafe-1002";
    expect(comp.getPartners(comp.initialPartners).map((p) => p.id)).toEqual([1002]);

    comp.state.query = "Bulk Match";
    let searchStringReads = 0;
    const spiedPartners = comp.initialPartners.filter((p) => p.id >= 2000);
    for (const partner of spiedPartners) {
        const origDesc = Object.getOwnPropertyDescriptor(ResPartner.prototype, "searchString");
        Object.defineProperty(partner, "searchString", {
            get() {
                searchStringReads++;
                return origDesc.get.call(this);
            },
            configurable: true,
        });
    }
    const capped = comp.getPartners(spiedPartners);
    expect(capped.length).toBe(50);
    expect(searchStringReads).toBe(50);
});

test("PartnerList normalizes each partner barcode once across searches", async () => {
    const store = await setupPosEnv();
    for (let i = 0; i < 3; i++) {
        store.models["res.partner"].create({
            id: 3000 + i,
            name: `Barcode ${i}`,
            barcode: `B${i}`,
        });
    }
    const comp = await mountWithCleanup(PartnerList, {
        props: { partner: null, getPayload: () => {}, close: () => {} },
    });

    let barcodeReads = 0;
    const spiedPartners = comp.initialPartners.filter((p) => p.id >= 3000);
    for (const partner of spiedPartners) {
        const barcode = partner.barcode;
        Object.defineProperty(partner, "barcode", {
            get() {
                barcodeReads++;
                return barcode;
            },
            configurable: true,
        });
    }
    comp.state.query = "b1";
    expect(comp.getPartners(spiedPartners).map((p) => p.id)).toEqual([3001]);
    comp.state.query = "b2";
    expect(comp.getPartners(spiedPartners).map((p) => p.id)).toEqual([3002]);
    expect(barcodeReads).toBe(3);
});

test("PartnerList renders initial partners progressively on scroll, then fetches from server up to 1000 partners", async () => {
    const store = await setupPosEnv();
    for (let i = 0; i < 230; i++) {
        store.models["res.partner"].create({
            id: 3000 + i,
            name: `Scroll Partner ${String(i).padStart(3, "0")}`,
        });
    }

    let fetchCalls = 0;
    patchWithCleanup(PartnerList.prototype, {
        async getNewPartners() {
            fetchCalls++;
            return [];
        },
    });

    const comp = await mountWithCleanup(PartnerList, {
        props: {
            getPayload: () => {},
            close: () => {},
        },
    });
    const totalLocal = comp.initialPartners.length;
    expect(totalLocal).toBeGreaterThan(200);
    expect(".partner-list .partner-info").toHaveCount(100);

    comp.modalContent = () => ({ offsetHeight: 500, scrollTop: 900, scrollHeight: 1000 });

    PartnerList.prototype.onScroll.call(comp);
    await animationFrame();
    expect(fetchCalls).toBe(0);
    expect(comp.state.displayLimit).toBe(200);
    expect(".partner-list .partner-info").toHaveCount(200);

    PartnerList.prototype.onScroll.call(comp);
    await animationFrame();
    expect(fetchCalls).toBe(0);
    expect(comp.state.displayLimit).toBe(totalLocal);
    expect(".partner-list .partner-info").toHaveCount(totalLocal);

    PartnerList.prototype.onScroll.call(comp);
    expect(fetchCalls).toBe(1);

    for (let i = totalLocal; i < 1000; i++) {
        comp.state.loadedPartners.push(
            store.models["res.partner"].create({ id: 4000 + i, name: `Fetched Partner ${i}` })
        );
    }
    PartnerList.prototype.onScroll.call(comp);
    expect(fetchCalls).toBe(1);

    comp.state.displayLimit = 100;
    comp.state.query = "Scroll";
    PartnerList.prototype.onScroll.call(comp);
    expect(fetchCalls).toBe(2);
});
