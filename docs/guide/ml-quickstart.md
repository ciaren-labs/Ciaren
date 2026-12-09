---
title: Machine Learning Quick Start
description: "Build a churn classifier visually in about 10 minutes with Ciaren's ML nodes: split, train, evaluate, and predict with scikit-learn, tracked in MLflow."
search: machine learning ml train model predict mlflow scikit-learn
layout: doc
---

# Machine Learning Quick Start

Ciaren has nodes for the tabular ML lifecycle built in — clean → split → train
with preprocessing → predict → evaluate — on the same drag-and-drop
canvas. Models are tracked with [MLflow](https://mlflow.org).

This guide builds a churn classifier in about 10 minutes.

![Ciaren editor — Drop Nulls and Remove Duplicates cleaning nodes feeding a Train/Test Split, Train Regressor, Predict, and Evaluate ML pipeline in the same flow](/screenshots/editor-clean-and-ml.png)

## Prerequisites

None — a plain `pip install ciaren` already includes scikit-learn, MLflow, and
joblib, so the **Machine Learning** palette is there from the start. The only
optional piece is gradient boosting:

```bash
pip install "ciaren[ml]"     # adds XGBoost and LightGBM model choices
```

`ciaren init` provisions a local MLflow store (`./mlruns`) and enables ML by
default. To point at an existing MLflow server, either set the env var:

```bash
CIAREN_MLFLOW_TRACKING_URI=http://your-mlflow:5000   # or sqlite:///./mlflow.db
```

…or edit the built-in **Local MLflow** connection in the **Connections** page
(see below) — the connection is the source of truth and overrides the env var.

Check it's ready with `ciaren check` — you should see `ml: ok`. If it isn't (or
the **Machine Learning** palette section is missing), `CIAREN_ML_ENABLED` was
probably set to `false`, or the install is broken/stripped-down.

### The MLflow connection

When ML is enabled, Ciaren seeds a **Local MLflow** connection (under
**Connections → Experiment tracking**) pointing at `./mlruns`. It works just
like the Local Storage connection: click **Test connection** to verify the
tracking store is reachable, or edit its **Tracking URI** to point at a remote
server (`http://host:5000`), a SQLite store (`sqlite:///mlflow.db`), or another
folder. Every training run and the **ML Models** page read the tracking URI from
this connection, so changing it re-points MLflow everywhere — no restart needed.

With `CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS=true`, MLflow tracking and registry
destinations must use a local folder, a local SQLite store, or an HTTP(S)
endpoint that passes the private-host check. Ciaren disables MLflow HTTP
redirects in this mode. Use the final tracking server URL directly.
This check covers configured tracking and registry endpoints. Artifact locations
returned by those servers and MLflow workspace settings remain subject to the
SDK and your deployment's network policy; this is not an egress firewall.

:::tip Pointing Ciaren at an MLflow you already use
Ciaren is **additive and non-destructive** toward a tracking store — it logs runs
under an experiment named `ciaren` and **never deletes experiments or runs**, and
**Test connection** only reads (it lists one experiment). `ciaren init` likewise
leaves an existing `mlruns` folder untouched rather than overwriting it. Two
things still write into whatever store you point at, so on a **shared** MLflow be
deliberate:

- **Model registration** adds a version under the model **name you choose** — on a
  shared registry, pick a unique or prefixed name so you don't append a version to
  someone else's model of the same name.
- **Aliases** (`@production`, `@staging`) are set/cleared by name too, so an alias
  op targets whatever model carries that name in the registry.

To keep Ciaren's runs fully separate, give it a dedicated
`CIAREN_MLFLOW_TRACKING_URI` (its own folder, a `sqlite:///` store, or a distinct
experiment) rather than sharing your team's tracking server.
:::

## ML pipeline at a glance

<FlowPipeline
  :nodes='[
    {"type":"input","label":"File Input","detail":"churn dataset"},
    {"type":"ml","label":"Train / Test Split","detail":"seed + stratify"},
    {"type":"ml","label":"Train Classifier","detail":"preprocessing + Random Forest → MLflow"},
    {"type":"ml","label":"Predict","detail":"test output + model wire"},
    {"type":"ml","label":"Evaluate","detail":"accuracy, AUC, F1"},
    {"type":"output","label":"File Output","detail":"save metrics"}
  ]'
/>

:::tip Purple model wire
**Train/Test Split** has two output handles: `train` and `test`. The train handle
feeds **Train Classifier** directly. Its bundled preprocessing fits on the training
rows and travels with the model. The test handle feeds the data
input of **Predict** directly. **Train Classifier**'s **model** output connects via
a purple wire to **Predict**'s model input.
:::

## The nodes

Open a flow and expand **Machine Learning** in the node palette:

| Node | What it does |
| --- | --- |
| **[Train / Test Split](../transformations/train-test-split.md)** | Splits rows into `train` and `test` outputs (seed required). |
| **[Scale Features](../transformations/scale-features.md)** | Fit scaling on the incoming frame for exploration. |
| **[Encode Categories](../transformations/encode-categories.md)** | Fit one-hot or ordinal encoding on the incoming frame. |
| **[Select Features](../transformations/select-features.md)** | Keep columns by variance, correlation or top-K relevance. |
| **[Reduce Dimensions](../transformations/reduce-dimensions.md)** | Fit PCA and replace selected numeric columns with components. |
| **[Classifier Model](../transformations/classifier-model.md) / [Regressor Model](../transformations/regressor-model.md)** | Define an unfitted estimator for Cross-Validate. |
| **[Train Classifier](../transformations/train-classifier.md) / [Train Regressor](../transformations/train-regressor.md)** | Fit a final model artifact and log it to MLflow. |
| **[Train Clustering](../transformations/train-clustering.md)** | Fit K-Means, DBSCAN or Agglomerative Clustering; only K-Means supports Predict on new rows. |
| **[Train Dim. Reduction](../transformations/train-dim-reduction.md)** | Save a fitted PCA pipeline; use Reduce Dimensions for a components table in the flow. |
| **[Train Forecaster](../transformations/train-forecaster.md)** | Scaffold with no built-in forecasting estimator; check availability before using it. |
| **[Predict](../transformations/predict.md)** | Score rows with a trained model. |
| **[Evaluate](../transformations/evaluate.md)** | Compute metrics from predictions. |
| **[Feature Importance](../transformations/feature-importance.md)** | Rank which features the model relied on. |
| **[Cross-Validate](../transformations/cross-validate.md)** | Estimate generalization from a Classifier / Regressor Model definition with k-fold, stratified, time-series, group, or other CV strategies. |

::: tip Model definitions vs. trained models
Use **Classifier Model** or **Regressor Model** before **Cross-Validate**. These
nodes only describe the algorithm, target, features, hyperparameters, and
preprocessing; Cross-Validate then fits fresh clones inside each fold.

Use **Train Classifier** or **Train Regressor** after you have chosen a model and
need a final trained artifact for **Predict**, **Feature Importance**, model
registration, or MLflow tracking. Train nodes are intentionally not accepted by
Cross-Validate, because that would train one full-data model and then train fold
models again.
:::

::: tip Keep preprocessing with the trained model
Scale Features and Encode Categories are useful for exploration, but refit on
each input. Independently fitting them on train and test branches changes the
feature representation. For this training flow, configure scaling, imputation
and categorical encoding in Train Classifier's **Advanced → Preprocessing**.
Predict then applies those fitted steps to the raw test rows. Standalone feature
selection and PCA are not added to the model automatically; retain fitted steps
in your own exported pipeline when you need them.
:::

## Build the flow

1. **Input** — drag a **File Input**, set File type to CSV, and pick your dataset
   (it needs a target column, e.g. `churn`).
2. **Train / Test Split** — connect the input. Set a **seed** (required for
   reproducibility) and, for classification, stratify on your target.
3. **Train Classifier** — connect the split's **train** output.
   - Pick a **Model** (grouped by task). Random Forest is a solid default.
   - Choose the **Target column** (`churn`). Empty **Feature columns** uses every
     other column. For the [customer sample](/samples/ml-classification/customers.csv),
     choose `tenure`, `monthly_charges` and `support_calls`, leaving out the ID.
   - Tweak basic hyperparameters inline, or open **Advanced options** for the
     full set, tracking, and preprocessing.
4. **Predict** — connect the split's **test** output to its data input, and the
   Train Classifier's **model** output (the purple wire) to its model input.
5. **Evaluate** — connect Predict. Set the task type and the prediction column
   (`prediction`); choose metrics or accept the defaults.
6. **Output** — connect a **File Output** to Evaluate to save the metrics table.

::: tip Multi-output nodes
Train / Test Split has two outputs (`train`, `test`). Train Classifier emits a
`model` output. Drag from the specific handle you need. The **purple** wire is a
model reference; blue wires are data.
:::

### What travels on a model wire

A model wire never carries the model itself. Train nodes persist the fitted
estimator to **MLflow** and pass a small, typed **model reference** downstream —
the MLflow run/model URI plus the task, model type, target, and feature columns.
That keeps flows serializable and reproducible, and it means loading a model
uses URI validation and artifact-directory confinement for local files. These
checks do not sandbox model code: MLflow and joblib models can execute Python
during loading, so load only artifacts you trust. **Predict** and **Feature Importance** read the
reference and load the artifact themselves; production flows can instead pin a
registry alias URI like `models:/churn@production` directly in Predict's config.

### Models from plugins

Plugins can contribute additional algorithms to the model picker — they appear
in the same dropdown, grouped by task, and train/log/export exactly like the
built-ins (a warning shows if the plugin's library isn't installed). Plugins can
also ship whole custom train nodes whose `model` output feeds Predict like any
other. Try the bundled **MLP Classifier** example from the Plugins page, or see
[ML Model Plugins](/plugins/ml-model-plugins) to build your own.

## Add cross-validation

To estimate generalization before training the final artifact:

1. Add **Classifier Model** or **Regressor Model**.
2. Configure the same model type, target, features, preprocessing, and
   hyperparameters you want to evaluate.
3. Connect the data frame to **Cross-Validate**'s `in` input.
4. Connect the model definition node's `model` output to **Cross-Validate**'s
   `model` input.

Cross-Validate returns one row per fold and can end the flow by itself. After you
pick the best setup, use **Train Classifier** or **Train Regressor** in a final
training flow to create the model artifact used by Predict or registration.

## Run it and read the results

Run the flow, then open the run. The run detail page shows the full DAG with green checkmarks on every node and row counts at each step:

![Running an ML flow — the DAG fills in green with per-node row counts, and selecting the Evaluate node surfaces accuracy, precision, recall and F1](/screenshots/run-ml-pipeline.gif)

Click the **Train Classifier** node to see its **Machine learning** panel:

- training metrics,
- a confusion-matrix heatmap (classification),
- the model URI and MLflow run id,
- a **Register in registry** button to promote the model (name + optional stage).

Click the **Evaluate** node for the held-out test metrics, and **Feature
Importance** (wire it to the model output) for an importance bar chart.

## Use a registered model in production

Once a model is registered, a **Predict** node can reference it directly instead
of a wired model — set its **Model URI** to the alias shown in the Register dialog,
e.g. `models:/churn@production` (MLflow 3 uses `@alias`, not the old `/Stage`
syntax), or a specific version like `models:/churn/1`. Re-pointing the alias to a
new version in MLflow means scheduled prediction flows pick it up automatically,
no flow edits needed.

## Browse your models

The **Models** page (in the top nav, shown only when ML is enabled) is a
dedicated view over everything MLflow tracked:

![ML Models page — registered models with version cards, key metrics, production/staging aliases, and Flow+Run lineage links](/screenshots/models.png)

- **Registered Models** — every registered model with its versions, aliases
  (e.g. `@production`), key metrics, and **lineage links back to the Ciaren
  flow and run** that produced each version.
- **Experiments** — a leaderboard of training runs per experiment, with the
  best value in each metric column highlighted (RMSE/MAE treated as
  lower-is-better) so you can compare runs at a glance:

![ML Models → Experiments tab — leaderboard of training runs ranked by metric, with the champion run highlighted by a trophy icon](/screenshots/models-experiments.png)

## Try the demo flows

With ML enabled (the default), the built-in **Demo** project includes nine
ready-to-run ML flows — the four tutorial flows above (*Iris — Quick
Classifier*, *Iris — Train, Validate & Evaluate*, *House Prices — Regression*,
*Iris — PCA Explore*) plus five more covering cross-validation, KNN with
encoded features, feature selection, and clustering (*Iris — Logistic CV
Report*, *Iris — KNN with Encoded Species*, *House Prices — Feature Selection*,
*House Prices — Customer Segments*, *House Prices — PCA Model*). Boot with
`ciaren serve --run-seed-flows` to run them all once on first start, so the
Runs history and the Models page are populated out of the box.

## Reproducibility & safety

- Every training run records its seed, the graph snapshot, and the dataset
  versions it read, and tags the MLflow run with back-pointers.
- Models are loaded only from MLflow URIs or the artifact directory; pickle files
  are rejected. Hyperparameters are never executed as code.
- A dataset can't be deleted while a **Production** model was trained on it
  (override with care).

## Next steps

- [ML node reference](../transformations/machine-learning.md)
- [Scheduling](./scheduling.md) — retrain on a cron schedule.
- [Engines](./engines.md) — ML steps run on numpy; the rest of the flow keeps
  its chosen engine.
