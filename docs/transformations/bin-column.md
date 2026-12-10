---
title: Bin column
search: bin column bucket cut quantile equalwidth bands labels histogram
description: Bucket a numeric column into equal-width or quantile bins in Ciaren. Configure labels and compare the generated pandas and Polars code.
---

# Bin column: `binColumn`

Bucket a numeric column into labeled bins (a new column).

## Use cases

- Turn ages or amounts into bands (`0–18`, `19–35`, …).
- Create quantile buckets (quartiles, deciles) for segmentation.

## What it does

Reads a numeric column and writes a new text column whose values are the bin labels.
`equalwidth` makes bins of equal numeric span; `quantile` makes bins with roughly
equal row counts.

<DataTransform
  transform="Bin column (column=total_spent, bins=3, method=quantile, labels=[Bronze,Silver,Gold])"
  :before='{
    "columns":["name","total_spent"],
    "rows":[
      ["Grace",500],["Margaret",250],["Ada",100],["Linus",15]
    ]
  }'
  :after='{
    "columns":["name","total_spent","tier"],
    "rows":[
      ["Grace",500,"Gold"],["Margaret",250,"Silver"],
      ["Ada",100,"Bronze"],["Linus",15,"Bronze"]
    ]
  }'
  :highlight='["tier"]'
/>

## Configuration

| Config key | Type | Required | Description |
| --- | --- | --- | --- |
| `column` | string | Yes | Numeric column to bin |
| `new_column` | string | Yes | Name of the new bin column |
| `bins` | int | No | Number of bins (≥ 2, default 4) |
| `method` | string | No | `equalwidth` (default) or `quantile` |
| `labels` | string[] | No | Custom labels (one per bin) |

## Generated Python code

This example bins `amount` into four equal-width bands named `amount_band`, using the default method and labels.

### pandas

```python
df_2 = df_1.assign(amount_band=pd.cut(df_1['amount'], bins=4).astype('string'))
```

### Polars

```python
_x = pl.col('amount').cast(pl.Float64)
_lo, _hi = df_1['amount'].min(), df_1['amount'].max()
if not (abs(_lo) < float('inf') and abs(_hi) < float('inf')):
    raise ValueError("binColumn cannot bin 'amount' by equal width: its values are not all finite.")
if _lo == _hi:
    # One distinct value: widen the range by 0.1% like pandas' cut
    _lo -= 0.001 * abs(_lo) if _lo != 0 else 0.001
    _hi += 0.001 * abs(_hi) if _hi != 0 else 0.001
_edges = [pl.lit(_lo + (_hi - _lo) / 4 * i) for i in range(1, 4)]
_text = [pl.lit('-inf'), *(_e.cast(pl.Utf8).str.replace(r'\.0$', '') for _e in _edges), pl.lit('inf')]
_labels = [pl.format('({}, {}]', _a, _b) for _a, _b in zip(_text, _text[1:])]
_bins = pl.when(_x.is_nan()).then(None)
for _e, _label in zip(_edges, _labels):
    _bins = _bins.when(_x <= _e).then(_label)
df_2 = df_1.with_columns(_bins.when(_x.is_not_null()).then(_labels[-1]).alias('amount_band'))
```

## Tips & common mistakes

- **`equalwidth` vs `quantile`:** equal-width splits the value range into equal
  spans (uneven counts); quantile splits into equal-sized groups (uneven spans).
- **How quantile edges work:** the edges are the 1/`bins`, 2/`bins`, …
  quantiles of the non-null values, and the lowest and highest bins are open
  ended. A value equal to an edge goes into the lower bin. When ties make two
  edges equal, the bin between them stays empty and the other bins keep their
  labels, so a label can go unused. A column whose values are all equal lands
  in the first bin. Nulls stay null, and Polars treats NaN as null. Both
  engines and both exports put every row in the same bin.
- **Infinite values:** equal-width binning fails on a column with an infinite
  value. Quantile binning fails when an infinite value makes an edge undefined.
- **A single repeated value** binned by equal width lands in the middle bin:
  both engines widen the range by 0.1% first, like pandas' `cut`.
- **Custom `labels` must match the bin count** (one label per bin); the node
  rejects any other count before it runs.
- **Default labels show the bin edges** and each engine formats them its own
  way, for example `(-inf, 100.0]` on pandas and `(-inf, 100]` on Polars. Set
  `labels` when a later step depends on the text.
- The result is a text/category column; feed it into
  [Group by + aggregate](./group-by-aggregate.md) to count per band.

## See also

- [Round numbers](./round-numbers.md) · [Conditional column](./conditional-column.md)
