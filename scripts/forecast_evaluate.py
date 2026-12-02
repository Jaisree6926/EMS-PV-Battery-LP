"""Evaluate the day-ahead planners (run forecast_experiment.py first): comparison table, forecast errors, stress test."""
import pickle, numpy as np, pandas as pd
from ems_project import *
from forecast_experiment import execute, forecast_for

df = load_data(); days = make_days(df)
S = pickle.load(open(f"{OUT}/plans.pkl", "rb")); plans, test_idx = S["plans"], S["test_idx"]; test = [days[i] for i in test_idx]
res = {"rule-based baseline": summarize([day_metrics(d, rule_baseline(d)) for d in test]),
       "hand-written TOU rule": summarize([day_metrics(d, rule_tou(d)) for d in test]),
       "LP PV-only (forecast-free)": summarize([day_metrics(d, lp_fast(d, kappa=0.7, grid_charge=False)) for d in test]),
       "LP grid-charge (forecast-free)": summarize([day_metrics(d, lp_fast(d, kappa=0.7, grid_charge=True)) for d in test])}
for k, lab in [("oracle", "Day-ahead LP, perfect forecast"), ("persist-1d", "Day-ahead LP, previous-day forecast"), ("persist-7d", "Day-ahead LP, same-weekday forecast")]:
    res[lab] = summarize([day_metrics(days[i], execute(days[i], plans[k][i])) for i in test_idx])
t = pd.DataFrame(res).T[["grid_import_kWh", "grid_dependency_%", "pv_utilization_%", "pv_exported_kWh", "battery_throughput_kWh", "grid_cost_cu", "net_cost_cu", "soc_violations"]]
b = t.loc["rule-based baseline", "net_cost_cu"]; t["net_cost_vs_baseline_%"] = 100 * (t.net_cost_cu - b) / b
t.round(2).to_csv(f"{OUT}/table_forecast_comparison.csv"); print(t.round(1).to_string())
rows = []
for k in ["persist-1d", "persist-7d"]:
    ae_pv = ae_l = a_pv = a_l = 0
    for i in test_idx:
        pvf, lf = forecast_for(days, i, k); ae_pv += np.abs(pvf - days[i]["pv"]).sum(); ae_l += np.abs(lf - days[i]["load"]).sum(); a_pv += days[i]["pv"].sum(); a_l += days[i]["load"].sum()
    rows.append(dict(forecast=k, PV_MAE_pct_of_mean=100 * ae_pv / a_pv, load_MAE_pct_of_mean=100 * ae_l / a_l))
pd.DataFrame(rows).set_index("forecast").round(1).to_csv(f"{OUT}/table_forecast_errors.csv")
srows = []
for kind in ["pv_drop", "load_spike", "both"]:
    acc = {}
    for seed in range(5):
        pt = perturb(test, kind, seed=seed)
        for lab, fn in [("rule-based baseline", lambda d, i: rule_baseline(d)), ("LP grid-charge (forecast-free)", lambda d, i: lp_fast(d, kappa=0.7, grid_charge=True)),
                        ("Day-ahead LP, forecast of unperturbed day", lambda d, i: execute(d, plans["oracle"][test_idx[i]])),
                        ("Day-ahead LP, previous-day forecast", lambda d, i: execute(d, plans["persist-1d"][test_idx[i]]))]:
            acc.setdefault(lab, []).append(summarize([day_metrics(d, fn(d, i)) for i, d in enumerate(pt)])["net_cost_cu"])
    for lab, v in acc.items(): srows.append(dict(scenario=kind, controller=lab, net_cost_cu=np.mean(v)))
pd.DataFrame(srows).round(1).to_csv(f"{OUT}/table_forecast_stress.csv", index=False)
print("wrote forecast tables to", OUT)
