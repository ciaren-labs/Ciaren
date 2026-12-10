# SPDX-License-Identifier: AGPL-3.0-only
import os

# Ciaren is local-first: MLflow, a dependency, reports usage to its vendor by
# default. Opt out unless the operator chose otherwise.
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
