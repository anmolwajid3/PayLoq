# C3 — Explicit cost inputs

**Status:** Approved by Anmol (2026-12-01 Europe/Helsinki): **approve the Generate cost fields** described below. The form is not in this change. The small-revenue options stay unapproved.

Anmol also said cost inputs and OpenRouter costs are fine. The company pays, and those costs do not block the work.

## Decision

Add the optional cost fields on Generate when that form is built. Until then, Generate keeps the fields it has today: description, model, compare models, language, industry, company size, months, and seed.

## Current cost behaviour

Every cost share, payment term, and growth rate is labelled `stated` or `assumed`. The run summary lists every assumed value.

Unstated cost shares are drawn from the industry and company-size table and labelled `assumed`. After that draw:

- A **cash-critical** or **healthy** shape scales those assumed shares to a profitable sum (the same sum the healthy profile uses, after fixed depreciation and loan interest).
- A **weak** or **cash-tight** shape scales them to the loss-making sum (0.99). That is the loss those shapes are meant to show.
- Stated shares are kept as written, including a stated loss.

`partly_fixed_costs` ties most of personnel and other costs to the opening month, so they stay high when revenue falls. When the description does not state the flag:

- **weak** and **cash-tight** assume it is on, and label it `assumed`.
- **cash-critical**, **healthy**, and any other shape assume it is off, and label it `assumed`.
- A stated true or false is kept and labelled `stated`.

A cash-critical case still goes cash-negative from payment timing: open purchase invoices are clustered before sales collections. The shortfall is that timing, together with a low opening cash when opening cash itself is assumed.

## Proposed form

On the Generate page, optional fields:

| Field | Left blank | Filled in |
| --- | --- | --- |
| Materials, services, personnel, and other, each as a share of revenue | Drawn and scaled as above. Source `assumed`. | Kept as typed. Source `stated`. The shape does not rescale them. |
| Partly fixed personnel and other costs | Three-way control: **Assume**, **Yes**, **No**. Assume uses the shape rule above. | Yes and No are `stated`. |

The partly-fixed control has to allow “leave it to the assumption”. An ordinary checkbox that starts unchecked would store a stated “no” and would stop the weak and cash-tight assumption.

Payment terms and monthly growth stay on the description path. They are already `stated` or `assumed` and already appear on the run summary.

## What the form does not change

Assumed cost shares have to stay inside 0.9–1.0 (FR-A-11). The generator also books fixed monthly depreciation of 6,000 EUR and interest on a 480,000 EUR loan anchor. Those euro amounts do not shrink when revenue is small.

At a 0.9 cost-share sum, those fixed charges use the whole residual once monthly revenue is about 78,000 EUR, and they use the 2% healthy margin once monthly revenue is about 97,500 EUR. Below that, an assumed cash-critical year can still be a loss even with fully variable costs. Typing the four shares cannot go under 0.9: the existing clamp lifts them back into the band.

If small-revenue cash-critical cases should stay profitable without a higher stated revenue, that is a separate confirm. The two options are: allow assumed cash-critical shares below 0.9, or scale depreciation and the loan with revenue. Anmol did not choose either. Both stay as they are.

## Recorded reply

2026-12-01 Europe/Helsinki: approve the Generate cost fields only. Do not change the 0.9 floor or the fixed depreciation and loan. Do not add the form UI until a later change builds the approved fields.
