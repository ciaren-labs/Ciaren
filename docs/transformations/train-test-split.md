---
title: Train/Test Split for Model Evaluation
description:
  Split Ciaren data into training and test outputs with a required seed,
  optional stratification and row limits. Includes pandas and Polars scripts.
search: train test split holdout seed stratify classification evaluation sklearn
---

# Train / Test Split: `trainTestSplit`

Reserve separate rows for training and evaluation before fitting a model.

## Use cases

- Hold out a test set for classification or regression.
- Preserve class proportions approximately with stratification.

## What it does

The `in` dataframe becomes two outputs, `train` and `test`. Every row appears in
exactly one output; columns are retained and pandas indexes are reset. Wire
`train` to a train node and `test` to Predict. The seed reproduces the split for
the same input and settings.

At least **10 training rows** must remain. Stratification requires at least two
examples per class, and both subsets must have room for the classes. A
continuous regression target is not a suitable stratification key.

## Configuration

| Config key        | Type           | Required | Description                                                              |
| ----------------- | -------------- | -------- | ------------------------------------------------------------------------ |
| `test_size`       | number         | No       | Fraction strictly between 0 and 1; default `0.2`                         |
| `stratify_column` | string or null | No       | Class column, or null for an unstratified split                          |
| `seed`            | integer        | Yes      | Required by validation; the editor starts at `42`. Booleans are rejected |

## Generated Python code

Download the [customer sample CSV](/samples/ml-classification/customers.csv) and
save it as `customers.csv` beside the script. These are complete exports from
File Input → this node → File Output; additional preparation steps are stated
below.

The 16-row customer sample is split with `test_size: 0.25`, `seed: 42` and
`stratify_column: churn`. The scripts write 12 rows to `train.csv` and four to
`test.csv`; each subset contains both classes.

The node configuration is:

```json
{
  "test_size": 0.25,
  "stratify_column": "churn",
  "seed": 42
}
```

Both flow engines run this ML step through pandas/scikit-learn. The Polars
script includes the actual conversion into pandas and back into Polars.

### pandas

```python
import pandas as pd
from sklearn.model_selection import train_test_split

df_customers = pd.read_csv('customers.csv')
df_train, df_test = train_test_split(df_customers, test_size=0.25, random_state=42, stratify=df_customers['churn'])
df_train = df_train.reset_index(drop=True)
df_test = df_test.reset_index(drop=True)
df_train.to_csv('train.csv', index=False)
df_test.to_csv('test.csv', index=False)
```

### Polars

```python
import polars as pl
from sklearn.model_selection import train_test_split

df_customers = pl.read_csv('customers.csv')
df_customers_pd = df_customers.to_pandas()
df_train_pd, df_test_pd = train_test_split(df_customers_pd, test_size=0.25, random_state=42, stratify=df_customers_pd['churn'])
df_train_pd = df_train_pd.reset_index(drop=True)
df_test_pd = df_test_pd.reset_index(drop=True)
df_train = pl.from_pandas(df_train_pd)
df_test = pl.from_pandas(df_test_pd)
df_train.write_csv('train.csv')
df_test.write_csv('test.csv')
```

## Tips & common mistakes

- Split before fitting scalers, encoders, feature selection or PCA. Never fit a
  transformation on held-out rows.
- Too few rows or a rare class can make a split invalid; reducing test size must
  still leave room for every stratified class.
- Keep the two handles separate. Sending training rows to Evaluate measures
  training performance rather than held-out performance.

## See also

- [ML Quick Start](../guide/ml-quickstart.md)
- [Scale Features](./scale-features.md) ·
  [Encode Categories](./encode-categories.md)
- [Model definitions and cross-validation](./machine-learning.md#model-definition-nodes)
