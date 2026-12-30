"""Full-stack E-Commerce Sales & Profit/Loss Prediction Website.

Features:
- Accepts ANY Kaggle E-Commerce CSV (e.g., Sample Superstore, Global Superstore,
  or custom CSV with Sales & Profit columns) with smart auto-column detection.
- Trains real scikit-learn models LIVE on upload:
    1. RandomForestClassifier (Profit vs Loss prediction + probability)
    2. RandomForestRegressor  (Exact Profit/Loss amount prediction)
- Falls back cleanly to built-in 4,000-order dataset at startup so the dashboard
  works immediately on http://127.0.0.1:8000.
"""

from __future__ import annotations

import io
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    root_mean_squared_error,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
PLOTS_DIR = ROOT / "reports" / "plots"
DEFAULT_CSV = ROOT / "data" / "ecommerce_orders.csv"

HOST = "127.0.0.1"
PORT = 8000

# In-memory active trained ML session
SESSION: dict = {}


def _clean_col_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def auto_detect_columns(columns: list[str]) -> dict[str, str | None]:
    """Map real Kaggle CSV column names (e.g., Superstore, Amazon) to standard roles."""
    cleaned = {_clean_col_name(c): c for c in columns}

    def pick(candidates: list[str]) -> str | None:
        for cand in candidates:
            if cand in cleaned:
                return cleaned[cand]
        for cand in candidates:
            for k, orig in cleaned.items():
                if cand in k:
                    return orig
        return None

    return {
        "sales": pick(["sales", "netsales", "revenue", "totalamount", "amount", "totalprice"]),
        "profit": pick(["profit", "netprofit", "marginamount", "earnings", "gainloss"]),
        "discount": pick(["discountpct", "discount", "discountpercent", "disc"]),
        "quantity": pick(["quantity", "qty", "units", "count"]),
        "category": pick(["category", "productcategory", "dept"]),
        "sub_category": pick(["subcategory", "subcat", "product", "item", "productname"]),
        "region": pick(["region", "zone", "area", "market"]),
        "segment": pick(["segment", "customersegment", "customertype"]),
        "payment_or_ship": pick(["paymentmode", "shipmode", "payment", "shippingmode"]),
        "order_date": pick(["orderdate", "date", "purchasedate"]),
        "order_id": pick(["orderid", "id", "transactionid"]),
    }


def parse_numeric_series(s: pd.Series) -> pd.Series:
    """Clean strings containing currency symbols, commas, or percent signs."""
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    cleaned = s.astype(str).str.replace(r"[₹$,%\s]", "", regex=True)
    cleaned = cleaned.str.replace(r"^\((.*)\)$", r"-\1", regex=True)  # accounting negatives
    return pd.to_numeric(cleaned, errors="coerce")


def read_csv_smart(raw_bytes: bytes) -> pd.DataFrame:
    """Read Kaggle CSV cleanly across common encodings (utf-8, cp1252, latin-1)."""
    last_err = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            df = pd.read_csv(io.StringIO(text))
            if len(df.columns) >= 2:
                return df
        except Exception as exc:
            last_err = exc
    raise ValueError(f"Could not parse CSV file: {last_err}")


def detect_currency_symbol(raw_df: pd.DataFrame, sales_col: str, col_map: dict) -> str:
    """Guess ₹ vs $ based on dataset values or column clues."""
    sample = raw_df[sales_col].head(30).astype(str).str.cat(sep=" ")
    if "₹" in sample or "inr" in sales_col.lower():
        return "₹"
    if "$" in sample or "usd" in sales_col.lower():
        return "$"
    # Sample Superstore uses US states/dollars; Indian dataset uses city/payment_mode
    lower_cols = " ".join(c.lower() for c in raw_df.columns)
    if "state" in lower_cols and "ship mode" in lower_cols:
        return "$"
    return "₹"


def train_on_dataframe(
    raw_df: pd.DataFrame,
    dataset_name: str,
    override_map: dict[str, str | None] | None = None,
) -> dict:
    """Auto-map columns, clean data, train live ML classifier + regressor, return summary."""
    global SESSION

    detected = auto_detect_columns(list(raw_df.columns))
    if override_map:
        for k, v in override_map.items():
            if v and v in raw_df.columns:
                detected[k] = v

    sales_col = detected.get("sales")
    profit_col = detected.get("profit")
    if not sales_col or not profit_col:
        raise ValueError(
            "CSV must contain both a Sales column and a Profit column "
            f"(detected: sales={sales_col}, profit={profit_col}). "
            f"Available columns: {list(raw_df.columns)}"
        )

    currency = detect_currency_symbol(raw_df, sales_col, detected)

    # Cap large Kaggle files at 25,000 rows for fast live training
    df = raw_df.copy()
    truncated = False
    if len(df) > 25000:
        df = df.sample(n=25000, random_state=42).reset_index(drop=True)
        truncated = True

    work = pd.DataFrame(index=df.index)
    work["sales"] = parse_numeric_series(df[sales_col])
    work["profit"] = parse_numeric_series(df[profit_col])
    work = work.dropna(subset=["sales", "profit"]).copy()
    work = work[work["sales"] > 0].copy()

    if len(work) < 40:
        raise ValueError("Dataset needs at least 40 valid rows with positive Sales and numeric Profit.")

    idx = work.index
    num_features: list[str] = ["sales"]
    cat_features: list[str] = []

    if detected.get("discount"):
        d = parse_numeric_series(df.loc[idx, detected["discount"]]).fillna(0.0)
        # Normalize 0..1 Kaggle Superstore style (e.g. 0.2 -> 20%)
        if d.quantile(0.95) <= 1.0 and d.max() <= 1.0:
            d = d * 100.0
        work["discount_pct"] = d.clip(0, 95)
        num_features.append("discount_pct")
    else:
        work["discount_pct"] = 0.0

    if detected.get("quantity"):
        q = parse_numeric_series(df.loc[idx, detected["quantity"]]).fillna(1.0).clip(1, 100)
        work["quantity"] = q
        num_features.append("quantity")
    else:
        work["quantity"] = 1.0

    for role in ("category", "sub_category", "region", "segment", "payment_or_ship"):
        col = detected.get(role)
        if col and col in df.columns:
            vals = df.loc[idx, col].fillna("Unknown").astype(str).str.strip()
            # Keep top 20 categories to keep OneHot clean & fast
            top_vals = vals.value_counts().head(20).index
            vals = vals.where(vals.isin(top_vals), "Other")
            work[role] = vals
            if vals.nunique() >= 2:
                cat_features.append(role)

    # Extra engineered date features if available
    months = np.full(len(work), 6, dtype=int)
    years = np.full(len(work), 2025, dtype=int)
    if detected.get("order_date") and detected["order_date"] in df.columns:
        dt = pd.to_datetime(df.loc[idx, detected["order_date"]], errors="coerce")
        months = dt.dt.month.fillna(6).astype(int).values
        years = dt.dt.year.fillna(2025).astype(int).values
    work["month"] = months
    work["year"] = years

    # Engineered unit price feature if quantity present
    if "quantity" in num_features:
        work["unit_sales"] = work["sales"] / work["quantity"].clip(lower=1.0)
        num_features.append("unit_sales")

    feature_cols = num_features + cat_features
    X = work[feature_cols].copy()
    y_reg = work["profit"].astype(float).values
    y_cls = (work["profit"].values >= 0).astype(int)  # 1 = PROFIT, 0 = LOSS

    # Check if both classes exist
    if len(np.unique(y_cls)) < 2:
        raise ValueError(
            "All rows in your CSV are exclusively Profit (or all Loss). "
            "Upload a dataset containing both profitable and loss-making orders to train Profit/Loss prediction."
        )

    X_train, X_test, y_cls_tr, y_cls_te, y_reg_tr, y_reg_te = train_test_split(
        X, y_cls, y_reg, test_size=0.20, stratify=y_cls, random_state=42
    )

    pre = ColumnTransformer([
        ("num", StandardScaler(), num_features),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_features),
    ])

    clf_pipe = Pipeline([
        ("prep", pre),
        ("model", RandomForestClassifier(n_estimators=120, max_depth=14, min_samples_leaf=2, class_weight="balanced", random_state=42, n_jobs=-1)),
    ])
    clf_pipe.fit(X_train, y_cls_tr)
    cls_pred = clf_pipe.predict(X_test)

    pre_reg = ColumnTransformer([
        ("num", StandardScaler(), num_features),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_features),
    ])
    reg_pipe = Pipeline([
        ("prep", pre_reg),
        ("model", RandomForestRegressor(n_estimators=120, max_depth=14, min_samples_leaf=2, random_state=42, n_jobs=-1)),
    ])
    reg_pipe.fit(X_train, y_reg_tr)
    reg_pred = reg_pipe.predict(X_test)

    # Also quick baseline LogisticRegression comparison
    pre_lr = ColumnTransformer([
        ("num", StandardScaler(), num_features),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_features),
    ])
    lr_pipe = Pipeline([
        ("prep", pre_lr),
        ("model", LogisticRegression(max_iter=800, class_weight="balanced", random_state=42)),
    ])
    lr_pipe.fit(X_train, y_cls_tr)
    lr_pred = lr_pipe.predict(X_test)

    # Metrics (Class 0 = LOSS is super important to catch!)
    cm = confusion_matrix(y_cls_te, cls_pred, labels=[0, 1])
    tn_loss, fp_loss_as_profit, fn_profit_as_loss, tp_profit = (int(x) for x in cm.ravel())

    cls_metrics = {
        "rf_accuracy": round(float(accuracy_score(y_cls_te, cls_pred)) * 100, 1),
        "rf_f1": round(float(f1_score(y_cls_te, cls_pred, zero_division=0)) * 100, 1),
        "loss_recall": round(float(recall_score(y_cls_te == 0, cls_pred == 0, zero_division=0)) * 100, 1),
        "loss_precision": round(float(precision_score(y_cls_te == 0, cls_pred == 0, zero_division=0)) * 100, 1),
        "lr_accuracy": round(float(accuracy_score(y_cls_te, lr_pred)) * 100, 1),
        "lr_f1": round(float(f1_score(y_cls_te, lr_pred, zero_division=0)) * 100, 1),
        "confusion": {
            "true_loss": tn_loss,
            "missed_loss": fp_loss_as_profit,
            "false_alarm_loss": fn_profit_as_loss,
            "true_profit": tp_profit,
        },
    }
    reg_metrics = {
        "r2": round(float(r2_score(y_reg_te, reg_pred)) * 100, 1),
        "mae": round(float(mean_absolute_error(y_reg_te, reg_pred)), 2),
        "rmse": round(float(root_mean_squared_error(y_reg_te, reg_pred)), 2),
    }

    # Aggregated feature importances
    rf_model = clf_pipe.named_steps["model"]
    fitted_pre = clf_pipe.named_steps["prep"]
    raw_names = fitted_pre.get_feature_names_out()
    imp_map: dict[str, float] = {}
    for rn, val in zip(raw_names, rf_model.feature_importances_):
        clean = rn.replace("num__", "").replace("cat__", "")
        base = clean
        for cf in cat_features:
            if clean.startswith(cf + "_"):
                base = cf
                break
        imp_map[base] = imp_map.get(base, 0.0) + float(val)
    importances = sorted(
        [{"feature": k, "label": k.replace("_", " ").title(), "importance": round(v * 100, 1)} for k, v in imp_map.items()],
        key=lambda d: d["importance"],
        reverse=True,
    )

    # Form schema built dynamically from the dataset
    schema = {
        "numeric": [
            {
                "name": "sales",
                "label": f"Order Sales ({currency})",
                "min": round(float(max(1.0, work["sales"].quantile(0.01))), 2),
                "max": round(float(work["sales"].quantile(0.99)), 2),
                "default": round(float(work["sales"].median()), 2),
            }
        ],
        "categorical": [],
    }
    if "discount_pct" in num_features:
        schema["numeric"].append({
            "name": "discount_pct",
            "label": "Discount (%)",
            "min": 0,
            "max": int(min(90, max(40, round(float(work["discount_pct"].max()))))),
            "default": int(round(float(work["discount_pct"].median()))),
        })
    if "quantity" in num_features:
        schema["numeric"].append({
            "name": "quantity",
            "label": "Quantity",
            "min": 1,
            "max": int(min(20, max(5, round(float(work["quantity"].quantile(0.99)))))),
            "default": int(max(1, round(float(work["quantity"].median())))),
        })

    for cf in cat_features:
        opts = work[cf].value_counts().head(18).index.tolist()
        schema["categorical"].append({
            "name": cf,
            "label": cf.replace("_", " ").title(),
            "options": opts,
            "default": opts[0],
        })

    # Sample presets (2 real profitable, 2 real loss-making rows from dataset!)
    def row_to_preset(row: pd.Series, label: str, kind: str) -> dict:
        vals = {
            "sales": round(float(row["sales"]), 2),
            "discount_pct": round(float(row["discount_pct"]), 1),
            "quantity": int(max(1, round(float(row["quantity"])))),
        }
        for cf in cat_features:
            vals[cf] = str(row[cf])
        return {"label": label, "kind": kind, "actual_profit": round(float(row["profit"]), 2), "values": vals}

    presets = []
    prof_rows = work[work["profit"] > 0].sort_values("profit", ascending=False)
    loss_rows = work[work["profit"] < 0].sort_values("profit", ascending=True)
    if len(prof_rows) >= 1:
        presets.append(row_to_preset(prof_rows.iloc[min(5, len(prof_rows) - 1)], "Profitable Order", "good"))
    if len(prof_rows) >= 10:
        presets.append(row_to_preset(prof_rows.iloc[len(prof_rows) // 2], "Typical Order", "neutral"))
    if len(loss_rows) >= 1:
        presets.append(row_to_preset(loss_rows.iloc[min(4, len(loss_rows) - 1)], "Heavy Loss Order", "bad"))
    if len(loss_rows) >= 10:
        presets.append(row_to_preset(loss_rows.iloc[len(loss_rows) // 2], "Discount Risk Order", "bad"))

    # Compact orders for live analytics tab (up to 4,000 for snappy browser charts)
    dash_df = work.sample(n=min(4000, len(work)), random_state=42) if len(work) > 4000 else work
    orders_out = []
    for i, r in dash_df.iterrows():
        oid = str(df.loc[i, detected["order_id"]]) if detected.get("order_id") and detected["order_id"] in df.columns else f"ROW-{i}"
        orders_out.append({
            "order_id": oid,
            "year": int(r["year"]),
            "month": int(r["month"]),
            "region": str(r["region"]) if "region" in r else "All",
            "category": str(r["category"]) if "category" in r else "General",
            "sub_category": str(r["sub_category"]) if "sub_category" in r else (str(r["category"]) if "category" in r else "Item"),
            "discount_pct": round(float(r["discount_pct"]), 1),
            "sales": round(float(r["sales"]), 2),
            "profit": round(float(r["profit"]), 2),
        })

    tot_sales = float(work["sales"].sum())
    tot_profit = float(work["profit"].sum())
    loss_cnt = int((work["profit"] < 0).sum())
    loss_sum = float(work.loc[work["profit"] < 0, "profit"].sum())

    summary = {
        "dataset_name": dataset_name,
        "truncated_to_25k": truncated,
        "currency": currency,
        "rows_used": int(len(work)),
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "detected_columns": detected,
        "all_columns": list(raw_df.columns),
        "total_sales": round(tot_sales, 2),
        "total_profit": round(tot_profit, 2),
        "margin_pct": round(tot_profit / max(tot_sales, 1e-6) * 100, 1),
        "loss_orders": loss_cnt,
        "loss_pct": round(loss_cnt / len(work) * 100, 1),
        "loss_amount": round(loss_sum, 2),
        "classification": cls_metrics,
        "regression": reg_metrics,
        "feature_importances": importances,
        "schema": schema,
        "presets": presets,
        "orders": orders_out,
    }

    SESSION = {
        "clf": clf_pipe,
        "reg": reg_pipe,
        "num_features": num_features,
        "cat_features": cat_features,
        "feature_cols": feature_cols,
        "currency": currency,
        "summary": summary,
    }
    return summary


def predict_single(payload: dict) -> dict:
    assert SESSION, "Model not initialized"
    row = {}
    for nf in SESSION["num_features"]:
        if nf == "unit_sales":
            s = float(payload.get("sales", 1000))
            q = max(1.0, float(payload.get("quantity", 1)))
            row["unit_sales"] = s / q
        else:
            row[nf] = float(payload.get(nf, 0.0))
    for cf in SESSION["cat_features"]:
        row[cf] = str(payload.get(cf, "Unknown"))

    X_one = pd.DataFrame([row])[SESSION["feature_cols"]]
    probs = SESSION["clf"].predict_proba(X_one)[0]
    loss_prob = float(probs[0]) * 100.0
    profit_prob = float(probs[1]) * 100.0
    pred_class = "PROFIT" if profit_prob >= 50.0 else "LOSS"
    pred_profit = float(SESSION["reg"].predict(X_one)[0])

    # Clear plain-English reason
    reasons = []
    disc = float(payload.get("discount_pct", 0))
    cur = SESSION["currency"]
    if disc >= 30:
        reasons.append(f"Very high discount ({disc:.0f}%) strongly squeezes profit margin.")
    elif disc >= 20:
        reasons.append(f"Elevated discount ({disc:.0f}%) increases risk of loss on thin-margin items.")
    elif disc <= 10:
        reasons.append(f"Low discount ({disc:.0f}%) helps protect healthy profit margins.")

    if pred_class == "LOSS":
        reasons.append(f"ML Regressor expects a net loss around {cur}{pred_profit:,.2f} based on similar historical orders.")
    else:
        reasons.append(f"ML Regressor estimates a net profit around {cur}{pred_profit:,.2f} based on similar orders.")

    return {
        "verdict": pred_class,
        "profit_probability_pct": round(profit_prob, 1),
        "loss_probability_pct": round(loss_prob, 1),
        "predicted_profit": round(pred_profit, 2),
        "currency": cur,
        "dataset_name": SESSION["summary"]["dataset_name"],
        "reasons": reasons,
    }


def load_default_dataset() -> None:
    df = pd.read_csv(DEFAULT_CSV)
    train_on_dataframe(df, "Built-in Indian E-Commerce Dataset (4,000 Orders)")


class AppHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {format % args}", flush=True)

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"error": "Not found"}, 404)
            return
        ctype, _ = mimetypes.guess_type(str(path))
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length > 25 * 1024 * 1024:
            raise ValueError("File/payload too large (max 25 MB).")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send_file(STATIC_DIR / "index.html")
            return
        if path == "/api/dataset-info":
            self._send_json(SESSION["summary"])
            return
        if path == "/api/sample-kaggle-csv":
            self._send_file(DEFAULT_CSV)
            return
        if path.startswith("/plots/"):
            self._send_file(PLOTS_DIR / Path(path.removeprefix("/plots/")).name)
            return
        if path.startswith("/static/"):
            self._send_file(STATIC_DIR / Path(path.removeprefix("/static/")).name)
            return
        self._send_json({"error": f"Not found: {path}"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/train-csv":
                payload = self._read_json()
                csv_text = payload.get("csv_text", "")
                filename = str(payload.get("filename", "Uploaded Kaggle CSV"))
                override = payload.get("column_map")
                if not csv_text or len(csv_text.strip()) < 20:
                    raise ValueError("CSV file is empty or invalid.")
                raw_df = read_csv_smart(csv_text.encode("utf-8"))
                summary = train_on_dataframe(raw_df, filename, override)
                self._send_json(summary)
                return

            if path == "/api/predict":
                payload = self._read_json()
                self._send_json(predict_single(payload))
                return

            if path == "/api/reset-default":
                load_default_dataset()
                self._send_json(SESSION["summary"])
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 400)


def main() -> None:
    print("Training initial default dataset model...", flush=True)
    load_default_dataset()
    server = ThreadingHTTPServer((HOST, PORT), AppHandler)
    print("=" * 60, flush=True)
    print("  Kaggle E-Commerce Profit/Loss Prediction Website", flush=True)
    print(f"  Running live at: http://{HOST}:{PORT}", flush=True)
    print("  Upload ANY Kaggle CSV (Superstore, Amazon, custom)!", flush=True)
    print("=" * 60, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped cleanly.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
