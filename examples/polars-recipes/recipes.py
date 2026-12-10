"""Five Polars recipes, each with the pandas equivalent and a correctness check.

Run from this folder:
    python recipes.py            (writes data/ and figures/, prints every result)

All data is generated here with a fixed seed, so the output is reproducible.
"""

import datetime as dt
import platform
import sys
import warnings
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import polars as pl
from polars.testing import assert_frame_equal

# Table borders are box-drawing characters; a Windows console defaults to cp1252.
sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).parent
DATA = HERE / "data"
DATA.mkdir(exist_ok=True)
rng = np.random.default_rng(7)


def header(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


print(f"python {platform.python_version()} | polars {pl.__version__} | pandas {pd.__version__}")

# ---------------------------------------------------------------------------
# 1. Split a column by a delimiter
# ---------------------------------------------------------------------------
header("1. Split a column by a delimiter")
stores = pl.DataFrame(
    {
        "store_id": ["S1", "S2", "S3", "S4", "S5"],
        "location": ["EU|Paris", "US|Boston", "EU", None, "US|Austin|TX"],
    }
)

# Polars: splitn keeps everything after the first delimiter in the last piece.
pl_split = stores.with_columns(
    pl.col("location").str.splitn("|", 2).struct.rename_fields(["region", "city"]).alias("parts")
).unnest("parts")
print(pl_split)

# Polars: split_exact drops whatever does not fit into n + 1 pieces.
pl_exact = stores.with_columns(
    pl.col("location").str.split_exact("|", 1).struct.rename_fields(["region", "city"]).alias("parts")
).unnest("parts")
print(pl_exact.filter(pl.col("store_id") == "S5"))

# pandas equivalent of splitn: n counts splits, not pieces.
stores_pd = stores.to_pandas()
stores_pd[["region", "city"]] = stores_pd["location"].str.split("|", n=1, expand=True)
print(stores_pd)

# Check 1: both libraries agree.
assert_frame_equal(pl.from_pandas(stores_pd), pl_split)
print("check: pandas and Polars split results are identical")

# Check 2: find rows where split_exact lost a piece.
lost = stores.filter(pl.col("location").str.count_matches("|", literal=True) > 1)
print(f"check: rows with more pieces than columns: {lost['store_id'].to_list()}")

# One row per piece instead of one column per piece.
pl_rows = stores.with_columns(pl.col("location").str.split("|")).explode("location")
pd_rows = stores.to_pandas().assign(location=lambda d: d["location"].str.split("|")).explode("location")
print(f"split to rows: polars {pl_rows.height} rows, pandas {len(pd_rows)} rows")

# ---------------------------------------------------------------------------
# 2. Long to wide (pivot) and back (unpivot)
# ---------------------------------------------------------------------------
header("2. Long to wide (pivot) and back")
sales = pl.DataFrame(
    {
        "region": ["EU", "EU", "EU", "US", "US", "US", "EU"],
        "month": ["2026-01", "2026-02", "2026-03", "2026-01", "2026-02", "2026-01", "2026-01"],
        "amount": [120, 90, 150, 200, 210, 15, 30],
    }
)  # US/2026-01 and EU/2026-01 appear twice; US/2026-03 is missing.

try:
    sales.pivot(on="month", index="region", values="amount")
except Exception as exc:  # shown on purpose: duplicates need an aggregate function
    print(f"pivot without aggregate_function: {type(exc).__name__}: {str(exc).splitlines()[0]}")

wide_sum = sales.pivot(
    on="month", index="region", values="amount", aggregate_function="sum", sort_columns=True
)
print(wide_sum)  # US/2026-03 never happened, yet it shows 0 (since Polars 1.32)

# Aggregate first, then pivot without an aggregate function: gaps stay null.
wide = (
    sales.group_by("region", "month", maintain_order=True)
    .agg(pl.col("amount").sum())
    .pivot(on="month", index="region", values="amount", sort_columns=True)
)
print(wide)

wide_pd = sales.to_pandas().pivot_table(
    index="region", columns="month", values="amount", aggfunc="sum"
).reset_index()
wide_pd.columns.name = None
print(wide_pd)
print("pandas dtypes:", wide_pd.dtypes.to_dict())

# Check 1: the grand total survives the reshape.
long_total = sales["amount"].sum()
wide_total = wide.select(pl.sum_horizontal(pl.exclude("region"))).to_series().sum()
print(f"check: long total {long_total} == wide total {wide_total}")
assert long_total == wide_total

# Check 2: unpivot gives back the aggregated long table, with no invented cells.
expected = sales.group_by("region", "month").agg(pl.col("amount").sum()).sort("region", "month")


def round_trip(frame):
    return (
        frame.unpivot(index="region", variable_name="month", value_name="amount")
        .drop_nulls("amount")
        .sort("region", "month")
    )


print(f"check: round trip rows, aggregate_function='sum': {round_trip(wide_sum).height} "
      f"(expected {expected.height})")
assert_frame_equal(round_trip(wide), expected)
print(f"check: round trip rows, group_by then pivot: {round_trip(wide).height}; unpivot(pivot(x)) == group_by-sum(x)")

# Check 3: pandas and Polars agree once the pandas floats are cast back.
assert_frame_equal(
    pl.from_pandas(wide_pd).with_columns(pl.exclude("region").cast(pl.Int64)), wide
)
print("check: pandas and Polars pivots are identical after the cast")

# Lazy pivot needs the output columns up front.
lazy_wide = (
    sales.lazy()
    .group_by("region", "month", maintain_order=True)
    .agg(pl.col("amount").sum())
    .pivot(
        on="month",
        on_columns=["2026-01", "2026-02", "2026-03"],
        index="region",
        values="amount",
    )
    .collect()
)
assert_frame_equal(lazy_wide, wide, check_row_order=False)
print("check: LazyFrame.pivot with on_columns == eager pivot")

# ---------------------------------------------------------------------------
# 3. Bin a numeric column
# ---------------------------------------------------------------------------
header("3. Bin a numeric column")
people = pl.DataFrame({"age": rng.integers(0, 91, size=1_000)})
edges = [17, 34, 64]
labels = ["0-17", "18-34", "35-64", "65+"]

binned = people.with_columns(
    pl.col("age").bin_intervals(edges, labels=labels, right_closed=True).alias("band")
)
print(binned.head(5))
print(binned["band"].value_counts(sort=True))

pd_band = pd.cut(
    people["age"].to_pandas(), bins=[-np.inf, *edges, np.inf], labels=labels, right=True
)

# Check: compare every row with pandas.
def mismatches(polars_labels, pandas_labels):
    a = pl.Series(polars_labels).cast(pl.String)
    b = pl.Series(pd.Series(pandas_labels).astype("string"))
    return int((a != b).sum())

n_right = mismatches(binned["band"], pd_band)
n_left = mismatches(people.select(pl.col("age").bin_intervals(edges, labels=labels))["age"], pd_band)
print(f"check: rows in a different band than pandas, right_closed=True: {n_right}")
print(f"check: rows in a different band than pandas, default (left-closed): {n_left}")

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    old = people.select(pl.col("age").cut(edges, labels=labels))
print(f"pl.Expr.cut still runs: {old.height} rows; warning: {caught[0].category.__name__}: {caught[0].message}")
print(f"check: cut vs pandas mismatches: {mismatches(old['age'], pd_band)}")

# Quantile bins: the two libraries define quantiles differently.
spend = pl.DataFrame({"spend": np.round(rng.lognormal(3.0, 1.0, size=1_000), 2)})
pd_q = pd.qcut(spend["spend"].to_pandas(), 4, labels=False)
pl_q = spend.select(pl.col("spend").bin_quantiles(4, labels=False, right_closed=True))["spend"]
n_q = int((pl_q.cast(pl.Int64).to_numpy() != pd_q.to_numpy()).sum())
print("pandas qcut counts:", np.bincount(pd_q.to_numpy()).tolist())
print("polars bin_quantiles counts:", np.bincount(pl_q.to_numpy()).tolist())
print(f"check: quartile assignments that differ from pandas: {n_q} of {spend.height}")

ints = pl.DataFrame({"visits": rng.poisson(3, size=1_000)})
pd_qi = pd.qcut(ints["visits"].to_pandas(), 4, labels=False, duplicates="drop")
pl_qi = ints.select(pl.col("visits").bin_quantiles(4, labels=False, right_closed=True))["visits"]
pl_ri = ints.select(pl.col("visits").bin_ranks(4, labels=False))["visits"]
print("tied integers, pandas qcut(duplicates='drop') counts:", np.bincount(pd_qi.to_numpy()).tolist())
print("tied integers, polars bin_quantiles counts:", np.bincount(pl_qi.to_numpy(), minlength=4).tolist())
print("tied integers, polars bin_ranks counts:", np.bincount(pl_ri.to_numpy(), minlength=4).tolist())

tied_counts = {
    "pandas qcut(4)": np.bincount(pd_qi.to_numpy(), minlength=4),
    "Polars bin_quantiles(4)": np.bincount(pl_qi.to_numpy(), minlength=4),
    "Polars bin_ranks(4)": np.bincount(pl_ri.to_numpy(), minlength=4),
}

# ---------------------------------------------------------------------------
# 4. One-hot encode
# ---------------------------------------------------------------------------
header("4. One-hot encode")
cars = pl.DataFrame({"id": [1, 2, 3, 4, 5], "color": ["red", "blue", None, "red", "green"]})
dummies = cars.to_dummies("color")
print(dummies)

dummies_pd = pd.get_dummies(cars.to_pandas(), columns=["color"], dtype="uint8")
print(dummies_pd)
print("pandas columns:", list(dummies_pd.columns))

# Check 1: exactly one flag per row (the null row included).
row_sums = dummies.select(pl.sum_horizontal(pl.exclude("id")).alias("flags"))["flags"]
print(f"check: flags per row in Polars: {row_sums.to_list()}")
pd_sums = dummies_pd.drop(columns="id").sum(axis=1).tolist()
print(f"check: flags per row in pandas: {pd_sums}")

# Check 2: with dummy_na=True and the same names, pandas matches Polars.
dummies_pd_na = pd.get_dummies(cars.to_pandas(), columns=["color"], dtype="uint8", dummy_na=True)
dummies_pd_na = dummies_pd_na.rename(columns={"color_nan": "color_null"})
assert_frame_equal(pl.from_pandas(dummies_pd_na), dummies, check_column_order=False)
print("check: pandas get_dummies(dummy_na=True) == Polars to_dummies after renaming")

# A fixed category list gives the same columns on any batch, and works lazily.
CATEGORIES = ["blue", "green", "red"]
new_batch = pl.LazyFrame({"id": [6, 7], "color": ["red", "purple"]})
encoded = new_batch.with_columns(
    pl.col("color").eq(c).fill_null(False).cast(pl.UInt8).alias(f"color_{c}") for c in CATEGORIES
).drop("color").collect()
print(encoded)
print(f"to_dummies on the same batch would give: {new_batch.collect().to_dummies('color').columns}")

# ---------------------------------------------------------------------------
# 5. Excel to Parquet
# ---------------------------------------------------------------------------
header("5. Excel to Parquet")
xlsx = DATA / "orders.xlsx"
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "orders"
ws.append(["order_id", "order_date", "zip", "amount"])
for i in range(1, 301):
    amount = "pending" if i == 250 else round(10 + i * 0.37, 2)
    ws.append([i, dt.datetime(2026, 1, 1) + dt.timedelta(days=i % 60), f"0{2100 + i}", amount])
returns = wb.create_sheet("returns")
returns.append(["order_id", "reason"])
for i in (3, 17, 42):
    returns.append([i, "damaged"])
wb.save(xlsx)
print(f"wrote {xlsx.name}: sheet 'orders' 300 rows (row 250 has amount='pending'), sheet 'returns' 3 rows")

# Polars, default schema inference (first 100 rows).
orders = pl.read_excel(xlsx, sheet_name="orders")
print("polars schema:", dict(orders.schema))
print(f"polars nulls in amount: {orders['amount'].null_count()}  <- 'pending' became null")

# Same text inside the first 100 rows (the default infer_schema_length): a String column.
early = DATA / "orders_early_text.xlsx"
wb2 = openpyxl.Workbook()
ws2 = wb2.active
ws2.append(["order_id", "amount"])
for i in range(1, 301):
    ws2.append([i, "pending" if i == 50 else round(10 + i * 0.37, 2)])
wb2.save(early)
print("polars schema, text in row 50:", dict(pl.read_excel(early).schema))

# Polars, read the column as text and convert explicitly.
orders_txt = pl.read_excel(xlsx, sheet_name="orders", schema_overrides={"amount": pl.String})
not_numeric = orders_txt.filter(
    pl.col("amount").is_not_null() & pl.col("amount").cast(pl.Float64, strict=False).is_null()
)
print("check: values that are not numbers:")
print(not_numeric)
clean = orders_txt.with_columns(pl.col("amount").cast(pl.Float64, strict=False))
clean.write_parquet(DATA / "orders_polars.parquet")

# pandas
orders_pd = pd.read_excel(xlsx, sheet_name="orders")
print("pandas dtypes:", orders_pd.dtypes.astype(str).to_dict())
try:
    orders_pd.to_parquet(DATA / "orders_pandas.parquet")
except Exception as exc:  # shown on purpose: the mixed column stops the write
    print(f"pandas to_parquet: {type(exc).__name__}: {exc}")
orders_pd = pd.read_excel(xlsx, sheet_name="orders", dtype={"zip": "string"})
orders_pd["amount"] = pd.to_numeric(orders_pd["amount"], errors="coerce")
orders_pd.to_parquet(DATA / "orders_pandas.parquet", index=False)

# Check: read both Parquet files back and compare with each other.
from_pl = pl.read_parquet(DATA / "orders_polars.parquet")
from_pd = pl.read_parquet(DATA / "orders_pandas.parquet")
print("parquet from polars:", dict(from_pl.schema))
print("parquet from pandas:", dict(from_pd.schema))
assert_frame_equal(
    from_pl, from_pd.with_columns(pl.col("order_date").cast(pl.Date)), check_dtypes=True
)
print(f"check: both Parquet files hold the same {from_pl.height} rows after the date cast")

# All sheets at once: sheet_id=0 returns a dict of DataFrames.
sheets = pl.read_excel(xlsx, sheet_id=0)
for name, frame in sheets.items():
    frame.write_parquet(DATA / f"{name}.parquet")
    print(f"sheet {name!r}: {frame.height} rows -> {name}.parquet")

# ---------------------------------------------------------------------------
# Figure: quartile bins on tied integer data
# ---------------------------------------------------------------------------
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig_dir = HERE / "figures"
fig_dir.mkdir(exist_ok=True)
fig, ax = plt.subplots(figsize=(7, 3.4), dpi=150)
width = 0.26
colors = ["#7f7f7f", "#2a6f97", "#e07a1f"]
for k, (name, counts) in enumerate(tied_counts.items()):
    xs = np.arange(4) + (k - 1) * width
    ax.bar(xs, counts, width=width, label=name, color=colors[k])
    for x, c in zip(xs, counts):
        ax.text(x, c + 6, str(c), ha="center", fontsize=7)
ax.axhline(250, color="black", lw=0.6, ls=":")
ax.set_xticks(range(4), ["bin 0", "bin 1", "bin 2", "bin 3"])
ax.set_ylabel("Rows (of 1,000)")
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False, fontsize=8, loc="upper right")
ax.set_title("Quartile bins on 1,000 Poisson(3) counts (many ties)", fontsize=10, loc="left")
fig.tight_layout()
fig.savefig(fig_dir / "quartile_bins_ties.png")
print("\nwrote figures/quartile_bins_ties.png:", {k: v.tolist() for k, v in tied_counts.items()})
