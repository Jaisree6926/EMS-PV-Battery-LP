"""Data diagnostics behind Section III / VII-D: battery sign convention, depleted-battery periods, idle days, low-load days."""
import numpy as np, pandas as pd
from ems_project import *
df = load_data(); days = make_days(df)
m = df.copy(); m["dE"] = m.groupby("day").DELTA_ESS.diff(); m["dSOC"] = m.groupby("day").SOC_REAL.diff(); m = m.dropna(subset=["dE"])
mid = m[(m.SOC_REAL > 0.5) & (m.SOC_REAL < 99.5) & (m.dSOC.abs() > 1e-9)]
full = m[m.SOC_REAL >= 99.99]; empty = df[df.SOC_REAL <= 0.01]
D = {}
D["samples_total"] = len(df)
D["sign_test_samples (mid-range SOC, SOC changing)"] = len(mid)
D["sign_test_corr(dE,P_BAT)"] = round(float(np.corrcoef(mid.dE, mid.P_BAT)[0, 1]), 4)
D["sign_test_same_sign_share"] = round(float((np.sign(mid.dE) == np.sign(mid.P_BAT)).mean()), 4)
D["sign_test_slope_dE_vs_PBAT_per_min"] = round(float(np.polyfit(mid.P_BAT / 60, mid.dE, 1)[0]), 4)
D["samples_at_SOC100"] = len(full); D["share_of_SOC100_with_|P_BAT|<=0.05kW"] = round(float((full.P_BAT.abs() <= 0.05).mean()), 3)
D["balance_max_abs_residual_kW (LOAD-(PV-BAT-GRID))"] = float((df.LOAD - (df.P_PV - df.P_BAT - df.P_GRID)).abs().max())
D["export_share_P_GRID>0"] = round(float((df.P_GRID > 0).mean()), 3)
D["SOC0_samples"] = len(empty); D["SOC0_share_%"] = round(100 * len(empty) / len(df), 1); D["SOC0_days"] = int(empty.day.nunique())
D["SOC0_share_with_|P_BAT|<=0.05kW_%"] = round(100 * float((empty.P_BAT.abs() <= 0.05).mean()), 1)
s = (df.SOC_REAL <= 0.01).astype(int).values; ch = np.diff(np.r_[0, s, 0]); L = np.where(ch == -1)[0] - np.where(ch == 1)[0]
D["SOC0_episodes"] = len(L); D["SOC0_share_in_episodes>=60min_%"] = round(100 * L[L >= 60].sum() / L.sum(), 1)
w = np.arange(480, 960); idle = [d for d in days if (d["load"][w] == 0).mean() >= 0.95]; work = [d for d in days if d not in idle]
z_all = sum((d["load"][w] == 0).sum() for d in days); z_idle = sum((d["load"][w] == 0).sum() for d in idle)
D["daytime_zero_load_share_%"] = round(100 * z_all / (len(days) * len(w)), 1)
D["near_idle_days (>=95% zero daytime load)"] = len(idle)
D["near_idle_days_weekend"] = sum(d["day"].dayofweek >= 5 for d in idle)
D["near_idle_mean_daily_load_kWh"] = round(float(np.mean([d["load"].sum() * DT for d in idle])), 1)
D["other_days_mean_daily_load_kWh"] = round(float(np.mean([d["load"].sum() * DT for d in work])), 1)
D["zero_load_share_on_idle_days_%"] = round(100 * z_idle / z_all, 1)
lead = 0
for d in work:
    z = d["load"][w] == 0; k = 0
    while k < len(z) and z[k]: k += 1
    lead += k
D["zero_load_on_working_days_leading_(late switch-on)_%"] = round(100 * lead / (z_all - z_idle), 1)
ds = pd.read_csv(f"{OUT}/table_daily_savings.csv")
D["daily_saving_vs_load_corr"] = round(float(np.corrcoef(ds.saving, ds.load_kWh)[0, 1]), 3)
lo, hi = ds[ds.load_kWh < 60], ds[ds.load_kWh >= 60]
D["days_load<60kWh"] = len(lo); D["mean_saving_days_load<60kWh_cu"] = round(float(lo.saving.mean()), 1)
D["days_load>=60kWh"] = len(hi); D["mean_saving_days_load>=60kWh_cu"] = round(float(hi.saving.mean()), 1)
zd = ds[ds.zero_day_frac >= 0.95]; D["near_idle_days_all_losses"] = bool((zd.saving < 0).all()); D["near_idle_mean_saving_cu"] = round(float(zd.saving.mean()), 1)
pd.Series(D).to_csv(f"{OUT}/table_data_diagnostics.csv", header=["value"])
ml = ds.groupby("month").load_kWh.mean().round(1); ml.to_csv(f"{OUT}/table_monthly_mean_load.csv")
print(pd.Series(D).to_string()); print(ml.to_dict())
