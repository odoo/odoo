import { ResPartner } from "@point_of_sale/../tests/unit/data/res_partner.data";

ResPartner._records = [
    ...ResPartner._records,
    {
        id: 5,
        name: "Consumidor Final Anónimo",
        country_id: 10,
    },
];
