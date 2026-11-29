---
title: Rank ML Features with Feature Importance
description: "Rank a trained model's features in Ciaren by tree importances or linear coefficients, keep the top N, and export runnable pandas or Polars code."
search: feature importance coefficients ranking top n trained model machine learning
---

# Feature Importance: `featureImportance`

Inspect which features a trained tree or linear model uses most.

## What it does

Connect a Train node's purple `model` output to this node's only input,
`model`. It loads the trained artifact and emits an `out` frame containing
`feature_name`, `importance` and `rank`, sorted by decreasing importance.
Ranks start at `1`. It does not accept a data wire or train another model.
An unfitted Classifier/Regressor Model definition has no usable `model_uri`
and cannot provide importances.

Tree estimators supply `feature_importances_`. Linear estimators supply
absolute `coef_` values; multiclass coefficients are averaged in absolute
value across classes. Models with neither attribute, such as KNN or an RBF
SVM, raise an error. When preprocessing expands a category, the result ranks
the transformed features separately rather than combining them into one score.

Names come from fitted preprocessing or the model's feature names. If names
cannot be recovered, runtime uses generic names such as `feature_0`.
Preview passes the model-reference frame through without loading the model
or extracting importance; run the flow to obtain the ranked table.

## Configuration

| Config key | Type | Required | Description |
| --- | --- | --- | --- |
| `top_n` | positive integer or null | No | Default `null`; return every feature, or the first N ranked rows |

A limit greater than the feature count returns every available feature.
Tree importances and absolute linear coefficients have different scales;
coefficients are not automatically normalized. Importance does not establish
causality, and correlated features can share or obscure each other's scores.

## Generated Python code

Download the [customer sample CSV](/samples/ml-classification/customers.csv)
and save it as `customers.csv` beside the script. Run with Ciaren installed and
its ML dependencies available. Both engines use pandas/scikit-learn at the ML
boundary; the Polars export converts back for the CSV output.

The sample has 16 rows. Train/Test Split uses `test_size=0.25` and `seed=42`,
so training sees 12 rows and four distinct rows remain held out. The scripts
fit preprocessing on training rows only. In the editor, Train logs an MLflow
model artifact and consumers load its reference. These exports fit a pipeline
in memory and do not save a model or create an MLflow run.

This example trains a 20-tree random forest on `churn`, using `tenure`,
`monthly_charges` and `support_calls` as features. Train/Test Split is
stratified by `churn`; only the 12 training rows fit the model. The four
held-out rows remain unused in importance extraction. `top_n=2` writes two
ranked rows to `feature-importance.csv`.

The consumer configuration is:

```json
{
  "top_n": 2
}
```

The Train configuration is:

```json
{
  "model_type": "random_forest_classifier",
  "target_column": "churn",
  "feature_columns": [
    "tenure",
    "monthly_charges",
    "support_calls"
  ],
  "hyperparameters": {
    "n_estimators": 20
  },
  "seed": 42
}
```

### pandas

```python
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.preprocessing import StandardScaler

df_customers = pd.read_csv('customers.csv')
df_train, df_test = train_test_split(df_customers, test_size=0.25, random_state=42, stratify=df_customers['churn'])
df_train = df_train.reset_index(drop=True)
df_test = df_test.reset_index(drop=True)
features = ['tenure', 'monthly_charges', 'support_calls']
_numeric = [c for c in features if pd.api.types.is_numeric_dtype(df_train[c])]
_categorical = [c for c in features if c not in _numeric]
_preprocessor = ColumnTransformer([
    ('num', Pipeline([
        ('impute', SimpleImputer(strategy='median')),
        ('scale', StandardScaler()),
    ]), _numeric),
    ('cat', Pipeline([
        ('impute', SimpleImputer(strategy='most_frequent')),
        ('encode', OneHotEncoder(handle_unknown='ignore')),
    ]), _categorical),
])
model = Pipeline([
    ('preprocessor', _preprocessor),
    ('model', RandomForestClassifier(n_estimators=20, random_state=42)),
])
model.fit(df_train[features], df_train['churn'])
_est = model.named_steps.get('model', model) if hasattr(model, 'named_steps') else model
_imp = getattr(_est, 'feature_importances_', None)
if _imp is None:
    _imp = abs(_est.coef_).mean(axis=0) if _est.coef_.ndim > 1 else abs(_est.coef_)
if hasattr(model, 'named_steps') and 'preprocessor' in model.named_steps:
    _raw = [str(c) for c in model[:-1].get_feature_names_out()]
    _names = [next((c[len(p):] for p in ('num__', 'cat__', 'remainder__') if c.startswith(p)), c) for c in _raw]
else:
    _fn = getattr(_est, 'feature_names_in_', None)
    _names = [str(c) for c in _fn] if _fn is not None else [f'feature_{i}' for i in range(len(_imp))]
df_feature_importance = pd.DataFrame({'feature_name': _names, 'importance': _imp}).sort_values('importance', ascending=False).reset_index(drop=True)
df_feature_importance['rank'] = df_feature_importance.index + 1
df_feature_importance = df_feature_importance.head(2)
df_feature_importance.to_csv('feature-importance.csv', index=False)
```

### polars

```python
import polars as pl
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.preprocessing import StandardScaler

df_customers = pl.read_csv('customers.csv')
df_customers_pd = df_customers.to_pandas()
df_train, df_test = train_test_split(df_customers_pd, test_size=0.25, random_state=42, stratify=df_customers_pd['churn'])
df_train = df_train.reset_index(drop=True)
df_test = df_test.reset_index(drop=True)
features = ['tenure', 'monthly_charges', 'support_calls']
_numeric = [c for c in features if pd.api.types.is_numeric_dtype(df_train[c])]
_categorical = [c for c in features if c not in _numeric]
_preprocessor = ColumnTransformer([
    ('num', Pipeline([
        ('impute', SimpleImputer(strategy='median')),
        ('scale', StandardScaler()),
    ]), _numeric),
    ('cat', Pipeline([
        ('impute', SimpleImputer(strategy='most_frequent')),
        ('encode', OneHotEncoder(handle_unknown='ignore')),
    ]), _categorical),
])
model = Pipeline([
    ('preprocessor', _preprocessor),
    ('model', RandomForestClassifier(n_estimators=20, random_state=42)),
])
model.fit(df_train[features], df_train['churn'])
_est = model.named_steps.get('model', model) if hasattr(model, 'named_steps') else model
_imp = getattr(_est, 'feature_importances_', None)
if _imp is None:
    _imp = abs(_est.coef_).mean(axis=0) if _est.coef_.ndim > 1 else abs(_est.coef_)
if hasattr(model, 'named_steps') and 'preprocessor' in model.named_steps:
    _raw = [str(c) for c in model[:-1].get_feature_names_out()]
    _names = [next((c[len(p):] for p in ('num__', 'cat__', 'remainder__') if c.startswith(p)), c) for c in _raw]
else:
    _fn = getattr(_est, 'feature_names_in_', None)
    _names = [str(c) for c in _fn] if _fn is not None else [f'feature_{i}' for i in range(len(_imp))]
df_feature_importance_pd = pd.DataFrame({'feature_name': _names, 'importance': _imp}).sort_values('importance', ascending=False).reset_index(drop=True)
df_feature_importance_pd['rank'] = df_feature_importance_pd.index + 1
df_feature_importance_pd = df_feature_importance_pd.head(2)
df_feature_importance = pl.from_pandas(df_feature_importance_pd)
df_feature_importance.write_csv('feature-importance.csv')
```

## Tips and common mistakes

- Load only trusted artifacts. MLflow and joblib loading can execute Python
  code; path and URI validation do not isolate the model's code.
- Use a trained model with tree importance or linear coefficients. An
  unsupported estimator cannot produce this table merely by adding a model wire.
- A high rank is not a quality score for the model. Use
  [Evaluate](./evaluate.md) on held-out predictions as a separate check.
- In this sample, the first row is `support_calls` with importance `0.4`;
  the second is `tenure` with importance `0.3`. Tied features can change order
  across library versions; do not interpret their ordering as a measured gap.

## See also

- [Predict](./predict.md)
- [Evaluate](./evaluate.md)
- [Select Features](./select-features.md)
- [ML quick start](../guide/ml-quickstart.md)
