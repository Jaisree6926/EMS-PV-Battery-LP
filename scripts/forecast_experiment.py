"""
Forecast-based day-ahead LP planners compared with the forecast-free per-minute LP.

A day-ahead planner receives a forecast of PV and load for the whole day, solves ONE LP over the 1,440 minutes
(same variables, limits and tariff as the per-minute LP, with the grid as slack), and the plan's battery set-points
are then executed against the ACTUAL PV and load with a simple recourse rule (the grid absorbs any mismatch).

  oracle      : forecast = actual day (perfect foresight; lower bound on cost for this problem)
  persist-1d  : forecast = previous available day
  persist-7d  : forecast = same weekday one week earlier (fallback: previous available day)
"""
import sys, time, json
import numpy as np, pandas as pd
import scipy.sparse as sp
from scipy.optimize import linprog
import ems_project as P
from ems_project import *

N = 1440


def plan_day(pvf, loadf, e0, eta=1.0, e_min=0.0, tariff=None, p_ref=None):
    """Day-ahead LP. Variables (type-major): pv_l, pv_b, g_b, b_l, g_l, exp, cur (7N) + E_1..E_N (N)."""
    tariff = TARIFF if tariff is None else tariff
    p_ref = tariff.min() if p_ref is None else p_ref
    nv = 8 * N
    ix = lambda k: np.arange(N) + k * N
    PL, PB, GB, BL, GL, EX, CU = (ix(k) for k in range(7)); E = np.arange(N) + 7 * N
    c = np.zeros(nv)
    c[GL] = tariff * DT; c[GB] = tariff * DT + LAM_B * DT; c[PB] = LAM_B * DT; c[BL] = LAM_B * DT
    c[EX] = -P_EXPORT * DT; c[CU] = LAM_C * DT; c[E[-1]] = -p_ref          # terminal value of stored energy
    r = np.arange(N); one = np.ones(N)
    # equalities: PV balance, load balance, energy update
    A1 = sp.coo_matrix((np.r_[one, one, one, one], (np.r_[r, r, r, r], np.r_[PL, PB, EX, CU])), shape=(N, nv))
    A2 = sp.coo_matrix((np.r_[one, one, one], (np.r_[r, r, r], np.r_[PL, BL, GL])), shape=(N, nv))
    rows = np.r_[r, r[1:], r, r, r]; cols = np.r_[E, E[:-1], PB, GB, BL]
    vals = np.r_[one, -one[1:], -eta * DT * one, -eta * DT * one, DT / eta * one]
    A3 = sp.coo_matrix((vals, (rows, cols)), shape=(N, nv))
    A_eq = sp.vstack([A1, A2, A3]).tocsr()
    b_eq = np.r_[pvf, loadf, np.r_[e0, np.zeros(N - 1)]]
    # inequality: charging power limit
    Aub = sp.coo_matrix((np.r_[one, one], (np.r_[r, r], np.r_[PB, GB])), shape=(N, nv)).tocsr(); bub = np.full(N, P_CH_MAX)
    lb = np.zeros(nv); ub = np.full(nv, np.inf)
    ub[PL] = np.minimum(pvf, loadf); ub[BL] = P_DIS_MAX; ub[PB] = P_CH_MAX; ub[GB] = P_CH_MAX
    lb[E] = e_min; ub[E] = E_MAX
    res = linprog(c, A_ub=Aub, b_ub=bub, A_eq=A_eq, b_eq=b_eq, bounds=np.c_[lb, ub], method="highs")
    if res.status != 0: raise RuntimeError(res.message)
    x = res.x
    return dict(pv_b=x[PB], g_b=x[GB], b_l=x[BL], obj=res.fun)


def execute(d, plan, eta=1.0, e_min=0.0, p_exp=None):
    """Execute planned battery set-points against ACTUAL pv/load; the grid is the slack."""
    pv, load, E = d["pv"], d["load"], d["e0"]
    out = np.zeros((N, 8)); cap = np.inf if p_exp is None else p_exp
    for t in range(N):
        ub_ch, ub_dis = P._limits(E, eta, e_min)
        g_b = min(plan["g_b"][t], ub_ch)
        pv_b = min(plan["pv_b"][t], pv[t], ub_ch - g_b)
        pv_l = min(pv[t] - pv_b, load[t]); rest = pv[t] - pv_b - pv_l
        dfc = load[t] - pv_l; b_l = min(plan["b_l"][t], dfc, ub_dis); g_l = dfc - b_l
        ex = min(rest, cap); cur = rest - ex
        E += eta * (pv_b + g_b) * DT - b_l * DT / eta
        out[t] = (pv_l, pv_b, g_b, b_l, g_l, ex, cur, E)
    return out


def forecast_for(days, i, kind):
    d = days[i]
    if kind == "oracle": return d["pv"], d["load"]
    if kind == "persist-1d":
        j = i - 1 if i > 0 else i
        return days[j]["pv"], days[j]["load"]
    if kind == "persist-7d":
        tgt = d["day"] - pd.Timedelta(days=7)
        for j in range(i - 1, -1, -1):
            if days[j]["day"] == tgt: return days[j]["pv"], days[j]["load"]
        j = i - 1 if i > 0 else i                      # fallback
        return days[j]["pv"], days[j]["load"]
    raise ValueError(kind)


if __name__ == "__main__":
    df = load_data(); days = make_days(df)
    test_idx = [i for i, d in enumerate(days) if d["day"] >= SPLIT_DATE]
    if len(sys.argv) > 1 and sys.argv[1] == "time":
        i = test_idx[0]; t0 = time.time(); pl = plan_day(*forecast_for(days, i, "oracle"), days[i]["e0"]); print("one solve s:", round(time.time() - t0, 2), "obj", pl["obj"])
        ex = execute(days[i], pl); print("exec cost", day_metrics(days[i], ex)["cost_raw"], "vs fast-LP", day_metrics(days[i], lp_fast(days[i], kappa=0.7))["cost_raw"]); sys.exit()
    kinds = ["oracle", "persist-1d", "persist-7d"]
    plans = {k: {} for k in kinds}; t0 = time.time()
    for n, i in enumerate(test_idx):
        for k in kinds:
            pvf, lf = forecast_for(days, i, k); plans[k][i] = plan_day(pvf, lf, days[i]["e0"])
        if n % 10 == 0: print(n, round(time.time() - t0), "s", flush=True)
    import pickle; pickle.dump(dict(plans=plans, test_idx=test_idx), open(f"{OUT}/plans.pkl", "wb"))
    print("plans done", round(time.time() - t0), "s", flush=True)
