import { ResCountry } from "@point_of_sale/../tests/unit/data/res_country.data";

ResCountry._records = [
    ...ResCountry._records,
    {
        id: 10,
        name: "Argentina",
        code: "AR",
        vat_label: "CUIT",
    },
];
