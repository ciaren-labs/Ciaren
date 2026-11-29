import polars as pl

df_orders = pl.read_csv('orders.csv')
df_catalog = pl.read_csv('catalog.csv')
df_1 = df_orders.join(df_catalog, on='sku', how='left', suffix='_y', coalesce=True)
df_1_pd = df_1.to_pandas()
df_1_pd = df_1_pd.copy()
df_1_pd['ready_to_fulfill'] = df_1_pd['catalog_status'].astype(str).isin(['active'])
df_1 = pl.from_pandas(df_1_pd)
df_1 = df_1.sort('order_id', nulls_last=True)
df_1.write_csv('audit.csv')
