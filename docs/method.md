# How the numbers reconcile

[Back to the quick start](../README.md) · [中文说明](zh-CN.md)

## Reading the files

Each edition selects a set of group keys. The CSV can contain other groups,
including a total row. Only selected counts enter the calculation. Every
selected key must be present. The reader checks header and group uniqueness,
row width and key syntax even on excluded rows. It ignores counts on excluded
rows and never copies their labels into the report.

Use UTF-8 with an optional BOM, comma separators, a header and conventional
double-quote escaping. Python's strict CSV reader handles quoted commas and
multiline fields. Header names, metric and population text, and keys must
be nonempty, unpadded and free of control or formatting characters. Match
keys literally, including leading zeroes. A CSV record number includes
the header as record 1. JSON array indices start at 0.

Selected counts contain 1–18 ASCII digits, without signs, decimals, grouping
separators or missing-value codes. Each row needs 0 ≤ n ≤ d. A 0/0 row adds
no counts. Each edition needs a positive total denominator. The caller must
ensure groups are disjoint and the keys retain the same meaning.

## One symmetric allocation

Let N and D denote the included numerator and denominator totals.
Subscripts 0 and 1 identify before and after. All changes are after minus
before, measured in percentage points (pp).

```text
Rᵢ = 100 Nᵢ / Dᵢ
A  = 50 (1/D₀ + 1/D₁)
B  = −50 (N₀ + N₁) / (D₀ D₁)

R₁ − R₀ = A (N₁ − N₀) + B (D₁ − D₀)
```

Updating the numerator first values its change at the old denominator.
Updating it last uses the new one. Averaging the two orders gives A.
The remaining term follows by expanding the difference of reciprocals.
Reversing editions reverses the signs and swaps added with removed.
This is one arithmetic convention. Intermediate counts need not describe
a feasible population.

* For groups included in both editions, sum A times each numerator change
  and B times each denominator change separately.
* For a newly included group, count its whole A n₁ + B d₁ under added.
  For a removed one, count −A n₀ − B d₀ under removed. Use zero on the
  uncounted side even if a row is present in the CSV. Neither term appears
  again in the shared-group effects.
* Each group row shows its two terms together. Its effect depends on both
  editions' totals. These rows are another view of the raw change. **Do
  not add the group table to the contribution table.**

If the population or a column changes we still show the arithmetic,
with a review flag. These summaries cannot isolate the effect of a new
eligibility rule from other count changes. Obtain counts for both editions
under a common rule to do that.

## From exact percentages to the published difference

Round R only once, half up to the declared places, giving Q. Let P be the
reported percentage when supplied and Q otherwise.

```text
rounding effect     = (Q₁ − Q₀) − (R₁ − R₀)
unexplained effect  = (P₁ − P₀) − (Q₁ − Q₀)
displayed change    = shared numerator + shared denominator
                    + added + removed + rounding + unexplained
```

Reported values are compared numerically, so `"80"` and `"80.0"` agree.
Each P is checked against its own Q. Two equally wrong rates can leave
a zero unexplained effect and still trigger two mismatch flags.

For [the comparable example](../examples/contract.json), 48/60 becomes
54/65. The shared numerator contributes +9.615385 pp and the denominator
−6.538462 pp. Rounding adds +0.023077 pp, giving +3.1 pp on display.
Rounding effects can occur even when precision is unchanged.

## JSON output

`--format json` emits a single object. `status` is `ok` or `review`.
`flags` identifies the reasons. `before` and `after` give the mapped columns,
population, totals (`n`, `d`), excluded row count, precision and percentages.
`groups` is the union of included keys in first-seen contract order. An
uncounted side is `null`. A counted side is an array of two integers.
`delta` and `effects` use percentage points.

Computed percentages, deltas and effects are exact rational strings such
as `"40"` or `"3/130"`. Parse with Python's `fractions.Fraction`. Integers
can exceed JavaScript's safe range, so use a lossless JSON parser for
large counts. Human-readable effects are independently rounded to six
decimal places. A signed less-than marker preserves the direction of a tiny
nonzero magnitude. Bar lengths are relative to the largest absolute effect.
