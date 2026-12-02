"""
PV + battery energy management: rule-based baseline vs current-condition LP.
Dataset: PV_Battery_EMS_Operational_Dataset (Mendeley Data, 1-minute, 2019).

SIGN CONVENTION (verified from the data, not assumed):
    LOAD = P_PV - P_BAT - P_GRID    (exact in every row)
    P_BAT  > 0 : battery charging (SOC rises)     P_BAT  < 0 : discharging
    P_GRID > 0 : export to grid                   P_GRID < 0 : import

ASSUMPTIONS (not in the dataset; stated in the paper):
    * Hard SOC window [E_MIN, E_MAX] with E_MAX = 30.72 kWh (ESS_MAX). BDR_Min/BDR_Max in
      the files are each day's OBSERVED range, not design limits.
    * Default efficiency 1.0 (recorded SOC integrates P_BAT with no losses).
    * Discharge limit 16.3 kW and charge limit 41.2 kW (maximum observed values).
    * Each day restarts from the recorded initial battery energy ESS_INI.
    * Tariff: ASSUMED three-band time-of-use schedule (not a real utility tariff).
    * Controllers use only the current minute's PV, load, SOC and the (known) tariff
      schedule -- no weather/load forecast.

Run:  python ems_project.py all
"""
import glob, os, sys, time, json
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path(__file__).resolve().parent.parent
ROOT = os.environ.get("EMS_DATA", str(REPO / "data" / "PV_Battery_EMS_Operational_Dataset" / "Dataset"))
OUT = os.environ.get("EMS_OUT", str(REPO / "results"))
os.makedirs(OUT, exist_ok=True)
DT = 1 / 60.0
E_MAX = 30.72
P_DIS_MAX = 16.3
P_CH_MAX = 41.2
SPLIT_DATE = pd.Timestamp("2019-09-01")   # development: before; test: from this date
LAM_B, LAM_C = 1e-3, 1e-4                  # throughput / curtailment weights

# ------------------------------------------------------------------ tariff (ASSUMED)
def make_tariff(off=4.0, normal=6.0, peak=9.0):
    """Per-minute price (currency units per kWh). Peak 18-22h, off-peak 22-06h, else normal."""
    h = np.arange(1440) // 60
    p = np.full(1440, normal, dtype=float)
    p[(h >= 22) | (h < 6)] = off
    p[(h >= 18) & (h < 22)] = peak
    return p, dict(off=off, normal=normal, peak=peak)

TARIFF, TP = make_tariff()
P_EXPORT = 0.0   # no export credit assumed


# ------------------------------------------------------------------ data
def load_data():
    frames = []
    for f in sorted(glob.glob(ROOT + "/*/*.csv")):
        d = pd.read_csv(f, encoding="utf-8-sig")
        d = d.rename(columns={d.columns[0]: "TIME"})        # 20190313.csv has header '9'
        d["TIME"] = pd.to_datetime(d["TIME"])
        frames.append(d)
    df = pd.concat(frames, ignore_index=True).sort_values("TIME").reset_index(drop=True)
    df["day"] = df.TIME.dt.normalize()
    return df


def make_days(df):
    days = []
    for day, g in df.groupby("day", sort=True):
        assert len(g) == 1440
        days.append(dict(day=day, pv=g.P_PV.to_numpy(float), load=g.LOAD.to_numpy(float),
                         e0=float(g.ESS_INI.dropna().iloc[0]), pg=g.P_GRID.to_numpy(float),
                         pb=g.P_BAT.to_numpy(float), e_end=float(g.DELTA_ESS.iloc[-1])))
    return days


# ------------------------------------------------------------------ controllers
# every controller returns array (1440, 8): pv_l, pv_b, g_b, b_l, g_l, exp, cur, E
def _limits(E, eta, e_min):
    ub_ch = min(P_CH_MAX, max(0.0, (E_MAX - E) / (eta * DT)))
    ub_dis = min(P_DIS_MAX, max(0.0, (E - e_min) * eta / DT))
    return ub_ch, ub_dis


def rule_baseline(d, eta=1.0, e_min=0.0, p_exp=None, **_):
    """Fixed priority: PV->load, surplus->battery, deficit->battery then grid. PV-only charging."""
    pv, load, E = d["pv"], d["load"], d["e0"]
    out = np.zeros((1440, 8)); cap = np.inf if p_exp is None else p_exp
    for t in range(1440):
        ub_ch, ub_dis = _limits(E, eta, e_min)
        s = pv[t] - load[t]
        if s >= 0:
            pv_l, pv_b = load[t], min(s, ub_ch)
            rest = s - pv_b; ex = min(rest, cap); cur = rest - ex; b_l = g_l = 0.0
        else:
            pv_l, pv_b, ex, cur = pv[t], 0.0, 0.0, 0.0
            b_l = min(-s, ub_dis); g_l = -s - b_l
        E += eta * pv_b * DT - b_l * DT / eta
        out[t] = (pv_l, pv_b, 0.0, b_l, g_l, ex, cur, E)
    return out


def rule_tou(d, eta=1.0, e_min=0.0, p_exp=None, tariff=None, **_):
    """Hand-written TOU rule: outside the peak band fill the battery (PV first, then grid) and
    do not discharge; in the peak band discharge to cover the deficit."""
    tariff = TARIFF if tariff is None else tariff
    p_peak = tariff.max()
    pv, load, E = d["pv"], d["load"], d["e0"]
    out = np.zeros((1440, 8)); cap = np.inf if p_exp is None else p_exp
    for t in range(1440):
        ub_ch, ub_dis = _limits(E, eta, e_min); peak = tariff[t] >= p_peak
        s = pv[t] - load[t]
        if s >= 0:
            pv_l, pv_b = load[t], min(s, ub_ch)
            g_b = (ub_ch - pv_b) if not peak else 0.0
            rest = s - pv_b; ex = min(rest, cap); cur = rest - ex; b_l = g_l = 0.0
        else:
            pv_l, pv_b, ex, cur = pv[t], 0.0, 0.0, 0.0
            b_l = min(-s, ub_dis) if peak else 0.0
            g_l = -s - b_l; g_b = ub_ch if not peak else 0.0
        E += eta * (pv_b + g_b) * DT - b_l * DT / eta
        out[t] = (pv_l, pv_b, g_b, b_l, g_l, ex, cur, E)
    return out


def stored_value(eta, kappa, tariff):
    """Value of 1 kWh left in the battery: what it saves when released at the highest known tariff band."""
    return kappa * eta * tariff.max()


def lp_fast(d, eta=1.0, e_min=0.0, p_exp=None, kappa=0.99, grid_charge=True, tariff=None, **_):
    """Closed-form solution of the per-minute LP (see lp_linprog for the explicit LP).
    The LP has two equality constraints and a few bounds, so the optimum follows from the sign of
    each option's marginal benefit. Validated against scipy linprog (see validate())."""
    tariff = TARIFF if tariff is None else tariff
    v = stored_value(eta, kappa, tariff)
    pv, load, E = d["pv"], d["load"], d["e0"]
    out = np.zeros((1440, 8)); cap = np.inf if p_exp is None else p_exp
    for t in range(1440):
        p = tariff[t]; ub_ch, ub_dis = _limits(E, eta, e_min)
        buy_ok = (eta * v - LAM_B - p) > 0          # storing a kWh is worth more than buying one now
        pv_store_ok = (eta * v - LAM_B) > P_EXPORT  # storing surplus PV beats exporting it
        pv_l = min(pv[t], load[t]); s = pv[t] - pv_l; d0 = load[t] - pv_l
        pv_b = g_b = b_l = 0.0
        if buy_ok:
            pv_b = min(s, ub_ch); rem = ub_ch - pv_b
            if grid_charge:
                g_b = rem
            else:                                   # PV-only charging: divert PV from the load, buy load power
                div = min(rem, pv_l); pv_b += div; pv_l -= div
        else:
            if pv_store_ok and s > 0:
                pv_b = min(s, ub_ch)
            if d0 > 0 and (p - v / eta - LAM_B) > 0:
                b_l = min(d0, ub_dis)
        rest = s - min(s, pv_b)                      # surplus PV not stored
        ex = min(rest, cap); cur = rest - ex
        g_l = load[t] - pv_l - b_l
        E += eta * (pv_b + g_b) * DT - b_l * DT / eta
        out[t] = (pv_l, pv_b, g_b, b_l, g_l, ex, cur, E)
    return out


def lp_linprog(d, eta=1.0, e_min=0.0, p_exp=None, kappa=0.99, grid_charge=True, tariff=None,
               minutes=None, **_):
    """Explicit per-minute LP solved with scipy.optimize.linprog (HiGHS).
    variables x = [pv_l, pv_b, g_b, b_l, g_l, exp, cur]
    min  p*g_l + (p + lam_b - eta*v)*g_b + (lam_b - eta*v)*pv_b + (lam_b + v/eta)*b_l
         - p_x*exp + lam_c*cur
    s.t. pv_l+pv_b+exp+cur = PV ; pv_l+b_l+g_l = LOAD ; pv_b+g_b <= charge headroom ;
         b_l <= discharge headroom ; exp <= export cap ; pv_l <= min(PV, LOAD) ; x >= 0."""
    from scipy.optimize import linprog
    tariff = TARIFF if tariff is None else tariff
    v = stored_value(eta, kappa, tariff)
    pv, load, E = d["pv"], d["load"], d["e0"]
    n = 1440 if minutes is None else minutes
    out = np.zeros((1440, 8))
    A_eq = np.array([[1, 1, 0, 0, 0, 1, 1], [1, 0, 0, 1, 1, 0, 0]], float)
    A_ub = np.array([[0, 1, 1, 0, 0, 0, 0]], float)
    for t in range(n):
        p = tariff[t]; ub_ch, ub_dis = _limits(E, eta, e_min)
        c = np.array([0, LAM_B - eta * v, p + LAM_B - eta * v, LAM_B + v / eta, p, -P_EXPORT, LAM_C])
        bnds = [(0, min(pv[t], load[t])), (0, None), (0, ub_ch if grid_charge else 0.0),
                (0, ub_dis), (0, None), (0, p_exp), (0, None)]
        r = linprog(c, A_ub=A_ub, b_ub=[ub_ch], A_eq=A_eq, b_eq=[pv[t], load[t]],
                    bounds=bnds, method="highs")
        if r.status != 0:
            raise RuntimeError(r.message)
        x = r.x
        E += eta * (x[1] + x[2]) * DT - x[3] * DT / eta
        out[t] = (*x, E)
    return out


# ------------------------------------------------------------------ metrics
def day_metrics(d, f, tariff=None):
    tariff = TARIFF if tariff is None else tariff
    pv_l, pv_b, g_b, b_l, g_l, ex, cur, E = f.T
    cost_raw = (tariff * (g_l + g_b)).sum() * DT - P_EXPORT * ex.sum() * DT
    return dict(day=d["day"], month=d["day"].month, load_kWh=d["load"].sum() * DT, pv_kWh=d["pv"].sum() * DT,
                grid_to_load_kWh=g_l.sum() * DT, grid_import_kWh=(g_l + g_b).sum() * DT,
                grid_to_battery_kWh=g_b.sum() * DT, pv_to_load_kWh=pv_l.sum() * DT,
                pv_to_battery_kWh=pv_b.sum() * DT, pv_exported_kWh=ex.sum() * DT,
                pv_curtailed_kWh=cur.sum() * DT, battery_throughput_kWh=(pv_b + g_b + b_l).sum() * DT,
                cost_raw=cost_raw, e_start=d["e0"], e_end=E[-1],
                violations=int(((E < -1e-6) | (E > E_MAX + 1e-6)).sum()))


def measured_day(d, tariff=None):
    tariff = TARIFF if tariff is None else tariff
    imp = np.clip(-d["pg"], 0, None); ex = np.clip(d["pg"], 0, None)
    return dict(day=d["day"], month=d["day"].month, load_kWh=d["load"].sum() * DT, pv_kWh=d["pv"].sum() * DT,
                grid_to_load_kWh=np.nan, grid_import_kWh=imp.sum() * DT, grid_to_battery_kWh=np.nan,
                pv_to_load_kWh=np.nan, pv_to_battery_kWh=np.nan, pv_exported_kWh=ex.sum() * DT,
                pv_curtailed_kWh=np.nan, battery_throughput_kWh=np.abs(d["pb"]).sum() * DT,
                cost_raw=(tariff * imp).sum() * DT - P_EXPORT * ex.sum() * DT,
                e_start=d["e0"], e_end=d["e_end"], violations=0)


P_REF = TP["off"]   # leftover / consumed battery energy is valued at the off-peak price


def summarize(rows):
    r = pd.DataFrame(rows)
    measured = r.pv_to_load_kWh.isna().all()
    s = r.sum(numeric_only=True)
    load, pv = s.load_kWh, s.pv_kWh
    out = {
        "grid_import_kWh": s.grid_import_kWh,
        "grid_dependency_%": 100 * (s.grid_import_kWh if measured else s.grid_to_load_kWh) / load,
        "pv_utilization_%": np.nan if measured else 100 * (s.pv_to_load_kWh + s.pv_to_battery_kWh) / pv,
        "pv_curtailed_kWh": np.nan if measured else s.pv_curtailed_kWh,
        "pv_exported_kWh": s.pv_exported_kWh,
        "battery_throughput_kWh": s.battery_throughput_kWh,
        "grid_cost_cu": s.cost_raw,
        "net_cost_cu": s.cost_raw - P_REF * (s.e_end - s.e_start),
        "soc_violations": int(s.violations),
        "days": len(r), "load_kWh": load, "pv_kWh": pv,
    }
    return out


def evaluate(days, ctrl, **kw):
    rows = [day_metrics(d, ctrl(d, **kw), kw.get("tariff")) for d in days]
    return summarize(rows), pd.DataFrame(rows)


# ------------------------------------------------------------------ stress tests
def perturb(days, kind, seed=0, n_events=4, dur=(10, 20), pv_factor=0.2, load_factor=1.5):
    rng = np.random.default_rng(seed); out = []
    for d in days:
        pv, load = d["pv"].copy(), d["load"].copy()
        if kind in ("pv_drop", "both"):
            day_idx = np.where(pv > 0.5)[0]
            if len(day_idx):
                for _ in range(n_events):
                    s = rng.choice(day_idx); L = rng.integers(dur[0], dur[1] + 1)
                    pv[s:s + L] *= pv_factor
        if kind in ("load_spike", "both"):
            on = np.where(load > 0.5)[0]
            if len(on):
                for _ in range(n_events):
                    s = rng.choice(on); L = rng.integers(dur[0], dur[1] + 1)
                    load[s:s + L] *= load_factor
        e = dict(d); e["pv"], e["load"] = pv, load; out.append(e)
    return out


# ------------------------------------------------------------------ validation of fast solver
def validate(days, n_days=6, seed=1):
    rng = np.random.default_rng(seed)
    idx = sorted(rng.choice(len(days), n_days, replace=False))
    res = []
    for kw in [dict(grid_charge=True), dict(grid_charge=False), dict(grid_charge=True, p_exp=0.0),
               dict(grid_charge=True, eta=0.95, e_min=0.1 * E_MAX)]:
        dmax, cmax = 0.0, 0.0
        for i in idx:
            a = lp_fast(days[i], **kw); b = lp_linprog(days[i], **kw)
            ca = day_metrics(days[i], a)["cost_raw"]; cb = day_metrics(days[i], b)["cost_raw"]
            dmax = max(dmax, np.abs(a[:, 7] - b[:, 7]).max()); cmax = max(cmax, abs(ca - cb))
        res.append(dict(setting=str(kw), days_checked=n_days, max_abs_SOC_energy_diff_kWh=dmax,
                        max_abs_daily_cost_diff_cu=cmax))
    return pd.DataFrame(res)
