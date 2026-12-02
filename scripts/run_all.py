"""Runs every experiment and writes all tables/figures. Usage: python run_all.py"""
import os, sys, json, time
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import ems_project as P
from ems_project import *

os.makedirs(OUT, exist_ok=True)
t0 = time.time()
df = load_data(); days = make_days(df)
dev = [d for d in days if d["day"] < SPLIT_DATE]; test = [d for d in days if d["day"] >= SPLIT_DATE]
print("days:", len(days), "dev", len(dev), "test", len(test), flush=True)

def ev(ds, ctrl, **kw):
    """evaluate with tariff-consistent reference price for leftover energy"""
    tar = kw.get("tariff", TARIFF)
    rows = [day_metrics(d, ctrl(d, **kw), tar) for d in ds]
    P_REFsave = P.P_REF; P.P_REF = tar.min()
    try: s = summarize(rows)
    finally: P.P_REF = P_REFsave
    return s, pd.DataFrame(rows)

def evm(ds, tar=None):
    tar = TARIFF if tar is None else tar
    rows = [measured_day(d, tar) for d in ds]
    P.P_REF = tar.min(); s = summarize(rows); P.P_REF = TP["off"]; return s

# ---------------------------------------------------------------- 0. validation (fast solver vs linprog)
val = validate(days, n_days=6, seed=3)
stress_one = perturb(days[100:101], "both", seed=11)[0]
rows = []
for kw in [dict(grid_charge=True), dict(grid_charge=False)]:
    a, b = lp_fast(stress_one, **kw), lp_linprog(stress_one, **kw)
    rows.append(dict(setting=f"stress-perturbed day, {kw}", days_checked=1,
                     max_abs_SOC_energy_diff_kWh=float(np.abs(a[:, 7] - b[:, 7]).max()),
                     max_abs_daily_cost_diff_cu=abs(day_metrics(stress_one, a)["cost_raw"] - day_metrics(stress_one, b)["cost_raw"])))
val = pd.concat([val, pd.DataFrame(rows)], ignore_index=True)
val.to_csv(f"{OUT}/table_validation_linprog_vs_fast.csv", index=False); print(val.to_string(), flush=True)

# ---------------------------------------------------------------- 1. no-tariff comparison (energy metrics)
flat, _ = make_tariff(6.0, 6.0, 6.0)
nt = {"measured (recorded)": evm(test, flat)}
nt["rule-based baseline"] = ev(test, rule_baseline, tariff=flat)[0]
nt["LP, objective as in draft (no stored-energy value)"] = ev(test, lp_fast, tariff=flat, kappa=0.0, grid_charge=False)[0]
nt["LP + stored-energy value, flat price"] = ev(test, lp_fast, tariff=flat, kappa=0.99, grid_charge=False)[0]
for name, p in [("5 kW", 5.0), ("zero export", 0.0)]:
    nt[f"rule-based baseline, export {name}"] = ev(test, rule_baseline, tariff=flat, p_exp=p)[0]
    nt[f"LP + stored value, export {name}"] = ev(test, lp_fast, tariff=flat, kappa=0.99, grid_charge=False, p_exp=p)[0]
t_nt = pd.DataFrame(nt).T.drop(columns=["grid_cost_cu", "net_cost_cu"]); t_nt.round(2).to_csv(f"{OUT}/table_no_tariff.csv")
print(t_nt.round(1).to_string(), flush=True)

# ---------------------------------------------------------------- 2. development-period tuning of kappa
KAPPAS = [0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 0.99]
sweep = []
for k in KAPPAS:
    for gc in (False, True):
        s, _ = ev(dev, lp_fast, kappa=k, grid_charge=gc)
        sweep.append(dict(kappa=k, grid_charge=gc, net_cost_cu=s["net_cost_cu"], grid_import_kWh=s["grid_import_kWh"]))
sweep = pd.DataFrame(sweep); sweep.to_csv(f"{OUT}/table_dev_sweep_kappa.csv", index=False)
best = {gc: float(sweep[sweep.grid_charge == gc].sort_values("net_cost_cu").iloc[0].kappa) for gc in (False, True)}
print("best kappa on development period:", best, flush=True)

# ---------------------------------------------------------------- 3. main results (test period)
ctrls = {
    "rule-based baseline (PV-only charging)": (rule_baseline, {}),
    "hand-written TOU rule (grid charging)": (rule_tou, {}),
    "LP, PV-only charging": (lp_fast, dict(kappa=best[False], grid_charge=False)),
    "LP, grid charging allowed": (lp_fast, dict(kappa=best[True], grid_charge=True)),
}
main = {"measured (recorded operation)": evm(test)}
for n, (f, kw) in ctrls.items(): main[n] = ev(test, f, **kw)[0]
t_main = pd.DataFrame(main).T
base_cost = t_main.loc["rule-based baseline (PV-only charging)", "net_cost_cu"]
t_main["net_cost_vs_baseline_%"] = 100 * (t_main.net_cost_cu - base_cost) / base_cost
t_main.round(2).to_csv(f"{OUT}/table_main_test.csv"); print(t_main.round(1).to_string(), flush=True)

# ---------------------------------------------------------------- 4. per-month
mrows = []
for n in ["rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed"]:
    f, kw = ctrls[n]
    _, r = ev(days, f, **kw)
    for m, g in r.groupby("month"):
        s = summarize(g.to_dict("records"))
        mrows.append(dict(month=m, period="test" if m >= 9 else "development", controller=n,
                          days=len(g), grid_import_kWh=s["grid_import_kWh"], grid_dependency_pct=s["grid_dependency_%"],
                          net_cost_cu=s["net_cost_cu"]))
t_month = pd.DataFrame(mrows)
piv = t_month.pivot(index=["month", "period", "days"], columns="controller", values="net_cost_cu").reset_index()
b = "rule-based baseline (PV-only charging)"
for c in ["LP, PV-only charging", "LP, grid charging allowed"]:
    piv[f"{c}: saving vs baseline %"] = 100 * (piv[b] - piv[c]) / piv[b]
piv.round(2).to_csv(f"{OUT}/table_monthly_net_cost.csv", index=False); print(piv.round(1).to_string(), flush=True)

# ---------------------------------------------------------------- 5. sensitivity (test)
sens = []
def sens_row(label, kw_common, tar=None):
    tar = TARIFF if tar is None else tar
    kw_common = dict(kw_common); kw_common["tariff"] = tar
    sb, _ = ev(test, rule_baseline, **kw_common)
    sp, _ = ev(test, lp_fast, kappa=best[False], grid_charge=False, **kw_common)
    sg, _ = ev(test, lp_fast, kappa=best[True], grid_charge=True, **kw_common)
    sens.append(dict(variant=label, baseline_net_cost=sb["net_cost_cu"], LP_pv_only_net_cost=sp["net_cost_cu"],
                     LP_grid_net_cost=sg["net_cost_cu"],
                     LP_pv_only_saving_pct=100 * (sb["net_cost_cu"] - sp["net_cost_cu"]) / sb["net_cost_cu"],
                     LP_grid_saving_pct=100 * (sb["net_cost_cu"] - sg["net_cost_cu"]) / sb["net_cost_cu"],
                     baseline_import_kWh=sb["grid_import_kWh"], LP_grid_import_kWh=sg["grid_import_kWh"],
                     LP_grid_curtailed_kWh=sg["pv_curtailed_kWh"]))
sens_row("default (eta 1.0, SOC floor 0%, tariff 4/6/9)", {})
for e in (0.95, 0.90): sens_row(f"efficiency {e} each way", dict(eta=e))
sens_row("SOC floor 10%", dict(e_min=0.1 * E_MAX))
sens_row("export cap 5 kW", dict(p_exp=5.0)); sens_row("zero export", dict(p_exp=0.0))
for pk in (7.5, 12.0): sens_row(f"tariff 4/6/{pk}", {}, make_tariff(4, 6, pk)[0])
sens_row("flat tariff 6/6/6", {}, make_tariff(6, 6, 6)[0])
t_sens = pd.DataFrame(sens); t_sens.round(2).to_csv(f"{OUT}/table_sensitivity.csv", index=False)
print(t_sens.round(1).to_string(), flush=True)

# ---------------------------------------------------------------- 6. stress tests (test period, 5 seeds)
srows = []
for kind in ["none", "pv_drop", "load_spike", "both"]:
    for seed in (range(5) if kind != "none" else [0]):
        dd = test if kind == "none" else perturb(test, kind, seed=seed)
        for n in ["rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed"]:
            f, kw = ctrls[n]; s, _ = ev(dd, f, **kw)
            srows.append(dict(scenario=kind, seed=seed, controller=n, **{k: s[k] for k in
                              ["grid_import_kWh", "grid_dependency_%", "pv_curtailed_kWh", "net_cost_cu", "soc_violations"]},
                              load_kWh=s["load_kWh"], pv_kWh=s["pv_kWh"]))
t_stress_raw = pd.DataFrame(srows)
t_stress = t_stress_raw.groupby(["scenario", "controller"], sort=False).mean(numeric_only=True).drop(columns="seed").reset_index()
t_stress.round(2).to_csv(f"{OUT}/table_stress_tests.csv", index=False); print(t_stress.round(1).to_string(), flush=True)

# ---------------------------------------------------------------- 7. variability: smooth vs variable-PV days (test)
rough = []
for d in test:
    if d["pv"].sum() * DT > 30: rough.append((d["day"], np.abs(np.diff(d["pv"])).sum() / d["pv"].sum()))
rough = pd.DataFrame(rough, columns=["day", "r"]).sort_values("r")
sets = {"20 smoothest-PV days": set(rough.day.iloc[:20]), "20 most variable-PV days": set(rough.day.iloc[-20:])}
vrows = []
for lab, S in sets.items():
    ds = [d for d in test if d["day"] in S]
    for n in ["rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed"]:
        f, kw = ctrls[n]; s, _ = ev(ds, f, **kw)
        vrows.append(dict(subset=lab, controller=n, grid_import_kWh=s["grid_import_kWh"], grid_dependency_pct=s["grid_dependency_%"], net_cost_cu=s["net_cost_cu"]))
pd.DataFrame(vrows).round(2).to_csv(f"{OUT}/table_variability_days.csv", index=False)
print(pd.DataFrame(vrows).round(1).to_string(), flush=True)

# ---------------------------------------------------------------- figures
plt.rcParams.update({"font.size": 9})
# fig 1: cost + import comparison
names = ["measured (recorded operation)"] + list(ctrls.keys())
short = ["Measured", "Rule baseline", "TOU rule", "LP PV-only", "LP grid-charge"]
fig, ax = plt.subplots(1, 3, figsize=(12, 3.6))
for a, col, ttl in zip(ax, ["net_cost_cu", "grid_import_kWh", "grid_dependency_%"],
                        ["Net energy cost (cu), test period", "Total grid import (kWh)", "Grid dependency (% of load)"]):
    vals = [t_main.loc[n, col] for n in names]
    a.bar(short, vals, color=["#9aa", "#c55", "#57a", "#5a7", "#da5"]); a.set_title(ttl); a.tick_params(axis="x", rotation=35)
plt.tight_layout(); plt.savefig(f"{OUT}/fig_main_comparison.png", dpi=140); plt.close()
# fig 2: dev sweep
fig, a = plt.subplots(figsize=(5.5, 3.5))
for gc, lab in [(False, "LP PV-only"), (True, "LP grid-charge")]:
    q = sweep[sweep.grid_charge == gc]; a.plot(q.kappa, q.net_cost_cu, marker="o", label=lab)
a.set_xlabel("stored-energy value factor κ"); a.set_ylabel("net cost (cu), Feb–Aug"); a.set_title("Development-period tuning"); a.legend()
plt.tight_layout(); plt.savefig(f"{OUT}/fig_dev_sweep_kappa.png", dpi=140); plt.close()
# fig 3: a test day with price bands
pick = [d for d in test if str(d["day"].date()) == "2019-10-01"][0]
fig, ax = plt.subplots(3, 1, figsize=(8, 7), sharex=True); h = np.arange(1440) / 60
for n, kw_f in [("Rule baseline", rule_baseline(pick)), ("LP PV-only", lp_fast(pick, kappa=best[False], grid_charge=False)),
                ("LP grid-charge", lp_fast(pick, kappa=best[True], grid_charge=True))]:
    ax[0].plot(h, 100 * kw_f[:, 7] / E_MAX, label=n); ax[1].plot(h, kw_f[:, 4] + kw_f[:, 2], label=n, lw=0.8)
ax[0].set_ylabel("Battery SOC %"); ax[0].legend(fontsize=8); ax[1].set_ylabel("Grid import (kW)")
ax[2].step(h, TARIFF, where="post"); ax[2].set_ylabel("Assumed tariff (cu/kWh)"); ax[2].set_xlabel("Hour of day")
ax[0].set_title(f"Controller behaviour on {pick['day'].date()}"); plt.tight_layout(); plt.savefig(f"{OUT}/fig_tou_day.png", dpi=140); plt.close()
# fig 4: stress
fig, a = plt.subplots(figsize=(7, 3.6)); sc = ["none", "pv_drop", "load_spike", "both"]; w = 0.27
for i, n in enumerate(["rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed"]):
    q = t_stress[t_stress.controller == n].set_index("scenario").loc[sc]
    a.bar(np.arange(4) + (i - 1) * w, q.net_cost_cu, w, label=["Rule baseline", "LP PV-only", "LP grid-charge"][i])
a.set_xticks(range(4)); a.set_xticklabels(["recorded", "PV drops", "load spikes", "both"]); a.set_ylabel("net cost (cu), test period"); a.legend(fontsize=8)
a.set_title("Stress tests (mean of 5 seeds)"); plt.tight_layout(); plt.savefig(f"{OUT}/fig_stress_tests.png", dpi=140); plt.close()
# fig 5: monthly
fig, a = plt.subplots(figsize=(7, 3.6))
q = piv.set_index("month")
for i, n in enumerate(["rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed"]):
    a.bar(q.index + (i - 1) * 0.27, q[n], 0.27, label=["Rule baseline", "LP PV-only", "LP grid-charge"][i])
a.set_xlabel("Month 2019 (Feb–Aug development, Sep–Dec test)"); a.set_ylabel("net cost (cu)"); a.legend(fontsize=8); a.set_title("Net cost by month")
plt.tight_layout(); plt.savefig(f"{OUT}/fig_monthly_net_cost.png", dpi=140); plt.close()

json.dump(dict(best_kappa={str(k): v for k, v in best.items()}, tariff=TP, export_price=P_EXPORT, split=str(SPLIT_DATE.date()),
               E_MAX=E_MAX, P_DIS_MAX=P_DIS_MAX, P_CH_MAX=P_CH_MAX, test_days=len(test), dev_days=len(dev)),
          open(f"{OUT}/run_config.json", "w"), indent=2)
print("done in", round(time.time() - t0), "s")

# ---------------------------------------------------------------- 8. carry-over (continuous operation over consecutive days)
def carryover(ds, ctrl, **kw):
    """Chain consecutive calendar days: the battery energy at the end of a day is the next day's start.
    The first day of each block starts from the recorded ESS_INI."""
    rows, prev_day, E = [], None, None
    for d in ds:
        dd = dict(d)
        if prev_day is not None and (d["day"] - prev_day).days == 1: dd["e0"] = E
        f = ctrl(dd, **kw); rows.append(day_metrics(dd, f)); E = f[-1, 7]; prev_day = d["day"]
    return rows

def block_net(rows, ds):
    r = pd.DataFrame(rows); s = r.sum(numeric_only=True)
    # leftover valued only at block boundaries (start of a block / end of a block)
    starts, ends, prev = [], [], None
    for i, d in enumerate(ds):
        if prev is None or (d["day"] - prev).days != 1:
            if i > 0: ends.append(r.e_end.iloc[i - 1])
            starts.append(r.e_start.iloc[i])
        prev = d["day"]
    ends.append(r.e_end.iloc[-1])
    return s, s.cost_raw - TP["off"] * (sum(ends) - sum(starts))

co = []
for n in ["rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed"]:
    f, kw = ctrls[n]; rows = carryover(test, f, **kw); s, net = block_net(rows, test)
    co.append(dict(controller=n, grid_import_kWh=s.grid_import_kWh, grid_cost_cu=s.cost_raw, net_cost_cu=net,
                   pv_exported_kWh=s.pv_exported_kWh, battery_throughput_kWh=s.battery_throughput_kWh))
t_co = pd.DataFrame(co); b0 = t_co.iloc[0]
t_co["grid_cost_vs_baseline_%"] = 100 * (t_co.grid_cost_cu - b0.grid_cost_cu) / b0.grid_cost_cu
t_co["net_cost_vs_baseline_%"] = 100 * (t_co.net_cost_cu - b0.net_cost_cu) / b0.net_cost_cu
t_co.round(2).to_csv(f"{OUT}/table_carryover_continuous.csv", index=False); print(t_co.round(1).to_string())
