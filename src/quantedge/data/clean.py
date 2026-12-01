import pandas as pd

data = pd.read_csv(
    "data/raw/RELIANCE.NS.csv"
)

print(data.head())
print(data.isnull().sum())
print(data.duplicated().sum())
print(data.describe())