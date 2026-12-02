import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib import font_manager as fm
from ems_project import *
import os
R = OUT; O = str(REPO / "figures" / "paper"); os.makedirs(O, exist_ok=True)
names = {f.name for f in fm.fontManager.ttflist}
fam = next((n for n in ["Times New Roman", "Liberation Serif", "Nimbus Roman", "DejaVu Serif"] if n in names), "serif")
plt.rcParams.update({"font.family": fam, "font.size": 7.5, "axes.titlesize": 7.5, "axes.labelsize": 7.5, "legend.fontsize": 6.5,
                     "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.linewidth": 0.6, "lines.linewidth": 0.9, "mathtext.fontset": "stix"})
W = 3.45
def save(fig, n): fig.tight_layout(pad=0.4); fig.savefig(f"{O}/{n}.png", dpi=300); plt.close(fig)
df = load_data(); days = make_days(df); byday = {str(d["day"].date()): d for d in days}
MN = ["Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]; h = np.arange(1440) / 60

# ---- monthly energy
g = df.groupby(df.TIME.dt.month)
m = pd.DataFrame({"PV": g.P_PV.sum()*DT/g.day.nunique(), "Load": g.LOAD.sum()*DT/g.day.nunique(),
                  "Grid import": g.P_GRID.apply(lambda s: (-s.clip(upper=0)).sum())*DT/g.day.nunique()})
fig, ax = plt.subplots(figsize=(W, 2.1)); x = np.arange(len(m)); w = 0.27
for i, c in enumerate(m.columns): ax.bar(x + (i-1)*w, m[c], w, label=c)
ax.set_xticks(x); ax.set_xticklabels(MN); ax.set_ylabel("Energy (kWh/day)"); ax.legend(ncol=3, loc="upper left", frameon=False); ax.set_ylim(0, m.values.max()*1.25); save(fig, "monthly")

# ---- sample days
fig, ax = plt.subplots(2, 1, figsize=(W, 2.5), sharex=True)
for a, k, t in [(ax[0], "2019-10-01", "(a) Smooth-PV day, 1 Oct 2019"), (ax[1], "2019-11-25", "(b) Variable-PV day, 25 Nov 2019")]:
    d = byday[k]; a.plot(h, d["pv"], label="PV"); a.plot(h, d["load"], label="Load"); a.set_title(t, loc="left"); a.set_ylabel("Power (kW)")
ax[0].legend(loc="upper left", frameon=False, ncol=2); ax[1].set_xlabel("Hour of day"); ax[1].set_xlim(0, 24); save(fig, "days")

# ---- architecture
fig, ax = plt.subplots(figsize=(W, 3.9)); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
def box(x, y, w, h, t, fc="#eef3f8", ec="#34495e", fs=6.6, ls="-", bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.004,rounding_size=0.012", fc=fc, ec=ec, lw=0.7, ls=ls))
    ax.text(x + w/2, y + h/2, t, ha="center", va="center", fontsize=fs, fontweight="bold" if bold else "normal", linespacing=1.15)
def arr(x1, y1, x2, y2, t=None, tx=0.0, ty=0.0, c="#34495e"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=7, lw=0.7, color=c))
    if t: ax.text((x1+x2)/2 + tx, (y1+y2)/2 + ty, t, fontsize=5.8, ha="center", va="center", color=c)
for i, t in enumerate(["PV\npower", "Load\npower", "Battery\nSOC", "Tariff schedule\n(known)"]):
    box(0.02 + i*0.245, 0.885, 0.215, 0.1, t, fc="#fdf2e3", ec="#b9770e")
    arr(0.127 + i*0.245, 0.885, 0.5, 0.835, c="#b9770e") if False else None
arr(0.5, 0.885, 0.5, 0.845)
ax.add_patch(FancyBboxPatch((0.02, 0.405), 0.96, 0.44, boxstyle="round,pad=0.004,rounding_size=0.015", fc="#ffffff", ec="#34495e", lw=0.8, ls="--"))
ax.text(0.5, 0.825, "Energy-management controller (one decision per minute)", ha="center", fontsize=6.8, fontweight="bold")
box(0.08, 0.675, 0.84, 0.095, "Validation layer: data quality and units", fc="#e8f1fb")
box(0.08, 0.545, 0.84, 0.095, "Feasibility layer: battery power and energy limits", fc="#e8f1fb")
box(0.08, 0.42, 0.40, 0.095, "Rule-based baseline\n(fixed priority)", fc="#e6f4ea", ec="#1e8449")
box(0.52, 0.42, 0.40, 0.095, "Per-minute LP\n(objective (2)\u2013(3))", fc="#e6f4ea", ec="#1e8449")
arr(0.5, 0.675, 0.5, 0.64); arr(0.5, 0.545, 0.5, 0.515) if False else None
arr(0.28, 0.545, 0.28, 0.515); arr(0.72, 0.545, 0.72, 0.515)
arr(0.5, 0.405, 0.5, 0.335); ax.text(0.5, 0.37, "set-points  $P_{PL},P_{PB},P_{GB},P_{BL},P_{GL},P_{X},P_{C}$", ha="center", va="center", fontsize=6.2, bbox=dict(fc="white", ec="none", pad=0.4))
box(0.02, 0.215, 0.215, 0.11, "PV\narray", fc="#fff8dc", ec="#b7950b"); box(0.265, 0.215, 0.215, 0.11, "Battery", fc="#fdecea", ec="#c0392b")
box(0.52, 0.215, 0.215, 0.11, "Load", fc="#fff3cd", ec="#b9770e"); box(0.765, 0.215, 0.215, 0.11, "Utility\ngrid", fc="#e5e8e8", ec="#5d6d7e")
ax.plot([0.02, 0.98], [0.15, 0.15], color="#34495e", lw=1.6); ax.text(0.5, 0.115, "power balance (4), (5)", ha="center", fontsize=6.2)
for xc in (0.1275, 0.3725, 0.6275, 0.8725): ax.plot([xc, xc], [0.15, 0.215], color="#34495e", lw=0.9)
ax.text(0.5, 0.045, "Measurements and recorded state feed back to the inputs at the next minute", ha="center", fontsize=6, style="italic", color="#555")
save(fig, "arch")

# ---- kappa sweep
s = pd.read_csv(f"{R}/table_dev_sweep_kappa.csv"); fig, a = plt.subplots(figsize=(W, 2.0))
for gc, lb, mk in [(False, "LP PV-only", "o"), (True, "LP grid-charge", "s")]:
    q = s[s.grid_charge == gc]; a.plot(q.kappa, q.net_cost_cu/1000, marker=mk, ms=3, label=lb)
a.set_xlabel("Stored-energy value factor $\\kappa$"); a.set_ylabel("Net cost, Feb\u2013Aug (10$^3$ cu)"); a.legend(frameon=False); save(fig, "sweep")

# ---- controller behaviour on a test day
d = byday["2019-10-01"]; rb = rule_baseline(d); lp0 = lp_fast(d, kappa=0.7, grid_charge=False); lp1 = lp_fast(d, kappa=0.7, grid_charge=True)
fig, ax = plt.subplots(3, 1, figsize=(W, 3.6), sharex=True)
for lab, f, ls in [("Rule baseline", rb, "-"), ("LP PV-only", lp0, "--"), ("LP grid-charge", lp1, "-")]:
    ax[0].plot(h, 100*f[:, 7]/E_MAX, ls, label=lab); ax[1].plot(h, f[:, 4]+f[:, 2], ls, lw=0.7, label=lab)
ax[0].set_ylabel("SOC (%)"); ax[0].legend(frameon=False, loc="center left", bbox_to_anchor=(0.0, 0.45)); ax[1].set_ylabel("Grid import (kW)")
ax[2].step(h, TARIFF, where="post", color="k"); ax[2].set_ylabel("Tariff (cu/kWh)"); ax[2].set_xlabel("Hour of day"); ax[2].set_xlim(0, 24); ax[2].set_ylim(3, 10); save(fig, "controller")

# ---- net cost by controller incl. forecast-based planners
fc = pd.read_csv(f"{R}/table_forecast_comparison.csv", index_col=0); mn = pd.read_csv(f"{R}/table_main_test.csv", index_col=0)
items = [("Recorded operation", mn.loc["measured (recorded operation)", "net_cost_cu"], "#8c9a9b"),
         ("Rule baseline", fc.loc["rule-based baseline", "net_cost_cu"], "#c0504d"),
         ("LP PV-only (no forecast)", fc.loc["LP PV-only (forecast-free)", "net_cost_cu"], "#4f9d6f"),
         ("Day-ahead LP, previous-day forecast", fc.loc["Day-ahead LP, previous-day forecast", "net_cost_cu"], "#9b7fc4"),
         ("Day-ahead LP, same-weekday forecast", fc.loc["Day-ahead LP, same-weekday forecast", "net_cost_cu"], "#7d6bb5"),
         ("LP grid-charge (no forecast)", fc.loc["LP grid-charge (forecast-free)", "net_cost_cu"], "#d9a441"),
         ("Day-ahead LP, perfect forecast", fc.loc["Day-ahead LP, perfect forecast", "net_cost_cu"], "#4f6fa8")]
fig, a = plt.subplots(figsize=(W, 2.5)); y = np.arange(len(items))[::-1]
a.barh(y, [i[1]/1000 for i in items], color=[i[2] for i in items], height=0.66)
for yy, it in zip(y, items): a.text(it[1]/1000 + 0.8, yy, f"{it[1]:,.0f}", va="center", fontsize=6.3)
a.set_yticks(y); a.set_yticklabels([i[0] for i in items], fontsize=6.4); a.axvline(items[1][1]/1000, color="k", lw=0.6, ls=":")
a.set_xlim(0, 98); a.set_xlabel("Net energy cost, 90 test days (10$^3$ cu)"); save(fig, "netcost")

# ---- monthly net cost
mo = pd.read_csv(f"{R}/table_monthly_net_cost.csv"); fig, a = plt.subplots(figsize=(W, 2.3)); x = np.arange(len(mo)); w = 0.27
for i, (c, lb) in enumerate([("rule-based baseline (PV-only charging)", "Rule baseline"), ("LP, PV-only charging", "LP PV-only"), ("LP, grid charging allowed", "LP grid-charge")]):
    a.bar(x + (i-1)*w, mo[c]/1000, w, label=lb)
a.set_ylim(0, 31); a.axvline(6.5, color="k", lw=0.6, ls=":"); a.text(6.6, 24.6, "test period \u2192", fontsize=6.5)
a.set_xticks(x); a.set_xticklabels(MN); a.set_ylabel("Net cost (10$^3$ cu)"); a.legend(ncol=3, frameon=False, loc="upper left"); save(fig, "monthcost")

# ---- stress tests
st = pd.read_csv(f"{R}/table_stress_tests.csv"); sc = ["none", "pv_drop", "load_spike", "both"]; fig, a = plt.subplots(figsize=(W, 2.2)); w = 0.27
for i, (c, lb) in enumerate([("rule-based baseline (PV-only charging)", "Rule baseline"), ("LP, PV-only charging", "LP PV-only"), ("LP, grid charging allowed", "LP grid-charge")]):
    q = st[st.controller == c].set_index("scenario").loc[sc]; a.bar(np.arange(4)+(i-1)*w, q.net_cost_cu/1000, w, label=lb)
a.set_xticks(range(4)); a.set_xticklabels(["Recorded", "PV drops", "Demand spikes", "Both"]); a.set_ylabel("Net cost (10$^3$ cu)")
a.set_ylim(0, st.net_cost_cu.max()/1000*1.28); a.legend(ncol=3, frameon=False, loc="upper left"); save(fig, "stress")
print("ok", fam)
