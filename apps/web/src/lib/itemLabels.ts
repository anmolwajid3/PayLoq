import type { Lang } from "../i18n";

/** Names of the generated data's fields and values, in a reader's words. */
const ITEM_LABELS: Record<string, { fi: string; en: string }> = {
  revenue: { fi: "Liikevaihto", en: "Revenue" },
  materials_and_services: { fi: "Aineet ja palvelut", en: "Materials & services" },
  personnel_costs: { fi: "Henkilöstökulut", en: "Personnel" },
  other_operating_costs: { fi: "Muut kulut", en: "Other costs" },
  depreciation: { fi: "Poistot", en: "Depreciation" },
  operating_profit: { fi: "Liikevoitto", en: "Operating profit" },
  interest_expense: { fi: "Korot", en: "Interest" },
  profit_before_tax: { fi: "Tulos ennen veroja", en: "Profit before tax" },
  income_tax: { fi: "Verot", en: "Tax" },
  net_result: { fi: "Nettotulos", en: "Net result" },
  assets: { fi: "Vastaavaa", en: "Assets" },
  equity_and_liabilities: { fi: "Vastattavaa", en: "Equity and liabilities" },
  fixed_assets: { fi: "Pysyvät vastaavat", en: "Fixed assets" },
  inventory: { fi: "Vaihto-omaisuus", en: "Inventory" },
  receivables: { fi: "Myyntisaamiset", en: "Receivables" },
  cash: { fi: "Kassa", en: "Cash" },
  total_assets: { fi: "Vastaavaa yht.", en: "Total assets" },
  equity: { fi: "Oma pääoma", en: "Equity" },
  loans: { fi: "Lainat", en: "Loans" },
  payables: { fi: "Ostovelat", en: "Payables" },
  other_current_liabilities: { fi: "Muut lyhyet velat", en: "Other current liab." },
  total_equity_and_liabilities: { fi: "Vastattavaa yht.", en: "Total equity & liab." },
  id: { fi: "Tunnus", en: "Id" },
  type: { fi: "Tyyppi", en: "Type" },
  counterparty: { fi: "Vastapuoli", en: "Counterparty" },
  description: { fi: "Kuvaus", en: "Description" },
  issue_date: { fi: "Laskupäivä", en: "Issued" },
  due_date: { fi: "Eräpäivä", en: "Due" },
  amount_incl_vat: { fi: "Summa sis. ALV", en: "Amount incl. VAT" },
  amount_gross_eur: { fi: "Summa sis. ALV", en: "Amount incl. VAT" },
  amount_net_eur: { fi: "Netto", en: "Net amount" },
  vat_eur: { fi: "ALV", en: "VAT" },
  status: { fi: "Tila", en: "Status" },
  week: { fi: "Viikko", en: "Week" },
  week_end: { fi: "Viikon loppu", en: "Week end" },
  date: { fi: "Päivä", en: "Date" },
  balance: { fi: "Saldo", en: "Balance" },
  money_in: { fi: "Rahaa sisään", en: "Money in" },
  money_out: { fi: "Rahaa ulos", en: "Money out" },
  sales_inflow: { fi: "Myyntitulot", en: "Sales inflow" },
  purchase_outflow: { fi: "Ostomenot", en: "Purchase outflow" },
  projected_balance: { fi: "Ennustettu saldo", en: "Projected balance" },
  sales: { fi: "Myynti", en: "Sales" },
  purchase: { fi: "Osto", en: "Purchase" },
  open: { fi: "Avoin", en: "Open" },
  overdue: { fi: "Erääntynyt", en: "Overdue" },
};

export function itemLabel(key: string, lang: Lang): string {
  const hit = ITEM_LABELS[key]?.[lang];
  if (hit) return hit;
  const words = key.replace(/_eur$/, "").replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** A field's value label when the value is a known code (sales, overdue, …). */
export function valueLabel(value: string, lang: Lang): string {
  return ITEM_LABELS[value]?.[lang] ?? value;
}

/** Lines that close a section (profit lines and totals) are shown in bold. */
export function isTotalLine(key: string): boolean {
  return key.startsWith("total_") || ["operating_profit", "profit_before_tax", "net_result"].includes(key);
}
