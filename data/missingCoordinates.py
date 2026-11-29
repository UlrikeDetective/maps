import time
import pandas as pd
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

# 1. Load the dataset
df = pd.read_csv("worldpopulationreview.csv")

# 2. Fix the malformed longitude for Bursa (row 129) and convert to float
df["longitude"] = (
    df["longitude"]
    .astype(str)
    .str.replace(r"-\s+", "", regex=True)
    .astype(float)
)

# 3. Initialize geocoder with a 1-second delay to respect Nominatim rate limits
geolocator = Nominatim(user_agent="city_coords_filler")
geocode = RateLimiter(geolocator.geocode, min_delay_seconds=1.1)


# 4. Fill missing coordinates
def get_coords(row):
    if pd.notnull(row["latitude"]) and pd.notnull(row["longitude"]):
        return row["latitude"], row["longitude"]

    query = f"{row['city']}, {row['country']}"
    try:
        location = geocode(query)
        if location:
            return round(location.latitude, 4), round(location.longitude, 4)
    except Exception as e:
        print(f"Error geocoding {query}: {e}")
    return None, None


# Apply to missing rows (takes ~12-13 minutes for 706 rows due to 1s rate limit)
missing_mask = df["latitude"].isnull() | df["longitude"].isnull()
results = df[missing_mask].apply(get_coords, axis=1)

df.loc[missing_mask, "latitude"] = [res[0] for res in results]
df.loc[missing_mask, "longitude"] = [res[1] for res in results]

# 5. Save the updated CSV
df.to_csv("worldpopulationreview_updated.csv", index=False)
print("Done! Remaining missing values:\n", df.isnull().sum())