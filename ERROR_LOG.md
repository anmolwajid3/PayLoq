# ERROR_LOG

Known gaps for the PayLoq PoC completion. This file records the items. It is not product logic, and nothing here is implemented by being listed.

Checks E-01 through E-12 start as xfail labelled `not implemented` in `tests/cross_scenario`. The part that implements a check turns that cell into a hard assert.

## E-01

Weekly history is built from month-end cash only. The maximum weekly change must stay within the maximum month-over-month change plus a small tolerance.

## E-02

Each non-zero special investment becomes exactly one one-off outflow in the stated month, in monthly cash, history, and the projection. Otherwise the run fails with a clear message.

## E-03

Remove `target_cash` from result outputs, or label it reference-only.

## E-04

Remove shape-based cost steering. Every cost, payment, and growth value is `stated` or `assumed`. The run summary lists every assumed value.

## E-05

Every run summary includes “What this forecast leaves out”.

## E-06

Overdue sales are an assumed week-1 inflow. The amount is shown separately.

## E-07

Scale and behaviour warnings use plain language. A jargon code on its own is not enough.

## E-08

Preset answers use the same model path as free-form answers. The adapter and model names are the real ones. The name is never `"none"`. If no model is available, the request is an error.

## E-09

Dates and balances in an answer come from one week table. Every date–balance pair in the answer is checked against that table.

## E-10

A number appears in an answer only when it is in the figures, within a rounding tolerance.

## E-11

Answers use plain language. They never show field names.

## E-12

An answer checker runs before display. It rejects failures of E-09, E-10, and E-11.

## E-13

A score field is present only when the description states it. Decimal formats are unified. Empty or failed scores are 0. Failed judges are excluded from averages, and the count is reported. Timeouts are marked and excluded from ranking. The judge is not in the comparison set, and it is named.

## E-14

The chat answering model is the benchmark recommendation. A user override is allowed and shown. There is no silent fallback to a template or to another model.

## Cross-scenario (X-01)

One suite covers every ready-made preset and every generator test fixture, each with seeds 1, 2, 3, 42, and 99. For each run the suite checks E-01 through E-12.

The table rows are scenario × seed. The columns are the checks. Each cell is `pass`, `fail`, or `not implemented`. The total row count (scenarios × 5 seeds) is printed before the run. The suite fails if any cell fails.
