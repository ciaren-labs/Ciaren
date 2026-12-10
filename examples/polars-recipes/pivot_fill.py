import polars as pl
s = pl.DataFrame({"region": ["EU", "EU", "EU", "US", "US", "US", "EU"], "month": ["2026-01", "2026-02", "2026-03", "2026-01", "2026-02", "2026-01", "2026-01"], "amount": [120, 90, 150, 200, 210, 15, 30]})
print(pl.__version__, "sum ->", s.pivot(on="month", index="region", values="amount", aggregate_function="sum", sort_columns=True).row(1))
