# ARIA v4.0 路網可及性評估專案 (Network Accessibility Project)

本儲存庫包含了第七週作業：ARIA v4.0 (The Accessible Auditor) 的分析邏輯與最終產出結果。

## 核心概念與空間分析方法
本專案的核心概念是在極端氣候現象下（如：鳳凰颱風的極端降雨），評估花蓮市境內緊急救援路網的韌性，並具體呈現路段崩潰與緊急收容所被孤立的情況。

系統底層整合了這幾類進階的空間分析方法：
1. **拓樸擷取與中心性診斷 (Topology Extraction & Centrality Diagnosis)**：借助 `OSMnx` 抓取出精確的實體道路圖台，並透過 `NetworkX` 建構拓樸關係。隨後計算 **介數中心性 (Betweenness Centrality)**，以數學方式精準找出花蓮市路網中最容易成為交通瓶頸的前 5 大關鍵路口，並結合地形極端風險點位加註危險等級。
2. **網格-向量空間疊合與動態抗阻 (Raster-Vector Spatial Alignment)**：使用 `Rasterio` 對 `kriging_rainfall.tif` 降雨網格資料進行空間抽樣 (Spatial Sampling)。我們針對每一條路段的中點讀取當地降雨量，並設定對應的壅塞係數 (Congestion Factor, CF)，動態且精準地提高車輛在該惡劣路段的行駛時間成本 (Travel Time Penalty)。
3. **等時圈與凹包渲染 (Ego-Graph Isochrone Mapping & Concave Hulls)**：以避難所作為起點，運用 NetworkX 的 Ego-Graph (自我中心圖) 搜尋在 5 分鐘及 10 分鐘內可駛達的路網範圍。隨後藉由 Shapely 的 **Concave Hull (凹包)** 演算法將這些端點轉換為多邊形 (Polygons)，藉此圖像化並算出災前基準與災後極端豪雨間，救援可及性面積的精確「萎縮率 (Shrinkage Ratio)」。

---

## AI 診斷日誌 (AI Diagnostic Log)
在 ARIA v4.0 開發過程中，我們遇到了數個空間資料處裡的盲點與挑戰。以下是我們協作 Debug 的完整歷程紀錄（使用者的洞察提問與我的技術解法）：

### 1. 穩健的路網邊界擷取 (OSMnx Bounding Constraints)
- **使用者的提問**：直接用 `graph_from_place('Hualien City')` 常常會遇到 Nominatim Timeout 或抓不到正確的涵蓋路網怎麼辦？
- **AI 的解法**：我放棄了文字地點檢索，改透過 GeoPandas 讀取官方的 `TGOS` 鄉鎮界線 Shapefile。篩選出 `TOWNNAME == '花蓮市'` 的確切行政區多邊形，並將其轉換為 EPSG:4326 原生 `shapely.Polygon` 來餵給 `ox.graph_from_polygon()`。此舉不僅 100% 規避了 Timeout 超時崩潰，更精確包攬了我們要分析的所有境內合法路網。

### 2. Matplotlib 圖例中文字型亂碼 (Mojibake Fix)
- **使用者的提問**：瓶頸點的視覺化輸出圖 `bottlenecks_map.png` 在圖例上的地形風險呈現亂碼。
- **AI 的解法**：Matplotlib 的預設渲染引擎不包含 CJK（中日韓）字元。我在環境設定 `plt.rcParams['font.sans-serif']` 中手動引入了 `Microsoft JhengHei` (微軟正黑體)，以確保「極高風險」等中文屬性能在 Windows 系統上完美正常渲染。

### 3. 等時圈與避難所位置完全無法對上 (Coordinate Misalignment & GraphML Data Types)
- **使用者的提問**：等時圈產生出來的範圍為什麼跟避難所的位置完全錯開對不上？是不是座標系統或投影出問題了？
- **AI 的解法**：這非常敏銳！我診斷出這源於兩個截然不同的地雷疊加在一起：
  1. **空間特徵失焦 (Spatial Leakage)**：原始 `terrain_risk_audit.json` 的避難所清單橫跨全花蓮縣。之前沒有加以過濾直接取 `head(5)`，這導致雖然取了南迴極遠處的避難所座標畫在中，但分析節點卻「就近」咬在了花蓮市網格最邊陲的路口。我們後續加入了 **「空間篩選過濾 (`gpd.sjoin(..., how='inner')`)」** 確保分析的 5 座收容所確切座落於花蓮市內。
  2. **被字串化的圖檔格式 (GraphML Type Striping)**：OSMnx 匯出的 `.graphml` 會將非原生的自訂 Edge 屬性 (`travel_time`) 與節點座標儲存為 `String (字串)` 格式。我們在讀取回來時，原本缺乏強制轉換，導致演算路徑距離及座標產生型別報錯 (TypeError)。後續加入 `edge_dtypes={'travel_time': float}`，確保運算元皆為浮點數後圓滿解決。

### 4. 非常奇怪的變形等時圈與不合理的過短半徑 (Bizarre Isochrone Shapes)
- **使用者的提問**：邊界感覺離避難所太近了，10分鐘怎麼可能只開這麼短？另外這等時圈的覆蓋範圍圖案產出來非常奇怪。
- **AI 的解法**：
  - **有向圖的「死胡同陷阱」**：OSMnx 抓下的原始車用路網是 `MultiDiGraph` (有向圖)。如果避難所的匹配節點剛好落在單行道末端（或因為資料殘缺變成的死胡同），計算駛出的搜尋圈就會算不出去！我們將路徑搜尋底層**全面轉換成無向圖 (`G.to_undirected()`)**，以更如實反映車輛在急難時真實「雙向可驅離」的彈性半徑。
  - **從凸包到凹包 (The "Alpha Shape" Upgrade)**：原先採用的 `convex_hull` (凸包) 演算法會無視路網輪廓，粗暴地把最遠端點連線成大面積死板多邊形，甚至覆蓋到無路的海上。我們改升級使用 Shapely `concave_hull(ratio=0.2)`，使得邊界會貼合著道路放射出去的端點做收束包覆，產出了宛如果凍 / 觸鬚般高度擬真的路網擴散範圍！

### 5. 視覺化比較的重疊混淆 (Color Overlap Confusion)
- **使用者的提問**：圖例上說災前是藍色、災後是紅色，但我只看到一片大小不一的紅色與深紅色階圈圈？
- **AI 的解法**：兩個圖層重疊覆蓋導致藍加紅變成了深紫色，無法明確辨識誰是誰的基準線。為了使報告極致地清楚，我將**「災前(Pre-Disaster)」**調整為純粹的「藍色虛線外框 (Dashed Outline)」不再著色填滿，並讓**「災後(Post-Disaster)」**維持「紅色半透明填滿 (Transparent Red Fill)」。從此災區限縮的程度一目了然！

### 6. Jupyter Notebook 全域變數作用域遺漏 (Scoping Bug in .ipynb Generation)
- **使用者的提問**：轉成 `.ipynb` 後，在整理節點表格那裡竟然報錯了 `KeyError: 'betweenness'`？
- **AI 的解法**：在腳本轉換工具 (`create_ipynb.py`) 做單元切塊時，我不慎把 `ox.graph_to_gdfs` 抽取節點的動作排到了「中心性計算邏輯」的**前一個 Cell**。因此轉換出來的 GeoDataFrame 沒有包含到後面才加上的屬性！我重新調整了 `.ipynb` 生成器的區塊順序，確保 G_proj 附加上 `betweenness` 以後才進行抽出。

---
## 交付檔案清單 (Files Delivered)
- `scripts/ARIA_v4.ipynb`: 詳細記錄完整邏輯分步分析與執行結果的 Jupyter Notebook。
- `scripts/ARIA_v4.py`: 對應的 Python 原生分析運行腳本（Standalone runner）。
- `data/hualien_network.graphml`: 從 OSMnx 抽取並轉換投影至 EPSG:3826 備份下來的路網拓樸。
- `outputs/`: 瓶頸點地圖與等時圈範圍收縮比較之靜態視覺化 PNG 圖檔。
