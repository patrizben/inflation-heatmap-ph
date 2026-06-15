import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
import re
from pathlib import Path

# -------------------------------------------------
# 1. PATHS (EDIT ONLY IF YOUR FOLDER NAMES CHANGE)
# -------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"
SHAPE_DIR = DATA_DIR / "PH_Adm2_ProvDists"
REGION_SHAPE_DIR = DATA_DIR / "PH_Adm1_Regions"
OUTPUT_DIR = BASE_DIR / "output"

EXCEL_FILE = DATA_DIR / "2M4ACP23_may25.xlsx"
SHAPEFILE = SHAPE_DIR / "PH_Adm2_ProvDists.shp"
REGION_SHAPEFILE = REGION_SHAPE_DIR / "PH_Adm1_Regions.shp.shp"

OUTPUT_DIR.mkdir(exist_ok=True)

# -------------------------------------------------
# 2. LOAD PSA INFLATION DATA
# -------------------------------------------------
raw = pd.read_excel(EXCEL_FILE, header=None)

raw.columns = ["name", "category", "inflation"]

# Drop rows where name is NaN
raw = raw.dropna(subset=["name"])

# Strip whitespace from name
raw["name"] = raw["name"].astype(str).str.strip()

# -------------------------------------------------
# 3. IDENTIFY PROVINCE ROWS
# -------------------------------------------------

def is_province(row):
    cleaned = row.lstrip('.') .strip()
    if cleaned.startswith("Region"):
        return False
    if cleaned.startswith("City of"):
        return False
    if "City" in cleaned:
        return False
    if cleaned in [
        "PHILIPPINES",
        "Areas Outside National Capital Region (AONCR)"
    ]:
        return False
    # Provinces in PSA tables are usually indented with "...."
    if row.startswith("...."):
        return True
    # Include NCR as a province even when it is shown with two dots
    if cleaned == "National Capital Region (NCR)":
        return True
    return False

raw["is_province"] = raw["name"].apply(is_province)

# Extract province names and inflation values
provinces = raw.loc[raw["is_province"], "name"].copy()
inflation_values = raw.loc[raw["is_province"], "inflation"].values

# Clean province name text
provinces = (
    provinces
    .str.replace(r"^\.+", "", regex=True)   # remove leading dots
    .str.strip()
)

df = pd.DataFrame({
    "province": provinces.values,
    "inflation_apr2026": inflation_values.astype(float)
})

# -------------------------------------------------
# 4. HARMONIZE PROVINCE NAMES (KEY STEP)
# -------------------------------------------------

def normalize_name(s):
    if not isinstance(s, str):
        return ""
    s = s.upper()
    s = re.sub(r"\s*\(CAPITAL\)", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()

df["province_norm"] = df["province"].apply(normalize_name)

# -------------------------------------------------
# 5. LOAD PROVINCE SHAPEFILE
# -------------------------------------------------
gdf = gpd.read_file(SHAPEFILE)

# Inspect once if needed:
# print(gdf.columns)

# Normalize shapefile province names
# (column name  be NAME_2 or ADM2_NAME depending on version)
prov_col = "adm2_en"

gdf["province_norm"] = gdf[prov_col].apply(normalize_name)

# Remove NCR district rows from the province-level layer
# because we will use the region-level NCR polygon instead.
gdf = gdf[gdf["adm1_psgc"] != 1300000000].copy()

# Load region shapefile and extract the NCR polygon
region_gdf = gpd.read_file(REGION_SHAPEFILE)
region_gdf["province_norm"] = region_gdf["adm1_en"].apply(normalize_name)

ncr_region = region_gdf[region_gdf["adm1_psgc"] == 1300000000].copy()
if not ncr_region.empty:
    ncr_region["province_norm"] = normalize_name("National Capital Region (NCR)")
    # Keep only matching columns for concatenation
    cols = [c for c in gdf.columns if c in ncr_region.columns]
    ncr_region = ncr_region[cols]
    gdf = pd.concat([gdf, ncr_region], ignore_index=True)

# -------------------------------------------------
# 6. MERGE
# -------------------------------------------------
merged = gdf.merge(df, on="province_norm", how="left")

# Create label points for provinces and NCR
merged["label_point"] = merged.geometry.representative_point()

# -------------------------------------------------
# 7. PLOT CHOROPLETH
# -------------------------------------------------

def _axes_fraction_from_point(ax, pt):
    x_display, y_display = ax.transData.transform((pt.x, pt.y))
    x_axes, y_axes = ax.transAxes.inverted().transform((x_display, y_display))
    return x_axes, y_axes


def _label_overlaps(bbox, existing_bboxes):
    return any(bbox.overlaps(existing) for existing in existing_bboxes)


def _place_all_labels(fig, ax, merged):
    for idx, row in merged.loc[merged["inflation_apr2026"].notna()].iterrows():
        pt = row["label_point"]
        label_text = row["province"]
        if label_text == "National Capital Region (NCR)":
            label_text = "NCR"
        ax.annotate(
            text=label_text,
            xy=(pt.x, pt.y),
            ha="center",
            va="center",
            fontsize=6,
            color="black",
            bbox={"boxstyle": "round,pad=0.1", "facecolor": "white", "alpha": 0.6, "linewidth": 0}
        )


def _place_ncr_label(ax, merged):
    ncr_row = merged.loc[merged["province_norm"] == "NATIONAL CAPITAL REGION (NCR)"]
    if ncr_row.empty:
        return
    pt = ncr_row.iloc[0]["label_point"]
    ax.annotate(
        text="NCR",
        xy=(pt.x, pt.y),
        ha="center",
        va="center",
        fontsize=10,
        fontweight="bold",
        color="black",
        bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "alpha": 0.75, "linewidth": 0}
    )


def plot_map(label_only_ncr: bool):
    fig, ax = plt.subplots(1, 1, figsize=(14, 16))

    merged.plot(
        column="inflation_apr2026",
        cmap="Reds",
        linewidth=0.4,
        edgecolor="grey",
        legend=True,
        legend_kwds={"label": "YoY Inflation (%) – May 2025", "shrink": 0.6},
        vmin=0,      # <-- add this
        vmax=15,     # <-- add this
        ax=ax
)

    if label_only_ncr:
        _place_ncr_label(ax, merged)
    else:
        _place_all_labels(fig, ax, merged)

    title = "Philippines: Provincial Inflation (YoY, May 2025)"
    if label_only_ncr:
        title += " — NCR only labeled"
    else:
        title += " — all provinces labeled"

    ax.set_title(
        title,
        fontsize=16,
        pad=12
    )

    ax.axis("off")
    plt.tight_layout()

    filename = "inflation_may2025_map_ncr_label.png" if label_only_ncr else "inflation_2025_map_all_labels.png"
    plt.savefig(OUTPUT_DIR / filename, dpi=300, bbox_inches="tight")
    plt.close(fig)

plot_map(label_only_ncr=True)
plot_map(label_only_ncr=False)