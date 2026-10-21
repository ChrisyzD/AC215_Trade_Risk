import pandas as pd

df = pd.read_parquet("data/clean/gkg/20261017200000.parquet")
print(df.shape)
print(df.dtypes)

# 只读需要的几列，速度快很多
df = pd.read_parquet(
    "data/clean/gkg/20261017200000.parquet",
    columns=["title", "pub_time", "V2Themes", "V2Tone"],
)

# 一次读整个目录的所有批次，自动拼成一张表
df_all = pd.read_parquet("data/clean/gkg/")
print(df.head())
print(df_all.shape)   # 4 个批次拼起来，约 2700 行

