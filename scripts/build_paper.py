import copy, re, subprocess, zipfile, tempfile, os
import docx, pandas as pd
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml import etree

MODE = os.environ.get("EQ_MODE", "omml")
from ems_project import REPO, OUT
os.makedirs(REPO / "paper", exist_ok=True)
DST = str(REPO / "paper" / ("IEEE_Paper_v3.docx" if MODE == "omml" else "_IEEE_Paper_v3_imgeq.docx"))
R = OUT; F = str(REPO / "figures" / "paper")

# ================================================================== numbers (all read from result files)
main = pd.read_csv(f"{R}/table_main_test.csv", index_col=0); nt = pd.read_csv(f"{R}/table_no_tariff.csv", index_col=0)
sens = pd.read_csv(f"{R}/table_sensitivity.csv"); stress = pd.read_csv(f"{R}/table_stress_tests.csv")
co = pd.read_csv(f"{R}/table_carryover_continuous.csv"); var = pd.read_csv(f"{R}/table_variability_days.csv")
mon = pd.read_csv(f"{R}/table_monthly_net_cost.csv"); sw = pd.read_csv(f"{R}/table_dev_sweep_kappa.csv")
fc = pd.read_csv(f"{R}/table_forecast_comparison.csv", index_col=0); fe = pd.read_csv(f"{R}/table_forecast_errors.csv", index_col=0)
fs = pd.read_csv(f"{R}/table_forecast_stress.csv"); dg = pd.read_csv(f"{R}/table_data_diagnostics.csv", index_col=0)["value"].map(lambda v: v if v in ("True", "False") else float(v))
mload = pd.read_csv(f"{R}/table_monthly_mean_load.csv", index_col=0).iloc[:, 0]
B, LPP, LPG, MEAS = ("rule-based baseline (PV-only charging)", "LP, PV-only charging", "LP, grid charging allowed", "measured (recorded operation)")
f0 = lambda x: f"{x:,.0f}"; f1 = lambda x: f"{x:,.1f}"; pct = lambda a, b: 100 * (a - b) / b
nb, ng, npv = main.loc[B, "net_cost_cu"], main.loc[LPG, "net_cost_cu"], main.loc[LPP, "net_cost_cu"]
sav_g, sav_p = -pct(ng, nb), -pct(npv, nb)
imp_b, imp_g = main.loc[B, "grid_import_kWh"], main.loc[LPG, "grid_import_kWh"]; imp_up = pct(imp_g, imp_b)
raw_b, raw_g = main.loc[B, "grid_cost_cu"], main.loc[LPG, "grid_cost_cu"]
co_g = -co.loc[co.controller == LPG, "grid_cost_vs_baseline_%"].iloc[0]; co_p = -co.loc[co.controller == LPP, "grid_cost_vs_baseline_%"].iloc[0]
co_net_g = -co.loc[co.controller == LPG, "net_cost_vs_baseline_%"].iloc[0]
nt_b = nt.loc["rule-based baseline"]; nt_d = nt.loc["LP, objective as in draft (no stored-energy value)"]
sg = stress.set_index(["scenario", "controller"]); ssav = lambda sc: -pct(sg.loc[(sc, LPG), "net_cost_cu"], sg.loc[(sc, B), "net_cost_cu"])
vs = var.set_index(["subset", "controller"]); vsav = lambda sub, c: -pct(vs.loc[(sub, c), "net_cost_cu"], vs.loc[(sub, B), "net_cost_cu"])
MN = {2: "February", 3: "March", 4: "April", 5: "May", 6: "June", 7: "July", 8: "August", 9: "September", 10: "October", 11: "November", 12: "December"}
col = "LP, grid charging allowed: saving vs baseline %"
neg = [MN[m] for m in mon.loc[mon[col] < 0, "month"].astype(int)]; neg_s = ", ".join(neg[:-1]) + " and " + neg[-1]
n_pos = int((mon[col] > 0).sum()); meas_vs_lp = -pct(ng, main.loc[MEAS, "net_cost_cu"])
k_lo = sw[(sw.grid_charge == True) & (sw.kappa == 0.6)].net_cost_cu.iloc[0]; k_hi = sw[(sw.grid_charge == True) & (sw.kappa == 0.7)].net_cost_cu.iloc[0]
FB, FLP, FP1, FP7, FOR = ("rule-based baseline", "LP grid-charge (forecast-free)", "Day-ahead LP, previous-day forecast", "Day-ahead LP, same-weekday forecast", "Day-ahead LP, perfect forecast")
fsav = lambda k: -pct(fc.loc[k, "net_cost_cu"], fc.loc[FB, "net_cost_cu"])
fst = fs.set_index(["scenario", "controller"]).net_cost_cu
FO_U = "Day-ahead LP, forecast of unperturbed day"
negmonth_loads = ", ".join(f"{mload[m]:.1f}" for m in (4, 6, 12)); good_lo, good_hi = min(mload[9], mload[10], mload[11]), max(mload[9], mload[10], mload[11])

# ================================================================== references (verified against publisher / repository records)
REFS = {
 "khalid": "M. Khalid, \u201cSmart grids and renewable energy systems: Perspectives and grid integration challenges,\u201d Energy Strategy Rev., vol. 51, Art. no. 101299, Jan. 2024, doi: 10.1016/j.esr.2024.101299.",
 "rehmani": "M. H. Rehmani, M. Reisslein, A. Rachedi, M. Erol-Kantarci, and M. Radenkovic, \u201cIntegrating renewable energy resources into the smart grid: Recent developments in information and communication technologies,\u201d IEEE Trans. Ind. Informat., vol. 14, no. 7, pp. 2814\u20132825, Jul. 2018, doi: 10.1109/TII.2018.2819169.",
 "rouholamini": "M. Rouholamini et al., \u201cA review of modeling, management, and applications of grid-connected Li-ion battery storage systems,\u201d IEEE Trans. Smart Grid, vol. 13, no. 6, pp. 4505\u20134524, Nov. 2022, doi: 10.1109/TSG.2022.3188598.",
 "hesse": "H. C. Hesse, M. Schimpe, D. Kucevic, and A. Jossen, \u201cLithium-ion battery storage for the grid\u2014A review of stationary battery storage system design tailored for applications in modern power grids,\u201d Energies, vol. 10, no. 12, Art. no. 2107, Dec. 2017, doi: 10.3390/en10122107.",
 "palma": "R. Palma-Behnke et al., \u201cA microgrid energy management system based on the rolling horizon strategy,\u201d IEEE Trans. Smart Grid, vol. 4, no. 2, pp. 996\u20131006, Jun. 2013, doi: 10.1109/TSG.2012.2231440.",
 "parisio": "A. Parisio, E. Rikos, and L. Glielmo, \u201cA model predictive control approach to microgrid operation optimization,\u201d IEEE Trans. Control Syst. Technol., vol. 22, no. 5, pp. 1813\u20131827, Sep. 2014, doi: 10.1109/TCST.2013.2295737.",
 "beaudin": "M. Beaudin and H. Zareipour, \u201cHome energy management systems: A review of modelling and complexity,\u201d Renew. Sustain. Energy Rev., vol. 45, pp. 318\u2013335, 2015, doi: 10.1016/j.rser.2015.01.046.",
 "olivares": "D. E. Olivares et al., \u201cTrends in microgrid control,\u201d IEEE Trans. Smart Grid, vol. 5, no. 4, pp. 1905\u20131919, Jul. 2014, doi: 10.1109/TSG.2013.2295514.",
 "luthander": "R. Luthander, J. Wid\u00e9n, D. Nilsson, and J. Palm, \u201cPhotovoltaic self-consumption in buildings: A review,\u201d Appl. Energy, vol. 142, pp. 80\u201394, Mar. 2015, doi: 10.1016/j.apenergy.2014.12.028.",
 "ratnam": "E. L. Ratnam, S. R. Weller, and C. M. Kellett, \u201cAn optimization-based approach to scheduling residential battery storage with solar PV: Assessing customer benefit,\u201d Renew. Energy, vol. 75, pp. 123\u2013134, 2015, doi: 10.1016/j.renene.2014.09.008.",
 "torres": "D. Torres, J. Crichigno, G. Padilla, and R. Rivera, \u201cScheduling coupled photovoltaic, battery and conventional energy sources to maximize profit using linear programming,\u201d Renew. Energy, vol. 72, pp. 284\u2013290, 2014, doi: 10.1016/j.renene.2014.07.006.",
 "babacan": "O. Babacan, E. L. Ratnam, V. R. Disfani, and J. Kleissl, \u201cDistributed energy storage system scheduling considering tariff structure, energy arbitrage and solar PV penetration,\u201d Appl. Energy, vol. 205, pp. 1384\u20131393, 2017, doi: 10.1016/j.apenergy.2017.08.025.",
 "talent": "O. Talent and H. Du, \u201cOptimal sizing and energy scheduling of photovoltaic-battery systems under different tariff structures,\u201d Renew. Energy, vol. 129, pp. 513\u2013526, 2018, doi: 10.1016/j.renene.2018.06.016.",
 "nanmaran": "R. Nanmaran, K. B. Kishore Mohan, R. Sindhuja, S. Srimathi, G. Gulothungan, and R. Ramasamy, \u201cDeveloping Simulink model of microgrid energy management system and optimizing electricity cost using linear optimization approach,\u201d in Computing Technologies for Sustainable Development (Commun. Comput. Inf. Sci., vol. 2362). Cham, Switzerland: Springer, 2025, pp. 69\u201380, doi: 10.1007/978-3-031-82386-2_6.",
 "kani": "J. Shanmuga Kani and M. Ulagammai, \u201cIntegrated renewable energy storage system with enhanced self-adaptive differential evolution algorithm on profit maximization,\u201d Elect. Power Compon. Syst., vol. 52, no. 8, pp. 1474\u20131483, 2024.",
 "nottrott": "A. Nottrott, J. Kleissl, and B. Washom, \u201cEnergy dispatch schedule optimization and cost benefit analysis for grid-connected, photovoltaic-battery storage systems,\u201d Renew. Energy, vol. 55, pp. 230\u2013240, 2013, doi: 10.1016/j.renene.2012.12.036.",
 "nge": "C. L. Nge, I. U. Ranaweera, O.-M. Midtg\u00e5rd, and L. Norum, \u201cA real-time energy management system for smart grid integrated photovoltaic generation with battery storage,\u201d Renew. Energy, vol. 130, pp. 774\u2013785, 2019, doi: 10.1016/j.renene.2018.06.073.",
 "parisio2": "A. Parisio, E. Rikos, G. Tzamalis, and L. Glielmo, \u201cUse of model predictive control for experimental microgrid optimization,\u201d Appl. Energy, vol. 115, pp. 37\u201346, 2014, doi: 10.1016/j.apenergy.2013.10.027.",
 "dataset": "J. M. Cespedes Pi\u00f1a, \u201cPV_Battery_EMS_Operational_Dataset,\u201d Mendeley Data, Version 1, May 2026, doi: 10.17632/p4bvdjrgzr.1.",
 "numpy": "C. R. Harris et al., \u201cArray programming with NumPy,\u201d Nature, vol. 585, no. 7825, pp. 357\u2013362, Sep. 2020, doi: 10.1038/s41586-020-2649-2.",
 "scipy": "P. Virtanen et al., \u201cSciPy 1.0: Fundamental algorithms for scientific computing in Python,\u201d Nat. Methods, vol. 17, no. 3, pp. 261\u2013272, Mar. 2020, doi: 10.1038/s41592-019-0686-2.",
 "highs": "Q. Huangfu and J. A. J. Hall, \u201cParallelizing the dual revised simplex method,\u201d Math. Program. Comput., vol. 10, no. 1, pp. 119\u2013142, 2018, doi: 10.1007/s12532-017-0130-5.",
}
order = []
def cite(*keys):
    for k in keys:
        if k not in order: order.append(k)
    return ", ".join(f"[{order.index(k) + 1}]" for k in keys)

# ================================================================== numbering (declared in order of appearance)
FIGS = ["monthly", "days", "arch", "sweep", "controller", "netcost", "monthcost", "stress"]
TABS = ["notariff", "tariff", "forecast", "sens", "stress"]
fn = lambda k: f"Fig. {FIGS.index(k) + 1}"
ROM = ["I", "II", "III", "IV", "V", "VI"]; tn = lambda k: f"Table {ROM[TABS.index(k)]}"; TN = lambda k: f"TABLE {ROM[TABS.index(k)]}"
EQ = {  # in order of appearance in the text; multi-letter subscripts wrapped in \mathrm automatically
 "data": r"P_{L}=P_{PV}-P_{BAT}-P_{GRID}",
 "obj": r"\begin{aligned}J&=c_g(t)\,(P_{GL}+P_{GB})-c_x P_X\\&\quad+\lambda_b\,(P_{PB}+P_{GB}+P_{BL})+\lambda_c P_C\\&\quad-v\left[\eta\,(P_{PB}+P_{GB})-P_{BL}/\eta\right]\end{aligned}",
 "value": r"v=\kappa\,\eta\,\max_{\tau}\,c_g(\tau)",
 "loadbal": r"P_{PL}+P_{BL}+P_{GL}=P_{L}",
 "pvalloc": r"P_{PL}+P_{PB}+P_{X}+P_{C}=P_{PV}",
 "chargelim": r"0\le P_{PB}+P_{GB}\le\min\left\{P^{\mathrm{max}}_{ch},\;\frac{E_{\mathrm{max}}-E}{\eta\,\Delta t}\right\}",
 "dislim": r"0\le P_{BL}\le\min\left\{P^{\mathrm{max}}_{dis},\;\frac{(E-E_{\mathrm{min}})\,\eta}{\Delta t}\right\}",
 "update": r"E(t+\Delta t)=E(t)+\eta\,(P_{PB}+P_{GB})\,\Delta t-P_{BL}\,\Delta t/\eta",
 "basesurplus": r"P_{PB}=\min\left\{P_{PV}-P_L,\;P^{\mathrm{max}}_{ch},\;\frac{E_{\mathrm{max}}-E}{\eta\,\Delta t}\right\}",
 "basedeficit": r"\begin{aligned}P_{BL}&=\min\left\{P_L-P_{PV},\;P^{\mathrm{max}}_{dis},\;\frac{(E-E_{\mathrm{min}})\,\eta}{\Delta t}\right\}\\P_{GL}&=P_L-P_{PV}-P_{BL}\end{aligned}",
 "gd": r"\mathrm{GD}=\frac{\sum_t P_{GL}(t)\,\Delta t}{\sum_t P_L(t)\,\Delta t}\times 100\%",
 "upv": r"U_{PV}=\frac{\sum_t\left[P_{PL}(t)+P_{PB}(t)\right]\Delta t}{\sum_t P_{PV}(t)\,\Delta t}\times 100\%",
 "cr": r"\mathrm{CR}=\frac{\sum_t P_C(t)\,\Delta t}{\sum_t P_{PV}(t)\,\Delta t}\times 100\%",
 "cnet": r"\begin{aligned}C_{net}&=\sum_t\left[c_g(t)\,(P_{GL}+P_{GB})-c_x P_X\right]\Delta t\\&\quad-c_{ref}\,(E_{end}-E_{start})\end{aligned}",
}
EQL = {
 "data": [r"P_{\mathrm{L}}=P_{\mathrm{PV}}-P_{\mathrm{BAT}}-P_{\mathrm{GRID}}"],
 "obj": [r"J=c_g(t)\,(P_{\mathrm{GL}}+P_{\mathrm{GB}})-c_x P_{\mathrm{X}}", r"\quad+\lambda_b\,(P_{\mathrm{PB}}+P_{\mathrm{GB}}+P_{\mathrm{BL}})+\lambda_c P_{\mathrm{C}}", r"\quad-v\,[\eta\,(P_{\mathrm{PB}}+P_{\mathrm{GB}})-P_{\mathrm{BL}}/\eta]"],
 "value": [r"v=\kappa\,\eta\,\max_{\tau}\,c_g(\tau)"],
 "loadbal": [r"P_{\mathrm{PL}}+P_{\mathrm{BL}}+P_{\mathrm{GL}}=P_{\mathrm{L}}"],
 "pvalloc": [r"P_{\mathrm{PL}}+P_{\mathrm{PB}}+P_{\mathrm{X}}+P_{\mathrm{C}}=P_{\mathrm{PV}}"],
 "chargelim": [r"0\leq P_{\mathrm{PB}}+P_{\mathrm{GB}}\leq\min\{P^{\mathrm{max}}_{\mathrm{ch}},\,(E_{\mathrm{max}}-E)/(\eta\,\Delta t)\}"],
 "dislim": [r"0\leq P_{\mathrm{BL}}\leq\min\{P^{\mathrm{max}}_{\mathrm{dis}},\,(E-E_{\mathrm{min}})\,\eta/\Delta t\}"],
 "update": [r"E(t+\Delta t)=E(t)+\eta\,(P_{\mathrm{PB}}+P_{\mathrm{GB}})\,\Delta t-P_{\mathrm{BL}}\,\Delta t/\eta"],
 "basesurplus": [r"P_{\mathrm{PB}}=\min\{P_{\mathrm{PV}}-P_{\mathrm{L}},\,P^{\mathrm{max}}_{\mathrm{ch}},\,(E_{\mathrm{max}}-E)/(\eta\,\Delta t)\}"],
 "basedeficit": [r"P_{\mathrm{BL}}=\min\{P_{\mathrm{L}}-P_{\mathrm{PV}},\,P^{\mathrm{max}}_{\mathrm{dis}},\,(E-E_{\mathrm{min}})\,\eta/\Delta t\}", r"P_{\mathrm{GL}}=P_{\mathrm{L}}-P_{\mathrm{PV}}-P_{\mathrm{BL}}"],
 "gd": [r"\mathrm{GD}=\frac{\sum_t P_{\mathrm{GL}}(t)\,\Delta t}{\sum_t P_{\mathrm{L}}(t)\,\Delta t}\times 100\%"],
 "upv": [r"U_{\mathrm{PV}}=\frac{\sum_t [P_{\mathrm{PL}}(t)+P_{\mathrm{PB}}(t)]\,\Delta t}{\sum_t P_{\mathrm{PV}}(t)\,\Delta t}\times 100\%"],
 "cr": [r"\mathrm{CR}=\frac{\sum_t P_{\mathrm{C}}(t)\,\Delta t}{\sum_t P_{\mathrm{PV}}(t)\,\Delta t}\times 100\%"],
 "cnet": [r"C_{\mathrm{net}}=\sum_t [c_g(t)\,(P_{\mathrm{GL}}+P_{\mathrm{GB}})-c_x P_{\mathrm{X}}]\,\Delta t", r"\quad-c_{\mathrm{ref}}\,(E_{\mathrm{end}}-E_{\mathrm{start}})"],
}
EQ["dayahead"] = r"\begin{aligned}J_{DA}&=\sum_{t=1}^{T}\left[c_g(t)\,(P_{GL}+P_{GB})-c_x P_X\right]\Delta t\\&\quad+\sum_{t=1}^{T}\left[\lambda_b\,(P_{PB}+P_{GB}+P_{BL})+\lambda_c P_C\right]\Delta t\\&\quad-c_{ref}\,E(T)\end{aligned}"
EQ["mae"] = r"\mathrm{MAE}=\frac{\sum_t\left|\hat{P}(t)-P(t)\right|}{\sum_t P(t)}\times 100\%"
EQ["saving"] = r"S=\frac{C^{\mathrm{base}}_{net}-C_{net}}{C^{\mathrm{base}}_{net}}\times 100\%"
EQL["dayahead"] = [r"J_{\mathrm{DA}}=\sum_{t=1}^{T}[c_g(t)\,(P_{\mathrm{GL}}+P_{\mathrm{GB}})-c_x P_{\mathrm{X}}]\,\Delta t", r"\quad+\sum_{t=1}^{T}[\lambda_b\,(P_{\mathrm{PB}}+P_{\mathrm{GB}}+P_{\mathrm{BL}})+\lambda_c P_{\mathrm{C}}]\,\Delta t", r"\quad-c_{\mathrm{ref}}\,E(T)"]
EQL["mae"] = [r"\mathrm{MAE}=\frac{\sum_t\left|\hat{P}(t)-P(t)\right|}{\sum_t P(t)}\times 100\%"]
EQL["saving"] = [r"S=\frac{C^{\mathrm{base}}_{\mathrm{net}}-C_{\mathrm{net}}}{C^{\mathrm{base}}_{\mathrm{net}}}\times 100\%"]
ORDER = ["data", "obj", "value", "loadbal", "pvalloc", "chargelim", "dislim", "update", "basesurplus", "basedeficit", "dayahead", "mae", "gd", "upv", "cr", "cnet", "saving"]
EQ = {k: EQ[k] for k in ORDER}
EQN = {k: i + 1 for i, k in enumerate(EQ)}; en = lambda k: f"({EQN[k]})"

def to_omml(latex):
    latex = re.sub(r"_\{([A-Za-z]{2,})\}", r"_{\\mathrm{\1}}", latex); latex = re.sub(r"_\{(ch|dis)\}", r"_{\\mathrm{\1}}", latex)
    with tempfile.TemporaryDirectory() as td:
        open(f"{td}/e.md", "w").write(f"$${latex}$$\n"); subprocess.run(["pandoc", f"{td}/e.md", "-o", f"{td}/e.docx"], check=True)
        x = zipfile.ZipFile(f"{td}/e.docx").read("word/document.xml")
    root = etree.fromstring(x); ns = {"m": "http://schemas.openxmlformats.org/officeDocument/2006/math"}; M = "{%s}" % ns["m"]
    om = root.find(".//m:oMathPara", ns)
    for r in om.iter(M + "r"):
        rpr = etree.Element(qn("w:rPr")); rf = etree.SubElement(rpr, qn("w:rFonts"))
        for a in ("ascii", "hAnsi"): rf.set(qn(f"w:{a}"), "Cambria Math")
        etree.SubElement(rpr, qn("w:sz")).set(qn("w:val"), "20"); first = r[0]
        (first.addnext(rpr) if first.tag == M + "rPr" else r.insert(0, rpr))
    for tag, order_ in (("dPr", ["begChr", "sepChr", "endChr", "grow", "shp", "ctrlPr"]), ("mcPr", ["count", "mcJc"])):
        for el in om.iter(M + tag):
            kids = sorted(list(el), key=lambda e: order_.index(etree.QName(e).localname) if etree.QName(e).localname in order_ else 99)
            for k in list(el): el.remove(k)
            for k in kids: el.append(k)
    return om

EQDIR = tempfile.mkdtemp()
def eq_png(key):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.rcParams["mathtext.fontset"] = "stix"; lines = EQL[key]; os.makedirs(EQDIR, exist_ok=True); path = f"{EQDIR}/{key}.png"
    fig = plt.figure(figsize=(6, 0.21 * len(lines) + 0.08), dpi=300)
    for i, ln in enumerate(lines): fig.text(0.0, 1 - (i + 0.62) / len(lines), f"${ln}$", fontsize=10, va="center", ha="left")
    fig.savefig(path, bbox_inches="tight", pad_inches=0.015, facecolor="white"); plt.close(fig)
    from PIL import Image; w, h = Image.open(path).size; return path, w / 300.0


# ================================================================== IEEE conference format layer (matches the reference PDF)
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
CENTER, JUSTIFY, LEFT = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.JUSTIFY, WD_ALIGN_PARAGRAPH.LEFT
d = docx.Document()
sec0 = d.sections[0]
sec0.page_width, sec0.page_height = Inches(8.5), Inches(11)
sec0.left_margin = sec0.right_margin = Inches(0.625); sec0.top_margin = Inches(0.75); sec0.bottom_margin = Inches(0.75)
nst = d.styles["Normal"]; nst.font.name = "Times New Roman"; nst.font.size = Pt(10)
for a in ("eastAsia", "cs"): nst.element.rPr.rFonts.set(qn(f"w:{a}"), "Times New Roman")
nst.paragraph_format.space_before = Pt(0); nst.paragraph_format.space_after = Pt(0); nst.paragraph_format.line_spacing = 1.0
state = {"after_eq": False}
SMALLW = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "nor", "of", "on", "or", "the", "to"}
def tc(t):
    out = []
    for wi, w in enumerate(t.split(" ")):
        parts, np_ = w.split("-"), []
        for pi, p in enumerate(parts):
            if p.isupper() and len(p) > 1: np_.append(p)
            elif (wi > 0 or pi > 0) and p.lower() in SMALLW: np_.append(p.lower())
            else: np_.append(p[:1].upper() + p[1:])
        out.append("-".join(np_))
    return " ".join(out)
def _run(p, t, size, bold, italic):
    r = p.add_run(t)
    if size: r.font.size = Pt(size)
    if bold is not None: r.bold = bold
    if italic is not None: r.italic = italic
    return r
def rich(p, text, size=None, bold=None, italic=None):
    pos = 0
    for m in re.finditer(r"\[\[(.+?)\]\]", text):
        if m.start() > pos: _run(p, text[pos:m.start()], size, bold, italic)
        base, _, sub = m.group(1).partition("|"); _run(p, base, size, bold, True)
        if sub: _run(p, sub, size, bold, False).font.subscript = True
        pos = m.end()
    if pos < len(text): _run(p, text[pos:], size, bold, italic)
def _par(align=JUSTIFY, before=0, after=0, keep=False, first=0.0):
    p = d.add_paragraph(); p.alignment = align; pf = p.paragraph_format
    pf.space_before, pf.space_after, pf.keep_with_next, pf.first_line_indent = Pt(before), Pt(after), keep, Inches(first)
    return p
def PAR(text):
    cont = state["after_eq"] and text[:1].islower()
    p = _par(first=0.0 if cont else 0.14); state["after_eq"] = False; rich(p, text, size=10); return p
def H1(text):
    m = re.match(r"^([IVX]+\.)\s+(.*)$", text); num, rest = (m.group(1), m.group(2)) if m else ("", text)
    if rest.isupper(): rest = rest.lower()
    p = _par(CENTER, before=10, after=4, keep=True); r = p.add_run((num + "\u2002" if num else "") + tc(rest)); r.font.size = Pt(10); r.font.small_caps = True
    state["after_eq"] = False; return p
def H2(text):
    m = re.match(r"^([A-F]\.)\s+(.*)$", text); num, rest = m.group(1), m.group(2)
    p = _par(LEFT, before=6, after=3, keep=True); r = p.add_run(num + "\u2002" + tc(rest)); r.italic = True; r.font.size = Pt(10)
    state["after_eq"] = False; return p
S = lambda b, s=None: f"[[{b}|{s}]]" if s else f"[[{b}]]"
def caption(text, bold=False, italic=False, above=False):
    p = _par(CENTER, before=2, after=8); rich(p, text, size=8, bold=bold, italic=italic); state["after_eq"] = False; return p
def tcap(key, title):
    p = _par(CENTER, before=8, after=3, keep=True); _run(p, f"TABLE {ROM[TABS.index(key)]}", 8, None, None); p.add_run().add_break()
    r = _run(p, title, 8, None, None); r.font.small_caps = True; state["after_eq"] = False; return p
def figure(key, text, width=3.45):
    p = _par(CENTER, before=4, after=0, keep=True); p.add_run().add_picture(f"{F}/{key}.png", width=Inches(width))
    caption(f"{fn(key)}. {text}")
def grid(t, widths):
    for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths): gc.set(qn("w:w"), str(int(w * 1440)))
    tw = t._tbl.tblPr.find(qn("w:tblW"))
    if tw is None:
        tw = OxmlElement("w:tblW"); t._tbl.tblPr.append(tw)
    tw.set(qn("w:w"), str(int(sum(widths) * 1440))); tw.set(qn("w:type"), "dxa")
def _borders(t, header_rule=True):
    tblPr = t._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge, val in (("top", "single"), ("left", "nil"), ("bottom", "single"), ("right", "nil"), ("insideH", "nil"), ("insideV", "nil")):
        e = OxmlElement(f"w:{edge}"); e.set(qn("w:val"), val)
        if val == "single": e.set(qn("w:sz"), "6"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), "000000")
        b.append(e)
    anchor = next((tblPr.find(qn(f"w:{n}")) for n in ("shd", "tblLayout", "tblCellMar", "tblLook") if tblPr.find(qn(f"w:{n}")) is not None), None)
    (anchor.addprevious(b) if anchor is not None else tblPr.append(b))
    mar = OxmlElement("w:tblCellMar")
    for edge, w in (("top", 15), ("left", 50), ("bottom", 15), ("right", 50)):
        e = OxmlElement(f"w:{edge}"); e.set(qn("w:w"), str(w)); e.set(qn("w:type"), "dxa"); mar.append(e)
    look = tblPr.find(qn("w:tblLook"))
    (look.addprevious(mar) if look is not None else tblPr.append(mar))
    if header_rule:
        for c in t.rows[0].cells:
            tcPr = c._tc.get_or_add_tcPr(); tb = OxmlElement("w:tcBorders"); e = OxmlElement("w:bottom")
            e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), "000000"); tb.append(e); tcPr.append(tb)
def make_table(rows, widths):
    k = 3.5 / sum(widths); widths = [w * k for w in widths]
    t = d.add_table(rows=len(rows), cols=len(rows[0])); t.autofit = False
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.width = Inches(widths[j]); c.text = ""; p = c.paragraphs[0]; run = p.add_run(str(val)); run.font.size = Pt(8); run.bold = (i == 0)
            p.alignment = LEFT if j == 0 else CENTER; p.paragraph_format.space_after = Pt(0); p.paragraph_format.space_before = Pt(0)
    grid(t, widths); _borders(t); state["after_eq"] = False; return t
def spacer(h=3):
    p = _par(LEFT); p.paragraph_format.line_spacing = Pt(h)
def equation(key):
    t = d.add_table(rows=1, cols=2); t.autofit = False; w = [3.1, 0.4]; grid(t, w)
    c0, c1 = t.cell(0, 0), t.cell(0, 1); c0.width, c1.width = Inches(w[0]), Inches(w[1])
    for c in (c0, c1): c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p0 = c0.paragraphs[0]; p0.paragraph_format.space_after = Pt(0); p0.paragraph_format.space_before = Pt(0)
    if MODE == "image":
        path, wi = eq_png(key); p0.alignment = CENTER if len(EQL[key]) == 1 else LEFT; p0.add_run().add_picture(path, width=Inches(min(wi, 3.05)))
    else: p0._p.append(to_omml(EQ[key]))
    p1 = c1.paragraphs[0]; p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT; p1.paragraph_format.space_after = Pt(0); p1.add_run(en(key)).font.size = Pt(10)
    spacer(3); state["after_eq"] = True
    d.paragraphs[-1].paragraph_format.keep_with_next = False

# ================================================================== front matter (title block single column; abstract, keywords and body in two columns)
TITLE = "Forecast-Free Energy Allocation for Grid-Connected PV\u2013Battery Systems: A Rule-Based Versus Linear-Programming Evaluation"
p = _par(CENTER, before=0, after=8); r = p.add_run(TITLE); r.font.size = Pt(24)
p = _par(CENTER, after=0); r = p.add_run("Jaisree B"); r.font.size = Pt(10)
p = _par(CENTER, after=0); r = p.add_run("Department of Artificial Intelligence and Data Science, Saveetha Engineering College, Chennai, India"); r.font.size = Pt(9); r.italic = True
p = _par(CENTER, after=10); r = p.add_run("jaisree692006@gmail.com"); r.font.size = Pt(9); r.italic = True
sec2 = d.add_section(WD_SECTION.CONTINUOUS)
cols = sec2._sectPr.find(qn("w:cols"))
if cols is None:
    cols = OxmlElement("w:cols"); sec2._sectPr.find(qn("w:pgMar")).addnext(cols)
cols.set(qn("w:num"), "2"); cols.set(qn("w:space"), "360")
ABSTRACT = ("Integrating photovoltaic (PV) generation into distribution networks requires energy-management strategies that coordinate PV output, demand, battery storage and grid exchange. "
    "Predictive strategies depend on forecasts, whose errors can degrade battery scheduling. This paper evaluates a forecast-free energy-allocation controller for a grid-connected PV\u2013battery system "
    "and measures what forecast information would add. Every minute the controller solves a small linear program (LP) using only the present PV power, load, battery state of charge and a known "
    "time-of-use tariff. It is compared with a rule-based baseline and with day-ahead LP planners that use perfect or naive forecasts, on 255 days of one-minute operational data "
    "(parameters tuned on February\u2013August 2019, results on the 90 days from 1 September to 22 December). Without a time-varying tariff the LP gives no improvement: it reproduces the baseline when "
    f"stored energy is valued and is worse when it is not. Under an assumed three-band tariff, the LP reduced net energy cost by {sav_g:.1f}% against the baseline, about half of the {fsav(FOR):.1f}% achieved by a "
    f"perfect-forecast day-ahead LP and more than day-ahead planning with persistence forecasts ({fsav(FP1):.1f}\u2013{fsav(FP7):.1f}%). It matched a hand-written time-of-use rule, required {imp_up:.0f}% more imported energy, "
    f"and lost money on low-load days. The savings depend on the assumed tariff and battery parameters.")
for lab, txt, after in (("Abstract", ABSTRACT, 6), ("Keywords", "Smart grid, energy management system, photovoltaic generation, battery energy storage, linear programming, time-of-use tariff, forecast uncertainty.", 4)):
    p = _par(JUSTIFY, after=after, first=0.14); _run(p, lab, 9, True, True); _run(p, "\u2014" + txt, 9, True, False)

# ================================================================== I. INTRODUCTION
H1("I. INTRODUCTION")
PAR(f"Smart grids improve the monitoring, control and coordination of electricity generation and consumption, and the growing share of variable renewable sources, particularly photovoltaic (PV) generation, "
    f"makes that coordination harder {cite('khalid')}, {cite('rehmani')}. Battery energy storage can absorb PV surplus and release energy when generation is weak, but its value depends on when it is charged and "
    f"discharged {cite('rouholamini')}, {cite('hesse')}. A grid-connected energy-management system (EMS) must therefore balance PV output, load, battery limits and exchange with the utility grid at every time step.")
PAR(f"Many EMS designs plan ahead with forecasts of PV output and load, for example rolling-horizon and model predictive control {cite('palma')}, {cite('parisio')}. Their performance depends on forecast quality, and "
    f"forecast uncertainty is a recognized difficulty in home energy management {cite('beaudin')}. This paper asks a narrower and more practical question: using only current measurements and a known tariff, when "
    f"does an optimization-based allocation improve on a simple rule-based one, and how much would forecast information add?")
PAR("The contributions are: (i) a reproducible comparison of a rule-based baseline and a forecast-free per-minute LP on 255 days of one-minute operational data from a grid-connected PV\u2013battery system; "
    "(ii) a demonstration of when the LP gives no benefit: without a time-varying tariff it equals the baseline (or is worse without a stored-energy term), and with a tariff it equals a hand-written "
    "time-of-use rule; (iii) a value-of-information analysis that places the forecast-free LP between day-ahead planning with naive forecasts and with a perfect forecast; and (iv) data diagnostics, namely a "
    "discrepancy between the dataset documentation and the data in the battery sign convention, an explanation of the depleted-battery and zero-load periods, and an explanation of the months with negative savings.")
H2("A. Problem Statement")
PAR("A fixed-priority controller may fail to use surplus renewable energy when battery capacity is limited, may discharge the battery unnecessarily, or may import grid electricity when a better allocation exists. "
    "The problem is to choose feasible power flows at each time step, keeping the power balance and the battery operating limits, so as to reduce grid imports or cost and avoid wasting renewable energy.")
H2("B. Objectives")
PAR("The objectives are to analyze one-minute PV, load, battery and grid measurements; define a transparent rule-based baseline; formulate a constrained allocation problem; compare the strategies with the same "
    "metrics; quantify how much forecast information would improve on a forecast-free controller; and identify the conditions under which the optimization helps.")

# ================================================================== II. RELATED WORK
H1("II. RELATED WORK")
PAR(f"Reviews of renewable integration in smart grids discuss storage, flexibility and information and communication technologies {cite('khalid')}, {cite('rehmani')}. Battery-specific reviews cover the modelling, "
    f"management and applications of grid-connected lithium-ion storage {cite('rouholamini')} and the design of stationary storage systems, including a short analysis of optimization approaches for sizing, "
    f"positioning and dispatch {cite('hesse')}. Microgrid control is reviewed in {cite('olivares')}, which classifies strategies into primary, secondary and tertiary levels and covers model predictive control. "
    f"PV self-consumption can be raised by energy storage and by load management {cite('luthander')}, and home energy management faces challenges such as forecast uncertainty and computational limits {cite('beaudin')}.")
PAR(f"Optimization-based scheduling of PV\u2013battery systems has been studied with several formulations. Quadratic programming was used to schedule residential batteries with PV and evaluated on measured data from "
    f"145 customers {cite('ratnam')}; linear programming was used to schedule coupled PV, battery and conventional sources to maximize profit {cite('torres')}; and convex optimization was used to schedule storage under "
    f"time-of-use and demand-charge tariffs with real 30-min data of 53 customers {cite('babacan')}. Tariff structure also shapes mixed-integer sizing and scheduling {cite('talent')}. Linear optimization has been used "
    f"to reduce the electricity cost of a Simulink-modelled microgrid EMS {cite('nanmaran')}, and a differential-evolution algorithm has been applied to profit maximization in a system with solar, battery and thermal "
    f"sources {cite('kani')}. An LP for peak net-load and demand-charge management in a PV\u2013battery system was compared with off-peak charging/on-peak discharging rules; the LP used PV and load forecasts, whereas the "
    f"simple rules used none {cite('nottrott')}.")
PAR(f"Real-time and predictive EMS designs include a real-time system for PV with battery storage {cite('nge')}, a rolling-horizon EMS that solves a mixed-integer problem based on forecasting models at each step "
    f"{cite('palma')}, and model predictive control formulations of microgrid operation using mixed-integer linear programming {cite('parisio')}, with experimental results on a microgrid in Athens {cite('parisio2')}.")
PAR(f"The predictive approaches {cite('palma')}, {cite('parisio')}, {cite('parisio2')} and the LP in {cite('nottrott')} rely on forecasts of PV and load. The present study differs in three ways: the controller uses no forecast; "
    f"it is evaluated on one-minute operational data against a rule-based baseline, a hand-written time-of-use rule and day-ahead planners with perfect and naive forecasts; and it reports the conditions in which the "
    f"optimization gives no benefit. The intention is a transparent evaluation, not a claim that real-time energy management is new.")

# ================================================================== III. DATASET
H1("III. DATASET AND PREPROCESSING")
PAR(f"The study uses the PV_Battery_EMS_Operational_Dataset published on Mendeley Data at one-minute resolution {cite('dataset')}. Variables include time (TIME), PV power ({S('P','PV')}, kW), load ({S('P','L')}, kW), "
    f"battery power ({S('P','BAT')}, kW), grid power ({S('P','GRID')}, kW), battery state of charge (SOC, %) and battery-energy fields. The data satisfy")
equation("data")
PAR(f"in every sample (maximum residual {dg['balance_max_abs_residual_kW (LOAD-(PV-BAT-GRID))']:.1f} kW).")
PAR(f"Sign convention. The dataset description states that positive {S('P','BAT')} represents discharging {cite('dataset')}. The data indicate the opposite. The recorded battery energy (DELTA_ESS, equal to SOC \u00d7 30.72 kWh) changes "
    f"each minute by exactly {S('P','BAT')}\u0394{S('t')}, and in all {int(dg['sign_test_samples (mid-range SOC, SOC changing)']):,} minutes with mid-range SOC and a change in energy the change has the same sign as {S('P','BAT')}. "
    f"When SOC reaches 100%, battery power falls to zero in {100*dg['share_of_SOC100_with_|P_BAT|<=0.05kW']:.0f}% of samples, as expected when a full battery stops charging. This paper therefore treats positive "
    f"{S('P','BAT')} as charging and positive {S('P','GRID')} as export to the grid, which is the convention under which (1) closes, and the discrepancy with the documentation should be confirmed with the dataset's authors. "
    f"The simulated controllers use only {S('P','PV')}, {S('P','L')} and the initial battery energy ESS_INI, so their results do not depend on this convention; only the recorded-operation reference and the statements about "
    f"the recorded system do.")
PAR(f"The daily CSV files were combined into one timestamped table of {int(dg['samples_total']):,} samples (255 days from 13 February to 22 December 2019, 1,440 samples per day). One file (20190313.csv) had a corrupted "
    f"first-column header, which was corrected; no duplicate timestamps or missing values remained. The data were split chronologically: 165 days (February\u2013August) were used to select parameters and the 90 days from "
    f"1 September to 22 December for testing. On average the PV system supplied 68.7 kWh per day against a load of 167.7 kWh per day, and the load is a nearly flat 17\u201319 kW block during working hours ({fn('monthly')} "
    f"and {fn('days')}). Recorded battery charging power reaches 41.2 kW, above the maximum PV output of 16.3 kW, so the recorded system also charges from the grid.")
figure("monthly", "Average daily PV, load and grid import by month (recorded data).")
figure("days", "PV and load power on (a) a smooth-PV day and (b) a variable-PV day.")
PAR(f"Two features were retained as recorded and examined. First, SOC is 0% in {int(dg['SOC0_samples']):,} samples ({dg['SOC0_share_%']:.1f}%, {int(dg['SOC0_days'])} days); in {dg['SOC0_share_with_|P_BAT|<=0.05kW_%']:.1f}% of them the battery power is "
    f"zero and {dg['SOC0_share_in_episodes>=60min_%']:.0f}% lie in episodes of an hour or longer, so they represent a depleted, idle battery rather than isolated sensor dropouts. Second, the load is exactly zero in "
    f"{dg['daytime_zero_load_share_%']:.0f}% of daytime (08:00\u201316:00) samples. Half of these fall on {int(dg['near_idle_days (>=95% zero daytime load)'])} near-idle days (mean daily load "
    f"{dg['near_idle_mean_daily_load_kWh']:.1f} kWh against {dg['other_days_mean_daily_load_kWh']:.1f} kWh on other days; {int(dg['near_idle_days_weekend'])} of the {int(dg['near_idle_days (>=95% zero daytime load)'])} are Saturdays or Sundays), and "
    f"{dg['zero_load_on_working_days_leading_(late switch-on)_%']:.0f}% of the remainder are late switch-ons after 08:00.")
PAR("The dataset records an existing system, so a simulated controller decision is a counterfactual, not an observed outcome. The following assumptions are not contained in the dataset. "
    "(i) The battery operates between 0 and 30.72 kWh (ESS_MAX); the BDR_Min and BDR_Max fields describe each day's observed range, not design limits. (ii) Efficiency is 100% by default, consistent with the recorded "
    "SOC, which integrates battery power without losses; 95% and 90% are tested. (iii) Power limits are the maximum observed values, 16.3 kW discharge and 41.2 kW charge. (iv) Each simulated day starts from the recorded "
    "initial battery energy. (v) The tariff is an assumed three-band schedule, not a utility tariff: 4 currency units (cu) per kWh from 22:00 to 06:00, 6 cu from 06:00 to 18:00 and 9 cu from 18:00 to 22:00, with no "
    "export credit. (vi) Grid export is permitted, as the data contain export in 43% of samples.")

# ================================================================== IV. FRAMEWORK
H1("IV. PROPOSED FRAMEWORK")
H2("A. Architecture")
PAR(f"At each time step the framework takes in PV power, load, battery state of charge, battery limits and grid measurements ({fn('arch')}). A validation layer checks data quality and units; a feasibility layer "
    f"determines whether the battery can charge or discharge; and the allocation layer sends PV first to the load, then to the battery if there is surplus, and covers any deficit from the battery and the grid. "
    f"In the optimization version the allocation is chosen by minimizing an objective subject to the limits below. Only the current-minute measurements and the tariff schedule, which is known and not predicted, "
    f"are used. The framework was implemented in Python with NumPy {cite('numpy')} and SciPy {cite('scipy')}; the LP is solved with SciPy's linprog using the HiGHS solver {cite('highs')}.")
figure("arch", "Architecture of the energy-management framework: inputs, controller layers and the controlled power flows.")
H2("B. Decision Variables")
PAR(f"At time {S('t')} let {S('P','PV')} be the PV power and {S('P','L')} the load. The non-negative variables are PV to load ({S('P','PL')}), PV to battery ({S('P','PB')}), grid to battery ({S('P','GB')}, optional), battery to load "
    f"({S('P','BL')}), grid to load ({S('P','GL')}), exported PV ({S('P','X')}) and curtailed PV ({S('P','C')}). Export may be limited by an optional cap; PV that cannot be used, stored or exported is curtailed.")
H2("C. Objective Function")
PAR("At each time step the controller minimizes")
equation("obj")
PAR(f"where {S('c','g')}({S('t')}) is the tariff, {S('c','x')} the export price (zero here), {S('λ','b')} = 0.001 and {S('λ','c')} = 0.0001 are small throughput and curtailment weights, and {S('η')} is the one-way efficiency. "
    f"The value of one kWh left in the battery is")
equation("value")
PAR(f"that is, what it saves if released at the highest known tariff band, with {S('κ')} in (0, 1] chosen on the development period ({S('κ')} = 0.7, {fn('sweep')}). This stored-energy term is essential: with {S('v')} = 0 the "
    f"one-minute problem gives no credit for charging, and the LP never charges the battery (Section VII-A).")
H2("D. Constraints")
PAR("Power balance requires")
equation("loadbal"); equation("pvalloc")
PAR("with all variables non-negative. Charging and discharging are limited by the power ratings and by the energy headroom:")
equation("chargelim"); equation("dislim")
PAR(f"where {S('P','ch,max')} = 41.2 kW, {S('P','dis,max')} = 16.3 kW, {S('E','max')} = 30.72 kWh and {S('E','min')} = 0 unless stated. The battery energy {S('E')} evolves as")
equation("update")
PAR("Simultaneous charging and discharging is never optimal because it adds throughput cost without benefit. For all experiments an equivalent closed-form solution of the same LP was used for speed; on six randomly "
    "chosen days under four settings and on a stress-perturbed day it agreed with linprog exactly (maximum energy-state difference 0.0 kWh, maximum daily cost difference 0.0 cu).")
H2("E. Baseline Strategy")
PAR("The baseline uses a fixed priority: PV serves the load; surplus PV charges the battery; if PV is insufficient the battery discharges within its limits; and any remaining shortfall is imported:")
equation("basesurplus"); equation("basedeficit")
PAR("The baseline and the proposed controller use the same input data, battery limits, initial state of charge and evaluation intervals. A second reference, a hand-written time-of-use rule, fills the battery "
    "(PV first, then grid) outside the peak band, does not discharge outside the peak band, and discharges to cover deficits in the peak band.")

# ================================================================== V. EXPERIMENTAL DESIGN
H1("V. EXPERIMENTAL DESIGN")
PAR(f"All controllers were run on the same 90 test days with the same battery model. The parameter {S('κ')} was chosen on the 165 development days only: net cost fell from {k_lo/1000:.1f} to {k_hi/1000:.1f} \u00d7 10\u00b3 cu when "
    f"{S('κ')} rose from 0.6 to 0.7 and was unchanged for larger values ({fn('sweep')}). Four conditions were examined: the recorded data; four random PV drops per day (PV scaled by 0.2 for 10\u201320 min); four random "
    f"demand spikes per day (load scaled by 1.5 for 10\u201320 min); and both, each perturbed condition averaged over five random seeds. Sensitivity runs vary efficiency, SOC floor, export cap and tariff spread. A "
    f"continuous-operation test chains consecutive calendar days so that stored energy carries over.")
PAR("To measure what forecast information would add, three day-ahead planners were implemented. Each receives a forecast of PV and load for the whole day and solves one LP over the horizon of T = 1,440 minutes that minimizes")
equation("dayahead")
PAR(f"subject to the power balance, limits and battery dynamics (4)\u2013(8) written for the forecasts in place of the measurements, with {S('E')}(0) equal to the recorded initial energy and {S('E','min')} \u2264 {S('E')}({S('t')}) \u2264 {S('E','max')}. "
    f"The planned battery set-points are then executed against the actual PV and load, with the grid absorbing any mismatch. The forecast is (a) the actual day (perfect foresight, a lower bound on cost for this problem), "
    f"(b) the previous available day (persistence), or (c) the same weekday one week earlier (weekly persistence). In the stress tests the planners forecast the unperturbed day, so they do not anticipate the sudden events. "
    f"Persistence forecasts are deliberately simple; a better forecaster would be expected to lie between (b)\u2013(c) and (a). Forecast quality is measured by the mean absolute error relative to the actual energy,")
equation("mae")
PAR(f"where {S('P')} is the actual and {S('P','^')} the forecast PV or load power.".replace("[[P|^]]", "P\u0302"))
figure("sweep", "Development-period net cost versus the stored-energy value factor \u03ba.")

# ================================================================== VI. METRICS
H1("VI. PERFORMANCE METRICS")
PAR("Grid dependency is the grid energy supplied to the load divided by the total load energy, and local PV use is the share of PV energy used by the load or stored in the battery:")
equation("gd"); equation("upv")
PAR("PV curtailment is the curtailed share of PV energy:")
equation("cr")
PAR(f"Battery-limit violations count the intervals in which the state of charge or the charge or discharge power exceeds its limits, and battery throughput is the energy charged plus discharged. Net energy cost is the "
    f"tariff-weighted grid import (including grid-to-battery energy) minus any export credit, with the change in stored battery energy over the period valued at the off-peak tariff {S('c','ref')} = 4 cu/kWh, so that energy "
    f"bought and left in the battery is not counted as spent:")
equation("cnet")
PAR("Raw grid cost, which omits the last term, and cost under continuous multi-day operation are also reported. All metrics are computed identically for every controller. The saving of a controller relative to the baseline, used throughout Section VII, is")
equation("saving")
PAR(f"where the numerator is the difference between the net cost {en('cnet')} of the baseline and that of the controller.")

# ================================================================== VII. RESULTS
H1("VII. RESULTS AND DISCUSSION")
PAR("Results are for the 90-day test period (129,600 one-minute samples, no samples excluded). Both LP variants use \u03ba = 0.7. All controllers respected the battery limits (zero SOC or power-limit violations).")
H2("A. Without a time-varying tariff")
PAR(f"Without a time-varying tariff there is nothing for the LP to exploit. With the objective as first formulated (no stored-energy value), the LP never charges the battery: it imports {f0(nt_d.grid_import_kWh)} kWh against "
    f"{f0(nt_b.grid_import_kWh)} kWh for the baseline ({pct(nt_d.grid_import_kWh, nt_b.grid_import_kWh):+.1f}%) and uses {nt_d['pv_utilization_%']:.1f}% of PV locally against {nt_b['pv_utilization_%']:.1f}% ({tn('notariff')}). "
    f"Adding a stored-energy value makes the LP identical to the baseline: the maximum difference in power flows over all samples is 0.0 kW. An export cap of 5 kW or 0 kW changes only curtailment (127 kWh and 260 kWh, "
    f"2.2% and 4.5% of PV), identically for both controllers.")
tcap('notariff', "Test-Period Results Without a Tariff (90 Days)")
rows = [["Controller", "Grid import (kWh)", "Grid dep. (%)", "PV used locally (%)", "PV exported (kWh)", "Throughput (kWh)"]]
for lab, k in [("Rule-based baseline", "rule-based baseline"), ("LP, v = 0", "LP, objective as in draft (no stored-energy value)"), ("LP + stored-energy value", "LP + stored-energy value, flat price")]:
    r = nt.loc[k]; rows.append([lab, f0(r.grid_import_kWh), f1(r["grid_dependency_%"]), f1(r["pv_utilization_%"]), f0(r.pv_exported_kWh), f0(r.battery_throughput_kWh)])
make_table(rows, [0.8, 0.45, 0.4, 0.5, 0.55, 0.6]); spacer()
H2("B. With an assumed time-of-use tariff")
PAR(f"Under the assumed tariff, the LP that may charge from the grid lowered net cost by {sav_g:.1f}% ({f0(ng)} against {f0(nb)} cu; {tn('tariff')}). It also lowered grid dependency from {main.loc[B,'grid_dependency_%']:.1f}% to "
    f"{main.loc[LPG,'grid_dependency_%']:.1f}% because the battery supplies the evening peak ({fn('controller')}). The costs are an increase of {imp_up:.1f}% in imported energy ({f0(imp_g)} against {f0(imp_b)} kWh), since energy "
    f"is bought in order to be stored; battery throughput of {f0(main.loc[LPG,'battery_throughput_kWh'])} kWh against {f0(main.loc[B,'battery_throughput_kWh'])} kWh; and local PV use of {main.loc[LPG,'pv_utilization_%']:.1f}% "
    f"against {main.loc[B,'pv_utilization_%']:.1f}%, because the battery is already full when surplus PV appears, so {f0(main.loc[LPG,'pv_exported_kWh'])} kWh instead of {f0(main.loc[B,'pv_exported_kWh'])} kWh of surplus PV "
    f"is exported at zero credit. The PV-only LP, which stores PV by diverting it from the load and buying the load's power from the grid, saved {sav_p:.1f}%.")
tcap('tariff', "Test-Period Results With the Assumed Tariff (90 Days)")
mlab = [("Grid import (kWh)", "grid_import_kWh", f0), ("Grid dependency (%)", "grid_dependency_%", f1), ("PV used locally (%)", "pv_utilization_%", f1), ("PV exported (kWh)", "pv_exported_kWh", f0),
        ("PV curtailed (kWh)", "pv_curtailed_kWh", f0), ("Battery throughput (kWh)", "battery_throughput_kWh", f0), ("Raw grid cost (cu)", "grid_cost_cu", f0), ("Net cost (cu)", "net_cost_cu", f0),
        ("Net cost vs baseline (%)", "net_cost_vs_baseline_%", lambda x: f"{x:+.1f}"), ("SOC/power violations", "soc_violations", f0)]
rows = [["Metric", "Recorded*", "Rule baseline", "LP PV-only", "LP grid-charge"]]
for lab, c, f_ in mlab:
    row = [lab]
    for k in [MEAS, B, LPP, LPG]:
        v = main.loc[k, c]; row.append("n/a" if pd.isna(v) else f_(v))
    rows.append(row)
make_table(rows, [1.05, 0.6, 0.55, 0.5, 0.6])
caption("*Recorded operation of the physical system (grid charging, unknown controller); not a like-for-like comparison.", italic=True)
figure("controller", "Battery SOC, grid import and the assumed tariff on 1 October 2019.")
PAR(f"The LP with grid charging produced results identical to the hand-written time-of-use rule, so its advantage over the baseline comes from the tariff schedule and not from optimization. A comparison with "
    f"off-peak/on-peak rules is also made in {cite('nottrott')}, where an LP using forecasts for demand-charge management outperformed them; the present setting has no demand charge and no forecast, and the LP gave no "
    f"advantage over the rule. On a day-by-day basis raw grid spending is {pct(raw_g, raw_b):.1f}% higher for the grid-charging LP ({f0(raw_g)} against {f0(raw_b)} cu), because each simulated day restarts from the "
    f"recorded battery state and energy bought overnight for the next day's peak is not used. When consecutive calendar days are chained so that stored energy carries over, the grid-charging LP spent {co_g:.1f}% less than "
    f"the baseline and the PV-only LP {co_p:.1f}% less; the net-cost saving was {co_net_g:.1f}%. The saving was {vsav('20 smoothest-PV days', LPG):.1f}% on the 20 smoothest-PV test days and "
    f"{vsav('20 most variable-PV days', LPG):.1f}% on the 20 most variable ones.")
H2("C. Value of forecast information")
PAR(f"{tn('forecast')} and {fn('netcost')} compare the forecast-free LP with day-ahead planners. With a perfect forecast the day-ahead LP lowered net cost by {fsav(FOR):.1f}% against the baseline, about twice the "
    f"{sav_g:.1f}% of the forecast-free LP, with no extra imported energy ({f0(fc.loc[FOR,'grid_import_kWh'])} kWh against {f0(fc.loc[FB,'grid_import_kWh'])} kWh) because it also avoids buying energy that is not needed. "
    f"The persistence forecasts were poor (mean absolute error {fe.loc['persist-1d','PV_MAE_pct_of_mean']:.0f}% of mean PV and {fe.loc['persist-1d','load_MAE_pct_of_mean']:.0f}% of mean load for the previous-day forecast; "
    f"{fe.loc['persist-7d','PV_MAE_pct_of_mean']:.0f}% and {fe.loc['persist-7d','load_MAE_pct_of_mean']:.0f}% for the same-weekday forecast), and the planners built on them saved only {fsav(FP1):.1f}% and {fsav(FP7):.1f}%, "
    f"less than the forecast-free LP. The forecast-free LP therefore captured about half of the saving available with perfect information and more than naive forecasting delivered. A trained forecaster would lie between "
    f"these bounds; it was not implemented here.")
tcap('forecast', "Value of Forecast Information (Test Period, Net Cost)")
rows = [["Controller", "Net cost (cu)", "vs baseline (%)", "Grid import (kWh)"]]
for lab, k in [("Rule-based baseline", FB), ("LP grid-charge, no forecast", FLP), ("Day-ahead LP, previous-day forecast", FP1), ("Day-ahead LP, same-weekday forecast", FP7), ("Day-ahead LP, perfect forecast", FOR)]:
    rows.append([lab, f0(fc.loc[k, "net_cost_cu"]), f"{-fsav(k):+.1f}", f0(fc.loc[k, "grid_import_kWh"])])
make_table(rows, [1.7, 0.55, 0.6, 0.6]); spacer()
figure("netcost", "Net cost over the 90 test days for the recorded operation and each controller (dotted line: baseline).")
H2("D. Why the saving varies by month")
PAR(f"Monthly net-cost savings of the grid-charging LP were positive in {n_pos} of the 11 months and negative in {neg_s} ({fn('monthcost')}). The cause is the load. Over all 255 days the daily saving is correlated with the "
    f"daily load energy (r = {dg['daily_saving_vs_load_corr']:.2f}); the {int(dg['days_load<60kWh'])} days with load below 60 kWh lost {abs(dg['mean_saving_days_load<60kWh_cu']):.1f} cu per day on average, against a gain of "
    f"{dg['mean_saving_days_load>=60kWh_cu']:.1f} cu on the other {int(dg['days_load>=60kWh'])} days, and all {int(dg['near_idle_days (>=95% zero daytime load)'])} near-idle days were losses. The months with negative savings have the "
    f"lowest mean load ({negmonth_loads} kWh/day in April, June and December, against {good_lo:.1f}\u2013{good_hi:.1f} in September\u2013November). A controller that buys energy for the evening peak cannot know that the "
    f"load will not appear; the same-weekday forecast recovers part of this ({fsav(FP7):.1f}% against {fsav(FP1):.1f}% for the previous-day forecast).")
figure("monthcost", "Net cost by month (February\u2013August development, September\u2013December test).")
H2("E. Sensitivity and stress tests")
PAR(f"The saving is sensitive to the tariff and the battery efficiency ({tn('sens')}). It falls to {sens.iloc[1].LP_grid_saving_pct:.1f}% at 95% one-way efficiency and {sens.iloc[2].LP_grid_saving_pct:.1f}% at 90%, is "
    f"{sens.iloc[3].LP_grid_saving_pct:.1f}% with a 10% SOC floor, and is unchanged by export caps, which only add curtailment ({sens.iloc[4].LP_grid_curtailed_kWh:.0f} kWh at 5 kW, "
    f"{sens.iloc[5].LP_grid_curtailed_kWh:.0f} kWh at zero export). It is {sens.iloc[6].LP_grid_saving_pct:.1f}% with a 4/6/7.5 tariff, {sens.iloc[7].LP_grid_saving_pct:.1f}% with 4/6/12, and zero with a flat tariff. "
    f"Under simulated PV drops, demand spikes and both, the grid-charging LP kept a net-cost saving of {ssav('pv_drop'):.1f}%, {ssav('load_spike'):.1f}% and {ssav('both'):.1f}% with no limit violations "
    f"({tn('stress')}, {fn('stress')}). A day-ahead plan made from a perfect forecast of the underlying day, which cannot anticipate the sudden events, remained cheapest ({f0(fst[('pv_drop', FO_U)])}, "
    f"{f0(fst[('load_spike', FO_U)])} and {f0(fst[('both', FO_U)])} cu), whereas the day-ahead plan from the previous-day forecast cost more than the forecast-free LP in every scenario.")
tcap('sens', "Sensitivity of the Net-Cost Saving Versus the Baseline (Test Period)")
rows = [["Variant", "Baseline net cost (cu)", "LP PV-only saving (%)", "LP grid-charge saving (%)"]]
for _, r in sens.iterrows(): rows.append([r.variant.replace("eta", "\u03b7"), f0(r.baseline_net_cost), f1(r.LP_pv_only_saving_pct), f1(r.LP_grid_saving_pct)])
make_table(rows, [1.5, 0.6, 0.6, 0.6])
tcap('stress', "Stress Tests, Net Cost Over the 90 Test Days (Mean of 5 Seeds)")
rows = [["Scenario", "Baseline (cu)", "LP grid-charge (cu)", "Saving (%)", "Day-ahead, perfect forecast of underlying day (cu)"]]
for sc, lab in [("none", "Recorded data"), ("pv_drop", "PV drops"), ("load_spike", "Demand spikes"), ("both", "Both")]:
    dayahead = fc.loc[FOR, "net_cost_cu"] if sc == "none" else fst[(sc, FO_U)]
    rows.append([lab, f0(sg.loc[(sc, B), "net_cost_cu"]), f0(sg.loc[(sc, LPG), "net_cost_cu"]), f1(ssav(sc)), f0(dayahead)])
make_table(rows, [0.8, 0.55, 0.65, 0.5, 0.92]); spacer()
figure("stress", "Net cost under the stress scenarios (mean of five seeds).")
H2("F. Comparison with the recorded operation")
PAR(f"The recorded system's net cost under the same tariff was {f0(main.loc[MEAS,'net_cost_cu'])} cu, {main.loc[MEAS,'net_cost_vs_baseline_%']:.1f}% above the baseline and {meas_vs_lp:.1f}% above the grid-charging LP. "
    f"This comparison is indicative only: the recorded system charges from the grid under an unknown controller, and the simulated controllers are counterfactuals.")

# ================================================================== VIII / IX
H1("VIII. LIMITATIONS")
PAR(f"The results depend on assumptions not contained in the dataset. The tariff is assumed, and the cost saving scales with its peak-to-off-peak spread (zero when flat). Battery efficiency, power limits and energy limits were "
    f"inferred from the data. The baseline, LP and day-ahead results are simulated counterfactuals, not measured outcomes of the physical system. Each simulated day restarts from the recorded battery state, which penalizes "
    f"overnight storage; net cost values leftover energy at the off-peak tariff, and the continuous-operation test addresses this only partly. The dataset description and the data disagree on the battery sign convention "
    f"(Section III); this paper follows the data, and the recorded-operation reference depends on that choice.")
PAR(f"The grid-charging LP imports {imp_up:.0f}% more energy, exports more unused PV, and was indistinguishable from a simple time-of-use rule, so these data do not show an advantage of the LP formulation itself. A "
    f"current-condition controller cannot anticipate a midday PV surplus or a low-load day, which explains its losses on such days (Section VII-D). The forecast comparison uses only persistence forecasts and a perfect-forecast "
    f"bound; no trained forecaster or model predictive controller with a receding horizon was implemented, so the value of a realistic forecast lies between the reported bounds but was not measured. The study covers one site "
    f"and one year. The experiments used a closed-form solution of the LP that was validated against linprog on sample days, not a full linprog run.")
H1("IX. CONCLUSION AND FUTURE WORK")
PAR(f"This paper evaluated a forecast-free, current-condition energy-allocation LP for a grid-connected PV\u2013battery system against a rule-based baseline and against day-ahead planners, using 255 days of one-minute operational "
    f"data. Without a time-varying tariff the LP offers no improvement: with a stored-energy term it equals the baseline, and without it, it is worse. With an assumed time-of-use tariff, the LP that may charge from the grid "
    f"reduced net cost by {sav_g:.1f}% on the 90-day test period and by {co_g:.1f}% in raw spending under continuous operation, and remained effective under simulated PV drops and demand spikes. It required {imp_up:.0f}% more "
    f"imported energy, lost money on low-load days, and was identical to a hand-written time-of-use rule. A perfect-forecast day-ahead LP saved {fsav(FOR):.1f}%, while day-ahead planning with persistence forecasts saved only "
    f"{fsav(FP1):.1f}\u2013{fsav(FP7):.1f}%, so forecast-free allocation is competitive unless forecasts are accurate. The contribution is therefore a reproducible evaluation, a value-of-information bracket, and a statement of when "
    f"current-condition allocation helps, not a new control method.")
PAR("Future work should use real tariff data, add a trained forecaster and a receding-horizon model predictive controller, combine current-condition control with a day-type indicator for non-working days, and validate "
    "against measured operation after the battery sign convention has been confirmed with the dataset's authors.")


H1("References")
for i, k in enumerate(order, 1):
    p = _par(JUSTIFY, after=0); p.paragraph_format.left_indent = Inches(0.3); p.paragraph_format.first_line_indent = Inches(-0.3)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(0.3)); _run(p, f"[{i}]\t{REFS[k]}", 8, None, None)
z = d.settings.element.find(qn("w:zoom"))
if z is not None: z.set(qn("w:percent"), "100")
print("uncited references:", [k for k in REFS if k not in order])
d.save(DST); print("saved", DST, "| refs:", len(order), "| equations:", len(EQ))
