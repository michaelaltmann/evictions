import geopandas as gpd
import pandas as pd
import folium
from folium import MacroElement
from jinja2 import Template
import json

# ── 1. Load data ──────────────────────────────────────────────────────────────
tracts = gpd.read_file(
    "tl_2025_27_tract.zip!tl_2025_27_tract.shp").to_crs(epsg=4326)
tracts = tracts[tracts["COUNTYFP"].isin(["053", "123"])]

evictions = pd.read_csv("evictions.csv", dtype={"GEOID": str})
evictions["week_date"] = pd.to_datetime(
    evictions["week_date"], format="%Y-%m-%d")
evictions["year"] = evictions["week_date"].dt.isocalendar().year.astype(int)
evictions["week"] = evictions["week_date"].dt.isocalendar().week.astype(int)
tracts["GEOID"] = tracts["GEOID"].astype(str)

# ── 2. Build eviction data as nested dict {geoid: {year: [{week, filings, avg}]}}
eviction_dict = {}
for geoid, tract_df in evictions.groupby("GEOID"):
    eviction_dict[geoid] = {}
    for year, year_df in tract_df.groupby("year"):
        year_df = year_df.sort_values("week")
        eviction_dict[geoid][str(year)] = [
            {"week": int(r.week), "filings": float(
                r.filings_2020), "avg": float(r.filings_avg)}
            for r in year_df.itertuples()
        ]

# ── 3. Choropleth shading ─────────────────────────────────────────────────────
summary = (
    evictions.groupby("GEOID")["filings_2020"]
    .mean()
    .reset_index()
    .rename(columns={"filings_2020": "avg_filings"})
)
tracts = tracts.merge(summary, on="GEOID", how="left")
tracts["avg_filings"] = tracts["avg_filings"].fillna(0)
max_val = tracts["avg_filings"].max()


def fill_color(val):
    if max_val == 0:
        return "#f0f0f0"
    intensity = int(255 * (1 - val / max_val))
    return f"#{255:02x}{intensity:02x}{intensity:02x}"


# Build a style lookup dict keyed by GEOID — passed to JS so styling
# is done in one shared function rather than one closure per tract
style_lookup = {
    row["GEOID"]: {"fillColor": fill_color(
        row["avg_filings"]), "avg": round(row["avg_filings"], 1)}
    for _, row in tracts.iterrows()
}

# ── 4. Build GeoJSON with only the properties we need ────────────────────────
# Slim down the feature properties to just GEOID + avg to keep file size down
geojson_data = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "geometry": row["geometry"].__geo_interface__,
            "properties": {
                "GEOID": row["GEOID"],
                "avg": round(row["avg_filings"], 1)
            }
        }
        for _, row in tracts.iterrows()
    ]
}

# ── 5. Build map ──────────────────────────────────────────────────────────────
m = folium.Map(location=[44.97, -93.27],
               zoom_start=12, tiles="CartoDB positron")

# ── 6. Add the entire tract layer as ONE GeoJson call ────────────────────────
folium.GeoJson(
    data=geojson_data,
    name="Census Tracts",
    # A single style_function — Folium still generates one call but it's
    # one function body, not one closure per tract
    style_function=lambda feat: {
        "fillColor": style_lookup.get(feat["properties"]["GEOID"], {}).get("fillColor", "#f0f0f0"),
        "color": "#555",
        "weight": 0.8,
        "fillOpacity": 0.6,
    },
    highlight_function=lambda feat: {
        "weight": 2.5,
        "color": "#222",
        "fillOpacity": 0.85,
    },
    tooltip=folium.GeoJsonTooltip(
        fields=["GEOID", "avg"],
        aliases=["Tract:", "Avg filings/week:"],
        localize=True,
    ),
).add_to(m)

# ── 7. Inject Plotly, info button, chart panel, all shared JS ─────────────────
eviction_json = json.dumps(eviction_dict)
style_json = json.dumps(style_lookup)

custom_html = f"""
<script src="https://cdn.plot.ly/plotly-2.26.0.min.js"></script>

<!-- ── Info button (top-right) ───────────────────────────────────────────── -->
<div style="
    position: fixed; top: 12px; right: 12px; z-index: 9999;
    font-family: sans-serif;
">
    <button id="info-btn" onclick="EvictionMap.toggleInfo()" title="About this map" style="
        width: 32px; height: 32px; border-radius: 50%;
        background: white; border: 2px solid #aaa;
        font-size: 15px; font-weight: bold; color: #555;
        cursor: pointer; box-shadow: 0 2px 6px rgba(0,0,0,0.2);
        display: flex; align-items: center; justify-content: center;
    ">ℹ</button>

    <div id="info-popup" style="
        display: none;
        position: absolute; top: 40px; right: 0;
        width: 280px; background: white; border-radius: 8px;
        box-shadow: 0 4px 16px rgba(0,0,0,0.2);
        padding: 16px; font-size: 13px; color: #333; line-height: 1.6;
    ">
        <strong style="font-size: 14px;">About this map</strong>
        <hr style="margin: 8px 0; border: none; border-top: 1px solid #eee;">
        <p style="margin: 6px 0;">
            <strong>Author:</strong><br>
            <a href="mailto:michael.altmann@gmail.com" style="color: #4e79a7;">
                michael.altmann@gmail.com
            </a>
        </p>
        <p style="margin: 6px 0;">
            <strong>Eviction data:</strong><br>
            <a href="https://evictionlab.org" target="_blank" style="color: #4e79a7;">
                evictionlab.org
            </a>
        </p>
        <p style="margin: 6px 0;">
            <strong>Geography:</strong><br>
            Census tracts, Hennepin &amp; Ramsey counties, MN
        </p>
        <p style="margin: 6px 0; font-size: 11px; color: #999;">
            Click any tract to view weekly eviction filings by year.
        </p>
    </div>
</div>

<!-- ── Chart panel ───────────────────────────────────────────────────────── -->
<div id="chart-panel" style="
    display: none;
    position: fixed; bottom: 20px; right: 20px;
    height:400px; width: 800px; min-width: 300px; min-height: 200px;
    background: white; border-radius: 8px;
    box-shadow: 0 4px 20px rgba(0,0,0,0.25);
    z-index: 9998; font-family: sans-serif;
    overflow: hidden; resize: both;
">
    <div id="chart-drag-handle" style="
        display: flex; justify-content: space-between; align-items: center;
        padding: 8px 12px; background: #f5f5f5;
        border-bottom: 1px solid #ddd; cursor: grab;
        user-select: none; border-radius: 8px 8px 0 0;
    ">
        <span style="font-size: 11px; color: #aaa; margin-right: 8px;">⠿</span>
        <span id="chart-title" style="font-weight:600; font-size:13px; color:#333; flex:1;"></span>
        <button onclick="EvictionMap.closePanel()" style="
            border:none; background:none; font-size:18px;
            cursor:pointer; color:#888; line-height:1; padding: 0 0 0 8px;
        ">×</button>
    </div>
    <div id="plotly-chart" style="padding:4px; height:calc(100% - 42px); width:calc(100% - 12px);"></div>
</div>

<script>
// ── All eviction data keyed by GEOID ─────────────────────────────────────────
const EvictionData  = {eviction_json};

// ── Shared map module ─────────────────────────────────────────────────────────
const EvictionMap = (() => {{

    const COLORS = {{
        "2019": "#3288BD",
        "2020": "#C701FF", "2021": "#66C2A5", "2022": "#44F544",
        "2023": "#FEE08B", "2024": "#FDAE61", "2025": "#F46D43",
        "2026": "#000000" 
    }};

    // ── Info popup ────────────────────────────────────────────────────────────
    function toggleInfo() {{
        const popup = document.getElementById("info-popup");
        popup.style.display = popup.style.display === "none" ? "block" : "none";
    }}

    // Close info popup when clicking elsewhere
    document.addEventListener("click", e => {{
        const btn   = document.getElementById("info-btn");
        const popup = document.getElementById("info-popup");
        if (popup && btn && !btn.contains(e.target) && !popup.contains(e.target)) {{
            popup.style.display = "none";
        }}
    }});

    // ── Chart traces ─────────────────────────────────────────────────────────
    function buildTraces(geoid) {{
        const tractData = EvictionData[geoid];
        if (!tractData) return [];
        const traces = [];

        for (const [year, rows] of Object.entries(tractData).sort()) {{
            traces.push({{
                x: rows.map(r => r.week),
                y: rows.map(r => r.filings),
                mode: "lines+markers",
                name: year,
                line: {{ color: COLORS[year] || "#aaa", width: 4 }},
                marker: {{ size: 4 }},
                hovertemplate: "Week %{{x}}<br>Filings: %{{y}}<extra>" + year + "</extra>"
            }});
        }}

        const firstYear = Object.values(tractData)[0];
        traces.push({{
            x: firstYear.map(r => r.week),
            y: firstYear.map(r => r.avg),
            mode: "lines",
            name: "Baseline avg",
            line: {{ color: "#999", width: 1.5, dash: "dash" }},
            hovertemplate: "Week %{{x}}<br>Avg: %{{y}}<extra>Baseline</extra>"
        }});

        return traces;
    }}

    function buildLayout() {{
        const panel = document.getElementById("chart-panel");
        return {{
            xaxis: {{ title: "Week of Year", range: [1, 52], dtick: 4 }},
            yaxis: {{ title: "Filings" }},
            legend: {{ orientation: "h", y: -0.28, font: {{ size: 10 }} }},
            margin: {{ l: 45, r: 15, t: 10, b: 80 }},
            height: (panel.offsetHeight || 320) - 42 - 20,
            plot_bgcolor: "white",
            paper_bgcolor: "white"
        }};
    }}

    // ── Show chart, preserving legend toggle state ────────────────────────────
    function showChart(geoid, avgFilings) {{
        const panel    = document.getElementById("chart-panel");
        const chartDiv = document.getElementById("plotly-chart");
        panel.style.display = "block";
        document.getElementById("chart-title").textContent =
            `Tract ${{geoid}} \u2014 avg ${{avgFilings}} filings/week`;

        // Remember which traces are toggled off
        const hiddenNames = new Set();
        if (chartDiv.data) {{
            chartDiv.data.forEach(t => {{
                if (t.visible === "legendonly") hiddenNames.add(t.name);
            }});
        }}

        const traces = buildTraces(geoid);
        traces.forEach(t => {{
            if (hiddenNames.has(t.name)) t.visible = "legendonly";
        }});

        Plotly.react("plotly-chart", traces, buildLayout(), {{responsive: false}});
    }}

    function closePanel() {{
        document.getElementById("chart-panel").style.display = "none";
    }}

    // ── Drag ─────────────────────────────────────────────────────────────────
    function initDrag() {{
        const panel  = document.getElementById("chart-panel");
        const handle = document.getElementById("chart-drag-handle");
        let dragging = false, startX, startY, startLeft, startTop;

        handle.addEventListener("mousedown", e => {{
            if (e.target.tagName === "BUTTON") return;
            dragging = true;
            handle.style.cursor = "grabbing";
            const rect = panel.getBoundingClientRect();
            panel.style.bottom = "auto";
            panel.style.right  = "auto";
            panel.style.top    = rect.top  + "px";
            panel.style.left   = rect.left + "px";
            startX = e.clientX; startY = e.clientY;
            startLeft = rect.left; startTop = rect.top;
            e.preventDefault();
        }});

        document.addEventListener("mousemove", e => {{
            if (!dragging) return;
            panel.style.left = Math.max(0, startLeft + (e.clientX - startX)) + "px";
            panel.style.top  = Math.max(0, startTop  + (e.clientY - startY)) + "px";
        }});

        document.addEventListener("mouseup", () => {{
            if (!dragging) return;
            dragging = false;
            handle.style.cursor = "grab";
        }});
    }}

    // ── Resize ────────────────────────────────────────────────────────────────
    function initResize() {{
        const ro = new ResizeObserver(() => {{
            const panel = document.getElementById("chart-panel");
            if (panel.style.display === "none") return;
            Plotly.relayout("plotly-chart", {{ height: panel.offsetHeight - 42 - 20, width: panel.offsetWidth - 30  }});
        }});
        ro.observe(document.getElementById("chart-panel"));
    }}

    return {{ showChart, closePanel, toggleInfo, initDrag, initResize }};
}})();

document.addEventListener("DOMContentLoaded", () => {{
    EvictionMap.initDrag();
    EvictionMap.initResize();
}});
</script>
"""

m.get_root().html.add_child(folium.Element(custom_html))

# ── 8. Single shared click + hover handler via MacroElement ──────────────────


class ClickHandler(MacroElement):
    def __init__(self):
        super().__init__()
        self._name = "ClickHandler"
        self._template = Template("""
            {% macro script(this, kwargs) %}
            (function waitForMap() {
                const mapDiv = document.querySelector(".folium-map");
                if (!mapDiv || !mapDiv._leaflet_id) { setTimeout(waitForMap, 100); return; }
                const leafletMap = Object.values(window).find(
                    v => v && typeof v.eachLayer === "function" && v._container === mapDiv
                );
                if (!leafletMap) { setTimeout(waitForMap, 100); return; }

                leafletMap.eachLayer(function attach(layer) {
                    if (typeof layer.eachLayer === "function") layer.eachLayer(attach);
                    const props = layer.feature && layer.feature.properties;
                    if (props && props.GEOID) {
                        layer.on("click", function(e) {
                            L.DomEvent.stopPropagation(e);
                            EvictionMap.showChart(props.GEOID, props.avg);
                        });
                    }
                });
            })();
            {% endmacro %}
        """)


m.add_child(ClickHandler())

m.save("eviction_map.html")
print("Done! Open eviction_map.html in your browser.")
