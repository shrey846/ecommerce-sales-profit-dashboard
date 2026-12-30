"""Analyze e-commerce orders, export dashboard JSON, and generate 4 high-DPI PNG charts."""

from __future__ import annotations

import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from data.generate_dataset import DATA_PATH, generate_dataset

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
PLOTS_DIR = ROOT / "reports" / "plots"


def save_charts(df: pd.DataFrame) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "figure.facecolor": "#ffffff",
        "axes.facecolor": "#f8fafc",
        "axes.edgecolor": "#cbd5e1",
        "axes.grid": True,
        "grid.color": "#e2e8f0",
        "grid.linestyle": "--",
        "grid.linewidth": 0.7,
        "font.size": 10,
    })

    # 1. Monthly Sales vs Profit Trend
    monthly = df.groupby("month")[["sales", "profit"]].sum() / 1e5  # ₹ Lakhs
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig, ax1 = plt.subplots(figsize=(11, 4.8))
    x = np.arange(12)
    ax1.bar(x, monthly["sales"].values, color="#3b82f6", alpha=0.82, width=0.62, label="Sales (₹ Lakhs)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(month_names)
    ax1.set_ylabel("Total Sales (₹ Lakhs)", color="#1d4ed8", fontweight="bold")
    ax1.set_title("Monthly Sales vs Profit Trend (Festive Spike in Oct–Nov)")

    ax2 = ax1.twinx()
    ax2.plot(x, monthly["profit"].values, color="#059669", marker="o", linewidth=2.6, label="Profit (₹ Lakhs)")
    ax2.axhline(0, color="#dc2626", linestyle="--", linewidth=1)
    ax2.set_ylabel("Total Profit (₹ Lakhs)", color="#047857", fontweight="bold")
    ax2.grid(False)

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left")
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "01_monthly_sales_profit.png", dpi=160)
    plt.close(fig)

    # 2. Discount vs Average Profit Margin (KILLER BUSINESS INSIGHT!)
    def disc_bucket(d: int) -> str:
        if d == 0:
            return "0%"
        if d <= 10:
            return "1–10%"
        if d <= 20:
            return "11–20%"
        if d <= 30:
            return "21–30%"
        return "31–40%"

    order = ["0%", "1–10%", "11–20%", "21–30%", "31–40%"]
    tmp = df.copy()
    tmp["disc_band"] = tmp["discount_pct"].apply(disc_bucket)
    grp = tmp.groupby("disc_band").agg(sales=("sales", "sum"), profit=("profit", "sum"))
    grp = grp.reindex(order)
    margins = (grp["profit"] / grp["sales"] * 100).values

    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    colors = ["#059669" if m >= 0 else "#dc2626" for m in margins]
    bars = ax.bar(order, margins, color=colors, width=0.58)
    ax.axhline(0, color="#0f172a", linewidth=1.2)
    ax.set_title("Discount Trap: How Heavy Discounts Turn Profit Into Loss!")
    ax.set_xlabel("Discount Band")
    ax.set_ylabel("Profit Margin (%)")
    for b, m in zip(bars, margins):
        offset = 0.8 if m >= 0 else -1.8
        ax.text(b.get_x() + b.get_width() / 2, m + offset, f"{m:.1f}%", ha="center", fontweight="bold", fontsize=9.5)
    ax.set_ylim(min(margins.min() - 6, -10), max(margins.max() + 6, 25))
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "02_discount_vs_profit.png", dpi=160)
    plt.close(fig)

    # 3. Profit/Loss by Sub-Category
    sub_p = (df.groupby("sub_category")["profit"].sum() / 1e5).sort_values()
    fig, ax = plt.subplots(figsize=(10.8, 5.5))
    scols = ["#dc2626" if v < 0 else "#059669" for v in sub_p.values]
    ax.barh(sub_p.index, sub_p.values, color=scols)
    ax.axvline(0, color="#0f172a", linewidth=1.1)
    ax.set_title("Total Profit / Loss by Sub-Category (₹ Lakhs)")
    ax.set_xlabel("Net Profit (₹ Lakhs)")
    ax.set_xlim(min(sub_p.values.min() - 1.15, -3.5), max(sub_p.values.max() + 1.15, 3.5))
    for i, v in enumerate(sub_p.values):
        align = "left" if v >= 0 else "right"
        pad = 0.12 if v >= 0 else -0.12
        ax.text(v + pad, i, f"₹{v:.1f}L", va="center", ha=align, fontsize=8.5, fontweight="bold")
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "03_subcategory_profit_loss.png", dpi=160)
    plt.close(fig)

    # 4. Region Sales & Profit + Return Rate by Payment Mode
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 4.7))
    reg = df.groupby("region")[["sales", "profit"]].sum() / 1e5
    rx = np.arange(len(reg))
    axes[0].bar(rx - 0.19, reg["sales"].values, width=0.36, color="#2563eb", label="Sales (₹L)")
    axes[0].bar(rx + 0.19, reg["profit"].values, width=0.36, color="#059669", label="Profit (₹L)")
    axes[0].set_xticks(rx)
    axes[0].set_xticklabels(reg.index)
    axes[0].set_title("Region-Wise Sales vs Profit (₹ Lakhs)")
    axes[0].legend()

    ret = (df.groupby("payment_mode")["is_returned"].mean() * 100).sort_values()
    rcols = ["#dc2626" if v >= 10 else "#0ea5e9" for v in ret.values]
    axes[1].barh(ret.index, ret.values, color=rcols)
    axes[1].set_title("Order Return Rate by Payment Mode (%)")
    axes[1].set_xlabel("Return Rate (%)")
    for i, v in enumerate(ret.values):
        axes[1].text(v + 0.25, i, f"{v:.1f}%", va="center", fontsize=8.5, fontweight="bold")
    axes[1].set_xlim(0, ret.max() * 1.24)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "04_region_and_returns.png", dpi=160)
    plt.close(fig)


def main() -> None:
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_PATH.exists():
        df = generate_dataset()
        DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(DATA_PATH, index=False)
    else:
        df = pd.read_csv(DATA_PATH)

    save_charts(df)

    # Compact array of orders for instant client-side cross-filtering in browser!
    # Also compute headline verified insights for console + docs.
    records = df[[
        "order_id", "year", "month", "region", "city", "segment",
        "category", "sub_category", "payment_mode", "quantity",
        "discount_pct", "sales", "profit", "is_returned",
    ]].copy()
    records["sales"] = records["sales"].round(0).astype(int)
    records["profit"] = records["profit"].round(0).astype(int)

    payload = {
        "title": "E-Commerce Sales & Profit/Loss Dashboard",
        "total_orders": int(len(df)),
        "orders": records.to_dict(orient="records"),
    }
    out_path = STATIC_DIR / "dashboard_data.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f)

    # Print verified summary insights
    tot_sales = df["sales"].sum()
    tot_profit = df["profit"].sum()
    margin = tot_profit / tot_sales * 100
    loss_cnt = int((df["profit"] < 0).sum())
    loss_sum = df.loc[df["profit"] < 0, "profit"].sum()
    sub_profit = df.groupby("sub_category")["profit"].sum().sort_values()
    reg_margin = (df.groupby("region")["profit"].sum() / df.groupby("region")["sales"].sum() * 100).sort_values()
    cod_ret = df[df["payment_mode"] == "Cash on Delivery"]["is_returned"].mean() * 100
    upi_ret = df[df["payment_mode"] == "UPI"]["is_returned"].mean() * 100
    high_disc = df[df["discount_pct"] >= 30]
    low_disc = df[df["discount_pct"] <= 10]

    print("=== VERIFIED E-COMMERCE ANALYTICS SUMMARY ===")
    print(f"Total Orders:     {len(df):,}")
    print(f"Total Sales:      ₹{tot_sales/1e7:.2f} Cr (₹{tot_sales:,.0f})")
    print(f"Net Profit:       ₹{tot_profit/1e5:.2f} L (Margin: {margin:.2f}%)")
    print(f"Loss Orders:      {loss_cnt:,} ({loss_cnt/len(df)*100:.1f}%) | Total Loss: ₹{loss_sum/1e5:.2f} L")
    print(f"Return Rate:      {df['is_returned'].mean()*100:.1f}% (COD: {cod_ret:.1f}% vs UPI: {upi_ret:.1f}%)")
    print(f"Low Disc (<=10%): Margin {low_disc['profit'].sum()/low_disc['sales'].sum()*100:.1f}%")
    print(f"High Disc (>=30%): Margin {high_disc['profit'].sum()/high_disc['sales'].sum()*100:.1f}%")
    print(f"Top Profit Sub:   {sub_profit.index[-1]} (₹{sub_profit.iloc[-1]/1e5:.2f} L)")
    print(f"Worst Profit Sub: {sub_profit.index[0]} (₹{sub_profit.iloc[0]/1e5:.2f} L)")
    print(f"Best Region Margin:  {reg_margin.index[-1]} ({reg_margin.iloc[-1]:.1f}%)")
    print(f"Worst Region Margin: {reg_margin.index[0]} ({reg_margin.iloc[0]:.1f}%)")
    print(f"\nExported JSON -> {out_path}")
    print(f"Exported 4 charts -> {PLOTS_DIR}")


if __name__ == "__main__":
    main()
