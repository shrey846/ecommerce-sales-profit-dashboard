# Kaggle E-Commerce Sales & Profit/Loss Predictor

A full-stack, **100% offline-ready** website where you **upload ANY Kaggle E-Commerce CSV** (such as `SampleSuperstore.csv`, Global Superstore, or your own dataset), it **auto-detects columns**, **trains real Machine Learning models LIVE** (`RandomForestClassifier` + `RandomForestRegressor`), and lets you **predict Profit vs Loss** for any custom order — plus explore an interactive analytics dashboard!

---

## Quick Start

```powershell
python app.py
```
Then open: **`http://127.0.0.1:8000`**

### 3 Tabs Inside the Website
1. **Upload Kaggle Dataset & Train ML** — Drag & drop any CSV with `Sales` & `Profit` columns (auto-detects `Discount`, `Quantity`, `Category`, `Sub-Category`, `Region`, `Segment`, `Ship/Payment Mode`, currency `₹/$`, and decimal discounts like `0.2 → 20%`). Shows live **Accuracy, F1, Loss Recall, R², MAE, Confusion Matrix & Top Feature Importances**.
2. **Live Profit / Loss Predictor** — Auto-built input form matching your uploaded CSV's categories! Gives **PROFIT / LOSS verdict**, **Probability bar**, **Exact Predicted Profit/Loss amount**, and **plain-English reasons**.
3. **Sales & Profit Analytics** — Live Region/Category cross-filtering, KPI cards, **Discount Trap chart**, Sub-Category Profit/Loss chart & Top 15 Loss Orders table.

---

## Verified Key Findings (4,000 Orders, 2024–2026)

| Metric | Value |
|---|---|
| Total Orders | **4,000** |
| Total Sales | **₹3.25 Crore** |
| Net Profit | **₹8.86 Lakhs** (`2.73%` margin) |
| Loss-Making Orders | **1,028 orders** (`25.7%`, total loss **-₹19.04 Lakhs**) |
| Low Discount (`≤10%`) Margin | **+11.9%** |
| High Discount (`≥30%`) Margin | **-27.8% (LOSS!)** |
| Top Profit Sub-Category | **Women Clothing (`+₹3.05 Lakhs`)** |
| Biggest Loss Sub-Category | **Smartphones (`-₹3.09 Lakhs`)** |
| Best Region Margin | **North (`+5.1%`)** |
| Worst Region Margin | **East (`-4.9%`)** |
| Return Rate | **7.2%** (`COD: 10.0%` vs `UPI: 6.8%`) |

---

## Project Files
- `app.py` — Local web server (`http://127.0.0.1:8000`)
- `analyze_data.py` — Pandas EDA + JSON + 4 PNG chart generator
- `data/generate_dataset.py` & `data/ecommerce_orders.csv` — 4,000 realistic Indian orders
- `static/index.html` — Interactive Power BI-style dashboard (live filters: Year, Region, Category, Segment)
- `reports/plots/` — 4 high-resolution PNG charts ready for PPT & Report
- `docs/VT_PROJECT_REPORT.md` — Ready-to-submit Vocational Training Report
- `docs/PPT_SLIDES_AND_EASY_SCRIPT.md` — Slide-by-slide PPT text + easy Hindi/Hinglish speaking script + Judge Q&A
