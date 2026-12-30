"""Generate a realistic Indian E-Commerce Sales & Profit/Loss dataset (4,000 orders).

Covers Years 2024-2026 across 4 Regions (North, South, East, West),
3 Categories (Electronics, Fashion, Home & Office), 12 Sub-Categories,
3 Customer Segments (Consumer, Corporate, Home Office), and realistic
discount-to-profit dynamics where heavy discounts (>25%) often cause losses!
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "ecommerce_orders.csv"

SUBCATEGORIES = [
    # (Category, Sub-Category, Base Price ₹, Base Margin %, Discount Sensitivity)
    ("Electronics", "Smartphones", 18500, 0.14, "high"),
    ("Electronics", "Laptops", 46000, 0.13, "high"),
    ("Electronics", "Headphones", 2400, 0.30, "low"),
    ("Electronics", "Smartwatches", 4200, 0.28, "low"),
    ("Fashion", "Men Clothing", 1450, 0.36, "low"),
    ("Fashion", "Women Clothing", 1750, 0.39, "low"),
    ("Fashion", "Footwear", 2600, 0.29, "med"),
    ("Fashion", "Winter Wear", 3100, 0.24, "med"),
    ("Home & Office", "Furniture", 12500, 0.16, "high"),
    ("Home & Office", "Kitchen Appliances", 3800, 0.22, "med"),
    ("Home & Office", "Office Supplies", 780, 0.42, "low"),
    ("Home & Office", "Decor & Lighting", 1350, 0.34, "low"),
]

REGION_CITIES = {
    "North": ["Delhi", "Jaipur", "Lucknow", "Chandigarh"],
    "South": ["Bengaluru", "Hyderabad", "Chennai", "Kochi"],
    "West": ["Mumbai", "Pune", "Ahmedabad", "Surat"],
    "East": ["Kolkata", "Bhubaneswar", "Patna", "Guwahati"],
}

PAYMENT_MODES = ["UPI", "Credit Card", "Debit Card", "Cash on Delivery", "Net Banking"]
PAYMENT_PROBS = [0.42, 0.21, 0.14, 0.16, 0.07]


def generate_dataset(n_orders: int = 4000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    # Order dates across Jan 2024 - Nov 2026 with festive Q4 (Oct-Nov) spikes
    month_weights = np.array([0.07, 0.065, 0.07, 0.07, 0.075, 0.07, 0.08, 0.085, 0.09, 0.125, 0.115, 0.085])
    month_weights /= month_weights.sum()
    years = rng.choice([2024, 2025, 2026], size=n_orders, p=[0.29, 0.36, 0.35])
    months = rng.choice(np.arange(1, 13), size=n_orders, p=month_weights)
    # Keep 2026 up to Dec 2026 cleanly
    days = rng.integers(1, 29, size=n_orders)
    order_dates = [f"{y:04d}-{m:02d}-{d:02d}" for y, m, d in zip(years, months, days)]

    regions = rng.choice(["West", "South", "North", "East"], size=n_orders, p=[0.30, 0.28, 0.26, 0.16])
    cities = [str(rng.choice(REGION_CITIES[r])) for r in regions]
    segments = rng.choice(["Consumer", "Corporate", "Home Office"], size=n_orders, p=[0.54, 0.29, 0.17])
    payment_modes = rng.choice(PAYMENT_MODES, size=n_orders, p=PAYMENT_PROBS)

    sub_idx = rng.choice(len(SUBCATEGORIES), size=n_orders, p=[
        0.10, 0.05, 0.10, 0.07,
        0.11, 0.12, 0.08, 0.06,
        0.07, 0.08, 0.09, 0.07,
    ])

    cats, subs, quantities, unit_prices, discounts, sales_list, costs_list, profits_list, shipping_list, returned_list = (
        [], [], [], [], [], [], [], [], [], []
    )

    for i, si in enumerate(sub_idx):
        cat, sub, base_p, base_margin, sens = SUBCATEGORIES[si]
        region = regions[i]
        seg = segments[i]
        m = months[i]

        qty = int(rng.choice([1, 2, 3, 4, 5], p=[0.56, 0.24, 0.11, 0.06, 0.03]))
        if cat == "Electronics" and sub in ("Laptops", "Smartphones"):
            qty = int(rng.choice([1, 2], p=[0.85, 0.15]))
        elif sub == "Office Supplies" and seg == "Corporate":
            qty = int(rng.integers(2, 8))

        price = round(float(base_p * rng.uniform(0.84, 1.18)), 2)
        gross = price * qty

        # Realistic discount tiers — heavier during festive Oct/Nov & East/Furniture push!
        if m in (10, 11):
            disc = float(rng.choice([0.05, 0.10, 0.15, 0.20, 0.30, 0.35, 0.40], p=[0.08, 0.16, 0.20, 0.20, 0.16, 0.12, 0.08]))
        elif sub in ("Furniture", "Smartphones", "Laptops") and region == "East":
            disc = float(rng.choice([0.05, 0.10, 0.20, 0.30, 0.35, 0.40], p=[0.10, 0.18, 0.20, 0.22, 0.18, 0.12]))
        else:
            disc = float(rng.choice([0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.35], p=[0.22, 0.20, 0.20, 0.14, 0.10, 0.08, 0.06]))

        net_sales = round(gross * (1.0 - disc), 2)

        # Product COGS is based on ORIGINAL gross price! So big discounts squeeze margin -> LOSS!
        cogs = gross * (1.0 - base_margin) * rng.uniform(0.96, 1.04)

        # Shipping cost (Furniture & East region slightly costlier)
        ship = 45.0 + (260.0 if sub == "Furniture" else 65.0 if cat == "Electronics" else 35.0) * (1.35 if region == "East" else 1.0)
        ship = round(float(ship * rng.uniform(0.85, 1.2)), 2)

        # Returns occur more often in Fashion & Cash on Delivery
        ret_prob = 0.04
        if cat == "Fashion":
            ret_prob += 0.07
        if payment_modes[i] == "Cash on Delivery":
            ret_prob += 0.05
        returned = int(rng.random() < ret_prob)
        return_penalty = round(net_sales * 0.28 + ship, 2) if returned == 1 else 0.0

        total_cost = round(cogs + ship + return_penalty, 2)
        profit = round(net_sales - total_cost, 2)

        cats.append(cat)
        subs.append(sub)
        quantities.append(qty)
        unit_prices.append(price)
        discounts.append(int(round(disc * 100)))
        sales_list.append(net_sales)
        costs_list.append(total_cost)
        profits_list.append(profit)
        shipping_list.append(ship)
        returned_list.append(returned)

    df = pd.DataFrame({
        "order_id": [f"ORD-{10001 + i}" for i in range(n_orders)],
        "order_date": order_dates,
        "year": years,
        "month": months,
        "region": regions,
        "city": cities,
        "segment": segments,
        "category": cats,
        "sub_category": subs,
        "payment_mode": payment_modes,
        "quantity": quantities,
        "unit_price": unit_prices,
        "discount_pct": discounts,
        "sales": sales_list,
        "shipping_cost": shipping_list,
        "total_cost": costs_list,
        "profit": profits_list,
        "is_returned": returned_list,
    })
    df = df.sort_values("order_date").reset_index(drop=True)
    return df


def main() -> None:
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    df = generate_dataset()
    df.to_csv(DATA_PATH, index=False)
    total_sales = df["sales"].sum()
    total_profit = df["profit"].sum()
    loss_orders = int((df["profit"] < 0).sum())
    print(f"Saved {len(df):,} orders to {DATA_PATH}")
    print(f"Total Sales:  ₹{total_sales/1e7:.2f} Cr (₹{total_sales:,.0f})")
    print(f"Total Profit: ₹{total_profit/1e5:.2f} L  (Margin: {total_profit/total_sales*100:.1f}%)")
    print(f"Loss Orders:  {loss_orders:,} ({loss_orders/len(df)*100:.1f}%)")


if __name__ == "__main__":
    main()
