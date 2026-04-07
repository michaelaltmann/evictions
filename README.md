## Eviction Map for the Twin Cities

[This map](eviction_map.html) is based on data from EvictionLab.org and provides insight into the effect of Metro Surge on the rate of evictions in the Twin Cities.
For each census tract, the map displays a time series graph showing the number of evictions in that tract per week, for each of the last 6 years. You can click on the years in the legend to show or hide the data for a particular year.

To recreate the map locally,

- Download weekly eviction data from

```
curl --output evictions.csv https://evictionlab.org/uploads/minneapolis_weekly_2020_2021.csv
```

- Download the zipped Tiger census tract shape file from https://www.census.gov/cgi-bin/geo/shapefiles/index.php?year=2025&layergroup=Census+Tracts

- Initialize a local python environment

```
python3 -m venv .venv
source .venv/bin/activate
pip install geopandas folium plotly pandas
```

- Run the Python program to generate the HTML file

```
python main.py
```

This project owes a deep debt to EvictionLab for sourcing the data. The python script was created with the help of Claude.ai
