import os
import numpy as np
import pandas as pd
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

INPUT_FILE = "worldpopulationreview.csv"
OUTPUT_FILE = "worldpopulationreview_updated.csv"

# 1. Resume from existing output file if available, otherwise load original
if os.path.exists(OUTPUT_FILE):
  print(f"Resuming from existing {OUTPUT_FILE}...")
  df = pd.read_csv(OUTPUT_FILE)
else:
  df = pd.read_csv(INPUT_FILE)
  # Fix the malformed longitude for Bursa (row 129) and convert to float
  df["longitude"] = (
      df["longitude"]
      .astype(str)
      .str.replace(r"-\s+", "", regex=True)
      .replace("nan", np.nan)
      .astype(float)
  )

# Ensure both columns are strictly float64
df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")

# 2. Initialize geocoder with rate limiting
geolocator = Nominatim(user_agent="city_coords_filler", timeout=10)
geocode = RateLimiter(
    geolocator.geocode, min_delay_seconds=1.1, max_retries=2, error_wait_seconds=2.0
)


def fetch_coords(city, country):
  # Clean suffixes like " Metro" if exact query fails
  queries = [f"{city}, {country}"]
  if city.endswith(" Metro"):
    queries.append(f"{city.replace(' Metro', '')}, {country}")

  for query in queries:
    try:
      location = geocode(query)
      if location:
        return round(float(location.latitude), 4), round(
            float(location.longitude), 4
        )
    except Exception as e:
      print(f"Error geocoding {query}: {e}")
  return np.nan, np.nan


# 3. Iterate over missing rows and save checkpoints every 25 rows
missing_indices = df[df["latitude"].isnull() | df["longitude"].isnull()].index
total_missing = len(missing_indices)
print(f"Rows remaining to geocode: {total_missing}")

for count, idx in enumerate(missing_indices, start=1):
  city = df.at[idx, "city"]
  country = df.at[idx, "country"]

  lat, lon = fetch_coords(city, country)
  df.at[idx, "latitude"] = lat
  df.at[idx, "longitude"] = lon

  if count % 25 == 0 or count == total_missing:
    df.to_csv(OUTPUT_FILE, index=False)
    print(f"[{count}/{total_missing}] Saved progress (latest: {city}, {country} -> {lat}, {lon})")

print("\nFinished! Remaining missing values:")
print(df.isnull().sum())