import json

def create_markdown_cell(content):
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": [line + "\n" for line in content.split("\n")[:-1]] + [content.split("\n")[-1]]
    }

def create_code_cell(content):
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [line + "\n" for line in content.split("\n")[:-1]] + [content.split("\n")[-1]]
    }

cells = []

cells.append(create_markdown_cell("""# ARIA v4.0 (The Accessible Auditor)
**Captain's Log:** 初始化環境，並載入所有空間分析需要使用到的套件與設定檔參數。"""))

cells.append(create_code_cell("""import os
import json
import numpy as np
import pandas as pd
import geopandas as gpd
import networkx as nx
import osmnx as ox
import rasterio
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

# 設定字體以支援中文，避免圖例亂碼
plt.rcParams['font.sans-serif'] = ['Microsoft JhengHei', 'PingFang HK', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False

from shapely.geometry import Point
from shapely.ops import unary_union
from dotenv import load_dotenv

# Environment Config
load_dotenv(dotenv_path='../.env')
CF_SLIGHT = float(os.getenv('CONGESTION_CF_SLIGHT', 0.3))
CF_SEVERE = float(os.getenv('CONGESTION_CF_SEVERE', 0.6))
CF_IMPASSABLE = float(os.getenv('CONGESTION_CF_IMPASSABLE', 0.9))
SEARCH_AREA = os.getenv('SEARCH_AREA', '花蓮市')

def log(msg):
    print(f"[Captain's Log]: {msg}")"""))


cells.append(create_markdown_cell("""## 1. 資料讀取 (Data Loading)
**Captain's Log:** 讀取收容所風險資料，建立點位 GeoDataFrame。接著抓取 `$SEARCH_AREA` 行政邊界，並確保採用 TWD97 (EPSG:3826) 以便後續分析。"""))

cells.append(create_code_cell("""log(f"讀取收容所風險資料與 {SEARCH_AREA} 行政邊界...")

with open('../data/terrain_risk_audit.json', 'r', encoding='utf-8') as f:
    shelters_data = json.load(f)

shelter_gdf = gpd.GeoDataFrame(
    shelters_data,
    geometry=[Point(s['longitude'], s['latitude']) for s in shelters_data],
    crs="EPSG:3826"
)

town_shp_path = '../data/鄉(鎮、市、區)界線1140318/TOWN_MOI_1140318.shp'
town_shp = gpd.read_file(town_shp_path)

town = town_shp[town_shp['TOWNNAME'] == SEARCH_AREA].copy()
if len(town) == 0:
    raise ValueError(f"找不到 {SEARCH_AREA} 的資料！請確認 Shapefile 內的名稱。")
    
town_wgs84 = town.to_crs(epsg=4326)
polygon_wgs84 = town_wgs84.geometry.iloc[0]"""))


cells.append(create_markdown_cell("""## 2. 路網擷取與屬性計算 (Network Extraction)
**Captain's Log:** 透過 OSMnx 使用 Polygon 抓取車輛道路 (drive)，並補上 `speed_kph` 與 `travel_time`，後續存為 `hualien_network.graphml` 節省重複抓取時間。"""))

cells.append(create_code_cell("""os.makedirs('../data', exist_ok=True)
os.makedirs('../outputs', exist_ok=True)
graph_path = '../data/hualien_network.graphml'

if os.path.exists(graph_path):
    log("從已存檔的 GraphML 讀取路網 (避免重複下載)...")
    G_proj = ox.load_graphml(graph_path, edge_dtypes={'travel_time': float, 'maxspeed': float, 'speed_kph': float, 'length': float})
else:
    log("透過 OSMnx 從 WGS84 邊界擷取道路網路 (drive)...")
    G = ox.graph_from_polygon(polygon_wgs84, network_type='drive')
    
    # 專案轉換為 EPSG:3826 (臺灣二度分帶)
    G_proj = ox.project_graph(G, to_crs="EPSG:3826")
    
    log("計算每條道路的 travel_time...")
    hwy_speeds = {'primary': 60, 'secondary': 40, 'tertiary': 40, 'residential': 30, 'default': 40}
    
    for u, v, k, data in G_proj.edges(keys=True, data=True):
        if 'maxspeed' not in data:
            hwy = data.get('highway', 'default')
            if isinstance(hwy, list):
                hwy = hwy[0]
            data['maxspeed'] = hwy_speeds.get(hwy, hwy_speeds['default'])
            
        speed_val = data['maxspeed']
        if isinstance(speed_val, list):
            speed_val = speed_val[0]
        try:
            if isinstance(speed_val, str):
                speed_val = float(''.join(c for c in speed_val if c.isdigit() or c == '.'))
            else:
                speed_val = float(speed_val)
        except:
            speed_val = 40.0
        
        data['speed_kph'] = speed_val
        length_m = data.get('length', 1.0)
        speed_m_per_min = (speed_val * 1000) / 60
        data['travel_time'] = length_m / speed_m_per_min
        
        ox.save_graphml(G_proj, graph_path)
    log(f"已順利從 OSM 抓取並儲存到 {graph_path}。")"""))

cells.append(create_markdown_cell("""## 3. 路網瓶頸診斷 (Bottleneck Diagnosis)
**Captain's Log:** 找出前 5 大最繁忙的交通樞紐口（Betweenness Centrality），連結地形風險，並繪製 `bottlenecks_map.png`。"""))

cells.append(create_code_cell("""log("計算之間中心性 (Betweenness Centrality) 尋找瓶頸節點...")
centrality = nx.betweenness_centrality(G_proj, weight='travel_time')
nx.set_node_attributes(G_proj, centrality, 'betweenness')

sorted_nodes = sorted(centrality.items(), key=lambda x: x[1], reverse=True)
top_5 = sorted_nodes[:5]

# 抽出包含 betweenness 的 Geospatial dataframe
nodes_gdf, edges_gdf = ox.graph_to_gdfs(G_proj)
top5_nodes_gdf = nodes_gdf.loc[[n for n, c in top_5]].copy()

log("對瓶頸節點進行空間連接 (Nearest)，附加地形風險...")
top5_with_risk = gpd.sjoin_nearest(top5_nodes_gdf, shelter_gdf, how="left", distance_col="dist_to_shelter")

log("Top 5 瓶頸路口名單：")
bottleneck_info = []
for i, (idx, row) in enumerate(top5_with_risk.iterrows()):
    r_level = row['risk_level'] if 'risk_level' in row else 'Unknown'
    centrality_val = row['betweenness']
    log(f"  排名 {i+1}: 點位ID {idx} | 中心性 {centrality_val:.4f} | 代用地形風險: {r_level}")
    bottleneck_info.append(f"Node {idx} (Risk: {r_level}, Centrality: {centrality_val:.4f})")

# [新增] 視覺化: 匯出靜態瓶頸與路網地圖
log("繪製 Top 5 瓶頸節點分佈圖...")
fig, ax = plt.subplots(figsize=(10, 10))
edges_gdf.plot(ax=ax, linewidth=0.5, edgecolor='#999999', alpha=0.5)

color_map = {'極高風險': '#d62728', '高風險': '#ff7f0e', '中度風險': '#bcbd22', 'Unknown': '#1f77b4'}
colors = top5_with_risk['risk_level'].map(lambda x: color_map.get(x, '#1f77b4')).fillna('#1f77b4')

# 節點大小隨中心性變化 (需放大倍率調整比例)
sizes = (top5_with_risk['betweenness'] / top5_with_risk['betweenness'].max()) * 200 + 50
top5_with_risk.plot(ax=ax, color=colors, markersize=sizes, alpha=0.8, edgecolor='black', zorder=5)

# 圖例
patches = [mpatches.Patch(color=c, label=k) for k, c in color_map.items()]
ax.legend(handles=patches, title="Terrain Risk Level")

ax.set_title("Top 5 Bottleneck Nodes on Road Network", fontsize=15)
ax.axis('off')
bottleneck_out = '../outputs/bottlenecks_map.png'
plt.savefig(bottleneck_out, dpi=300, bbox_inches='tight')
plt.show()
log(f"已匯出圖檔：{bottleneck_out}")"""))

cells.append(create_markdown_cell("""## 4. 動態可及性分析 (Dynamic Accessibility)
**Captain's Log:** 取出降雨量網格 `kriging_rainfall.tif`，根據雨量調整車行時間阻力 `travel_time_adj`。"""))

cells.append(create_code_cell("""def rain_to_congestion(rain_mm):
    if rain_mm < 10: return 0.0
    elif rain_mm < 40: return CF_SLIGHT
    elif rain_mm < 80: return CF_SEVERE
    else: return CF_IMPASSABLE

log("導入 Kriging Rainfall 資料套用動態擁擠路況參數...")
tif_path = '../data/kriging_rainfall.tif'

with rasterio.open(tif_path) as src:
    nodata = src.nodata
    for u, v, k, data in G_proj.edges(keys=True, data=True):
        if 'geometry' in data:
            line = data['geometry']
            pt = line.interpolate(0.5, normalized=True)
            x, y = pt.x, pt.y
        else:
            nu = nodes_gdf.loc[u]
            nv = nodes_gdf.loc[v]
            x = (nu.x + nv.x)/2
            y = (nu.y + nv.y)/2
            
        try:
            val_gen = src.sample([(x, y)])
            rain_val = next(val_gen)[0]
            if rain_val == nodata or np.isnan(rain_val):
                rain_val = 0.0
        except:
            rain_val = 0.0
            
        cf = rain_to_congestion(rain_val)
        data['cf'] = cf
        
        if cf >= 0.9:
            data['travel_time_adj'] = data['travel_time'] * 1000
        else:
            data['travel_time_adj'] = data['travel_time'] / (1.0 - cf)"""))

cells.append(create_markdown_cell("""## 5. 等時圈與收縮率分析 (Isochrones & Shrinkage Ratio)
**Captain's Log:** 取前 5 座位於目標區域的避難所，採用 Concave Hull 計算災前與災後的 5/10 分鐘服務涵蓋面積。為了確保無方向死胡同的陷阱，在此特地將路網轉為無向圖 (`undirected`)。"""))

cells.append(create_code_cell("""log("選定 5 個設施計算災前災後 等時圈並產出收縮表...")

# 從資料中篩選座落於目標區域內的避難所，選出 5 處重點收容所
town_3826 = town.to_crs(epsg=3826)
polygon_3826 = town_3826.geometry.iloc[0]
local_shelters = shelter_gdf[shelter_gdf.geometry.within(polygon_3826)]
if len(local_shelters) >= 5:
    target_shelters = local_shelters.sample(5, random_state=42).copy()
else:
    shelter_gdf['dist_to_city'] = shelter_gdf.geometry.distance(polygon_3826.centroid)
    target_shelters = shelter_gdf.sort_values('dist_to_city').head(5).copy()

def make_iso_poly(G, center_node, travel_time_min, weight_col):
    # 確保有正確解析為數字的weight
    subgraph = nx.ego_graph(G, center_node, radius=travel_time_min, distance=weight_col)
    node_points = [Point(float(data['x']), float(data['y'])) for node, data in subgraph.nodes(data=True)]
    if len(node_points) < 3:
        return 0.0, None
    
    points_series = gpd.GeoSeries(node_points)
    try:
        multipoint = points_series.unary_union
        if hasattr(multipoint, 'concave_hull'):
            poly = multipoint.concave_hull(ratio=0.2)
        else:
            poly = multipoint.convex_hull
        return poly.area / 1e6, poly
    except:
        return 0.0, None

results = []
store_polys = [] # 用來繪圖

# 計算使用無向圖以找出真實延伸半徑
G_un = G_proj.to_undirected()

for idx, row in target_shelters.iterrows():
    try:
        center_node = ox.distance.nearest_nodes(G_un, X=row.geometry.x, Y=row.geometry.y)
        
        a_5_pre, poly_5_pre = make_iso_poly(G_un, center_node, 5, 'travel_time')
        a_10_pre, poly_10_pre = make_iso_poly(G_un, center_node, 10, 'travel_time')
        
        a_5_post, poly_5_post = make_iso_poly(G_un, center_node, 5, 'travel_time_adj')
        a_10_post, poly_10_post = make_iso_poly(G_un, center_node, 10, 'travel_time_adj')
        
        s_5 = (1 - (a_5_post / a_5_pre)) * 100 if a_5_pre > 0 else 0
        s_10 = (1 - (a_10_post / a_10_pre)) * 100 if a_10_pre > 0 else 0
        
        results.append({
            'Facility': row['name'],
            'Pre-Disaster 5min (km2)': round(a_5_pre, 2),
            'Post-Disaster 5min (km2)': round(a_5_post, 2),
            'Shrinkage 5min %': round(s_5, 1),
            'Pre-Disaster 10min (km2)': round(a_10_pre, 2),
            'Post-Disaster 10min (km2)': round(a_10_post, 2),
            'Shrinkage 10min %': round(s_10, 1),
        })
        
        store_polys.append({
            'geom_10_pre': poly_10_pre,
            'geom_10_post': poly_10_post,
            'center': row.geometry
        })
    except Exception as e:
        log(f"無法計算 {row['name']} 的等時圈: {str(e)}")

df_results = pd.DataFrame(results)

from IPython.display import display
display(df_results)"""))

cells.append(create_markdown_cell("""## 6. 等時圈災損比較圖繪製 (Isochrone Visualization)
**Captain's Log:** 繪製比對圖，透過藍色虛線區隔災前原始邊框，而紅色填滿則表現災後退縮的結果。"""))

cells.append(create_code_cell("""log("繪製 等時圈 (10 mins) 災前災後比對圖...")
fig, ax = plt.subplots(figsize=(12, 12))
edges_gdf.plot(ax=ax, linewidth=0.5, edgecolor='#555555', alpha=0.6)  # 加深路網顏色

for item in store_polys:
    if item['geom_10_pre']:
        # 災前：藍色虛線外框 (不填滿，避免顏色重疊變紫色)
        gpd.GeoSeries([item['geom_10_pre']]).plot(ax=ax, color='none', edgecolor='blue', linewidth=2, linestyle='--', alpha=0.8)
    if item['geom_10_post']:
        # 災後：紅色填滿
        gpd.GeoSeries([item['geom_10_post']]).plot(ax=ax, color='red', alpha=0.5, edgecolor='darkred', linewidth=1)
    # 標出收容所
    gpd.GeoSeries([item['center']]).plot(ax=ax, color='black', marker='^', markersize=60, zorder=6)

# 建立圖例
pre_patch = mpatches.Patch(facecolor='none', edgecolor='blue', linewidth=2, linestyle='--', label='Pre-Disaster 10min (Outline)')
post_patch = mpatches.Patch(color='red', alpha=0.5, label='Post-Disaster 10min (Shrunken)')
shelter_marker = plt.Line2D([0], [0], color='w', markerfacecolor='black', marker='^', markersize=10, label='Facility (Shelter)')
ax.legend(handles=[pre_patch, post_patch, shelter_marker], loc='upper right', framealpha=0.9)

ax.set_title("Isochrone Analysis: Before and After Extreme Rainfall (10 mins)", fontsize=15)
ax.axis('off')
iso_out = '../outputs/isochrones_comparison.png'
plt.savefig(iso_out, dpi=300, bbox_inches='tight')
plt.show()
log(f"已匯出圖檔：{iso_out}")"""))

cells.append(create_markdown_cell("""## 7. AI 策略報告提示詞產出 (AI Strategy Briefing)
**Captain's Log:** 準備提供給 AI 支援建議的 Prompt。"""))

cells.append(create_code_cell("""isolated_facilities = df_results[df_results['Shrinkage 10min %'] > 80]['Facility'].tolist()
iso_str = ", ".join(isolated_facilities) if isolated_facilities else "None"

prompt = f\"\"\"You are a transportation advisor at Hualien County Disaster Prevention Command Center.
Below are the road network analysis results from Typhoon Fung-wong (鳳凰颱風):

Top 5 Bottleneck Nodes: {"; ".join(bottleneck_info)}
Accessibility Impact Table:
{df_results.to_string(index=False)}
Isolated Facilities: {iso_str}

In professional disaster-prevention language, please provide:
1. Priority road segments to clear (with reasoning)
2. Alternative rescue methods for isolated areas
3. Resource allocation recommendations\"\"\"

print("\\n[AI Strategy Briefing Prompt] （可以直接複製給 ChatGPT/Gemini）：")
print("=" * 60)
print(prompt)
print("=" * 60)
log("ARIA v4 Notebook 執行完成！")"""))


notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3 (geospatial)",
            "language": "python",
            "name": "python3"
        },
        "language_info": {
            "codemirror_mode": {"name": "ipython", "version": 3},
            "file_extension": ".py",
            "mimetype": "text/x-python",
            "name": "python",
            "nbconvert_exporter": "python",
            "pygments_lexer": "ipython3",
            "version": "3.12.3"
        }
    },
    "nbformat": 4,
    "nbformat_minor": 4
}

with open('ARIA_v4.ipynb', 'w', encoding='utf-8') as f:
    json.dump(notebook, f, ensure_ascii=False, indent=2)

print("Notebook successfully generated at scripts/ARIA_v4.ipynb")
