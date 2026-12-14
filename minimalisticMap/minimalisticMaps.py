from functools import partial
import os
from pathlib import Path
import sys

from dotenv import load_dotenv
import geopandas as gpd
from geopandas.tools import geocode
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim
import matplotlib.pyplot as plt
import networkx as nx
import osmnx as ox

# From OpenStreetMap to Minimalistic City Maps
# How to make minimalistic city maps from OpenStreetMap data
# In this post, I’ll walk through how to download street network data from OpenStreetMap and visualize it with Python. At the heart of the operations lies the OSMnx, GeoPandas and MatPlotLib, so let’s start with importing the necessary libraries.

# Geocoding our City
# We need to select a city that we want to map, and define coordinate reference system to use. In this example, we will also use a buffer to define the area that we later want to retrieve OpenStreetMap data from. Buffering the geocoded coordinates of our city allows us to get an area of interest, and that area will be circular, which gives a nice looking visualization. We can first define our parameters:

# Use command-line argument for city name, default to Rotterdam if not provided
city_name = sys.argv[1] if len(sys.argv) > 1 else "Puerto Viejo de Talamanca, Limón Province, Costa Rica"
buffer = 5000
crs = 3035

city_slug = city_name.split(",")[0].strip().lower().replace(" ", "_")
output_path = Path(f"maps/{city_slug}_map.png")
output_path.parent.mkdir(parents=True, exist_ok=True)

# Next, we can use Nominatim through the geopy library together with partial from functools to geocode the given city name, in our case Amsterdam in the Netherlands.

load_dotenv()

user_agent = os.getenv("NOMINATIM_USER_AGENT")
if not user_agent:
    raise ValueError("Missing NOMINATIM_USER_AGENT in .env or environment variables.")

geolocator = Nominatim(user_agent=user_agent)
geocode_en = RateLimiter(
    partial(geolocator.geocode, language="en"),
    min_delay_seconds=1.1,
    error_wait_seconds=2.0,
)

cities_df = geocode(
    city_name,
    provider="nominatim",
    user_agent=user_agent,
    timeout=10,
)

if cities_df is None or cities_df.empty:
    raise ValueError(f"No geocoding results found for '{city_name}'.")

cities_df = cities_df.to_crs(epsg=crs)
cities_df["buffer"] = cities_df["geometry"].buffer(buffer)
cities_df = cities_df.set_geometry("buffer")
cities_df = cities_df.to_crs(epsg=4326)

# Now, we have a geocoded point based on the city name we provided earlier. What we can do next, is then to buffer around this point, using the buffer variable we defined earlier. This number is the distance in meters that we buffer around the point. We also change the active geometry column to the buffer-column, as this is what we want to use to retrieve data later on. And lastly here, we reproject the GeoDataFrame to work with OSMnx.


# OpenStreetMap data
# Now that we have an area polygon, we can go ahead and use OSMnx to download the road network within that area. In our case, we can download both the networks that are drivable by car and by bikes and then combine them.

drive_graph = ox.graph_from_polygon(cities_df['buffer'].iloc[0], network_type='drive')
# bike_graph = ox.graph_from_polygon(cities_df['buffer'].iloc[0], network_type='bike')
# graph = nx.compose(drive_graph, bike_graph)
graph = drive_graph

nodes, edges = ox.graph_to_gdfs(graph)

# This code creates a graph with OSMnx, one for the drivable network and one for the bikeable network. They are then combined into one graph, before splitting the nodes and edges into separate variables. We can now use the edges to visualize the street network of Amsterdam.

# Visualizing the Street Network
# For the visualization, we can use matplotlib to make a simple plot with the edges visualized with white lines. This plot can now either be saved and taken into a different photo editing program, or you could add a background color using the ax.facecolor setting like below.

output_path.parent.mkdir(parents=True, exist_ok=True)

fig, ax = plt.subplots(figsize=(100, 100))
fig.patch.set_facecolor("#FFFFFF")
edges.plot(ax=ax, color="black", linewidth=4)
ax.set_axis_off()

plt.savefig(output_path, format="png", dpi=150)
plt.close()