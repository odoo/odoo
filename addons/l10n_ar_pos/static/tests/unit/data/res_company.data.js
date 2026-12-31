import { ResCompany } from "@point_of_sale/../tests/unit/data/res_company.data";

ResCompany._records = ResCompany._records.map((record) => ({
    ...record,
    country_id: 10,
    account_fiscal_country_id: 10,
}));
