import { Plugin, usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ORM } from "@web/core/orm_plugin";
import { services } from "@web/core/services";
import { memoize } from "@web/core/utils/functions";

const diacriticalMarksRegex = /[\u0300-\u036f]/g;
const stateNameRegex = /(.*?)(\(.*\))?$/;

/** Put the feature name in lowercase and remove the accents */
function normalizeFeatureName(name) {
    return name.normalize("NFD").replace(diacriticalMarksRegex, "").toLowerCase();
}

export class GeoJsonPlugin extends Plugin {
    #orm = usePlugin(ORM);

    #usaStatesMapping;
    #countriesMapping;

    #fetchJsonFromServer = memoize((url) =>
        fetch(url, { method: "GET" })
            .then((res) => res.json())
            .catch((e) => {
                console.error(e);
                return { type: "FeatureCollection", features: [] };
            })
    );

    #getCountriesMapping = memoize(() =>
        this.#orm
            .searchRead("res.country", [], ["name", "code"])
            .then((resCountries) => {
                const mapping = {};
                for (const country of resCountries) {
                    mapping[normalizeFeatureName(country.name)] = country.code;
                    mapping[normalizeFeatureName(country.code)] = country.code;
                }
                return mapping;
            })
            .catch((e) => {
                console.error(e);
                return {};
            })
            .then((mapping) => (this.#countriesMapping = mapping))
    );

    #getUsaStatesMapping = memoize(() =>
        this.#orm
            .searchRead("res.country.state", [["country_id.code", "=", "US"]], ["name", "code"])
            .then((usStates) => {
                const mapping = {};
                for (const state of usStates) {
                    mapping[normalizeFeatureName(state.name)] = state.code;
                    mapping[normalizeFeatureName(state.code)] = state.code;
                }
                return mapping;
            })
            .catch((e) => {
                console.error(e);
                return {};
            })
            .then((mapping) => (this.#usaStatesMapping = mapping))
    );

    getAvailableRegions() {
        return [
            { id: "world", label: _t("World"), defaultProjection: "mercator" },
            { id: "africa", label: _t("Africa"), defaultProjection: "mercator" },
            { id: "asia", label: _t("Asia"), defaultProjection: "mercator" },
            { id: "europe", label: _t("Europe"), defaultProjection: "mercator" },
            {
                id: "north_america",
                label: _t("North America"),
                defaultProjection: "conicConformal",
            },
            { id: "usa", label: _t("United States"), defaultProjection: "albersUsa" },
            { id: "south_america", label: _t("South America"), defaultProjection: "mercator" },
            { id: "oceania", label: _t("Oceania"), defaultProjection: "mercator" },
        ];
    }

    getAlternativeRegions(initialRegion) {
        switch (initialRegion) {
            case "world":
            case undefined:
                return this.getAvailableRegions().filter(({ id }) => id !== "usa");
            default:
                return [];
        }
    }

    async getTopoJson(region) {
        const [topoJson] = await this.#getRegionAndFetchMapping(region);
        return topoJson;
    }

    geoFeatureNameToId(region, name) {
        if (region === "usa") {
            // State display names are appended with the country in odoo (e.g. "California (US)").
            const match = name.match(stateNameRegex);
            if (match) {
                name = match[1].trim();
            }
        }
        name = normalizeFeatureName(name);
        const mapping = region === "usa" ? this.#usaStatesMapping : this.#countriesMapping;
        return mapping?.[name];
    }

    isRegionAvailable(region) {
        const mapping = region === "usa" ? this.#usaStatesMapping : this.#countriesMapping;
        return mapping ? Object.keys(mapping).length > 0 : true;
    }

    async #getRegionAndFetchMapping(region) {
        const featurePromise = this.#fetchJsonFromServer(`/spreadsheet/static/topojson/${region}.topo.json`);
        const mappingPromise = region === "usa" ? this.#getUsaStatesMapping() : this.#getCountriesMapping();
        return Promise.all([featurePromise, mappingPromise]);
    }
}

services.add(GeoJsonPlugin);
