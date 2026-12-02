"""Per-day net-cost saving of the grid-charging LP versus the rule-based baseline (all 255 days); used by data_diagnostics.py."""
import numpy as np, pandas as pd
from ems_project import *

df = load_data(); days = make_days(df); rows = []
hour = np.arange(1440) // 60; daytime = (hour >= 8) & (hour < 16)
for d in days:
    sb, _ = evaluate([d], rule_baseline); sg, _ = evaluate([d], lp_fast, kappa=0.7, grid_charge=True)
    rows.append(dict(day=d["day"], dow=d["day"].dayofweek, month=d["day"].month, load_kWh=d["load"].sum() * DT, pv_kWh=d["pv"].sum() * DT,
                     zero_day_frac=(d["load"][daytime] == 0).mean(), base=sb["net_cost_cu"], lp=sg["net_cost_cu"], saving=sb["net_cost_cu"] - sg["net_cost_cu"], e0=d["e0"]))
pd.DataFrame(rows).round(2).to_csv(f"{OUT}/table_daily_savings.csv", index=False)
print("wrote", f"{OUT}/table_daily_savings.csv", len(rows), "days")
