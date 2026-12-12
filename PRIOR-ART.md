# Prior art and scope

We looked for a way to reconcile **one displayed percentage between two
editions** using only group counts, the two inclusion lists and declared
rules. A useful answer must catch a changed denominator definition even
when the headline stays flat. It must also explain the arithmetic from one
displayed number to the next, including rounding and unexplained differences.

## What to use when

| Project | What it already does | Where this comparison differs |
| --- | --- | --- |
| [csv-diff](https://github.com/simonw/csv-diff) | Matches rows by key and shows added, removed and changed records. | A group can be present in both files and count toward only one edition. Inclusion comes from the contract. |
| [Great Expectations Core](https://docs.greatexpectations.io/docs/core/define_expectations/) | Organizes assertions into suites and tests data batches against them. | A team could implement custom assertions. Here two valid editions can still be incomparable, and the output accounts for the size of the change. |
| [Frictionless Framework](https://framework.frictionlessdata.io/docs/guides/validating-data.html) | Validates tables against schemas and checks, reporting structural and cell errors. | A well-formed CSV can silently change the population behind a headline. This tool explicitly compares those definitions. |
| [MetricProof](https://github.com/AtomicGlance/metricproof) | Recomputes ratios, reconciles aggregates, checks populations and compares saved audits, including definition fingerprints. | Use it for a suite of audit checks or entity-level preservation. Here a single comparison divides the displayed difference into common counts, entrants, exits, rounding and any residual, even when both editions pass their own checks. |
| [metric-rca](https://github.com/AagRaj/metric-rca) | Attributes aggregate changes to segments, including an exact ratio identity, and ranks likely drivers. | Our question concerns a change of reporting rules. We separate declared membership from common-group counts and check published precision. We do not rank anomalies or estimate statistical significance. |
| [KPI-Denominator-Truth](https://github.com/AmirhosseinHonardoust/KPI-Denominator-Truth) | Explains denominator drift and provides a design checklist. | Its eligibility questions help a report owner write the two explicit population labels. The comparison here is executable. |

The related [KPI decomposition discussion](https://maxhalford.github.io/blog/kpi-evolution-decomposition/)
covers rate and mix changes. This project uses a different split, between
counts and reciprocal totals, with an explicit boundary for groups joining
or leaving the calculation. It makes no claim to have invented rate decomposition.

## Decision

GitHub searches included `"denominator" "drift" metrics`,
`"KPI" "denominator"`, `"ratio" "decomposition" metric`, `"csv-diff"` and
`"metric decomposition"`. In the documented workflows reviewed above we
didn't find this combination as a ready-to-run comparison. That's a scoped
finding, not a claim about every available tool. CSV parsing is delegated to
[Python's csv module](https://docs.python.org/3/library/csv.html).

The owner's [ExportContract](https://github.com/cobalt-otter/export-contract)
checks two formats against one expected export.
[SurveyDelta](https://github.com/cobalt-otter/survey-delta) compares survey
definitions and code tables. Neither is a comparison of two percentage
headlines. This project stays with one bounded proportion at a time, with no
respondent records, schema platform, database or dashboard service.
