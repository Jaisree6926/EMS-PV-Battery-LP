# An Adaptive Framework for Real-Time Energy Management and Optimization in Renewable Integrated Smart Grid

A reproducible comparison of rule-based and linear-programming (LP) energy management strategies for a grid-connected solar photovoltaic (PV) and battery system.

This project evaluates four controllers using one-minute operational data:

1. Rule-based baseline
2. Hand-written Time-of-Use (TOU) controller
3. LP controller with PV-only battery charging
4. LP controller with grid charging enabled

The main objective is to evaluate energy allocation, grid dependency, battery operation, and electricity cost without relying on solar or load forecasts.

---

## 1. Project Overview

The system manages energy flow between:

- Solar PV generation
- Household electrical load
- Battery storage
- Electricity grid

The controllers determine how available solar power and stored battery energy should be allocated to reduce grid electricity costs while respecting battery operating constraints.

The LP controller uses current PV generation, load, battery state of charge (SOC), and the known tariff schedule. It does not require a forecast.

## 2. Dataset

The project uses the **PV_Battery_EMS_Operational_Dataset**, containing one-minute operational data.

- Total operational days: 240
- Total samples: 345,600
- Samples per day: 1,440
- Development period: 165 days
- Test period: 75 days
- Test split date: 1 September 2019

The dataset is not redistributed with this repository.

Download it from:

https://doi.org/10.17632/p4bvdjrgzr.1

Refer to `data/README.md` for the required folder structure.

## 3. Repository Structure

```text
EMS-PV-Battery-LP/
│
├── data/
│   └── README.md
│
├── scripts/
│   ├── ems_project.py
│   ├── run_all.py
│   ├── daily_savings.py
│   ├── data_diagnostics.py
│   ├── forecast_experiment.py
│   ├── forecast_evaluate.py
│   ├── make_paper_figures.py
│   └── build_paper.py
│
├── results/
│   ├── table_main_test.csv
│   ├── table_monthly_net_cost.csv
│   ├── table_stress_tests.csv
│   ├── table_dev_sweep_kappa.csv
│   └── generated figures and other result tables
│
├── figures/
├── paper/
├── requirements.txt
├── README.md
├── LICENSE
└── .gitignore
```

## 4. Installation

Clone the repository:

```bash
git clone https://github.com/<your-username>/EMS-PV-Battery-LP.git
cd EMS-PV-Battery-LP
```

Create a virtual environment:

**Windows PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
python -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Python 3.13 was used for the current implementation.

## 5. Dataset Configuration

Set the `EMS_DATA` environment variable to the directory containing the monthly dataset folders.

**Windows PowerShell:**

```powershell
$env:EMS_DATA = "$PWD\data\Dataset"
```

**Linux / macOS:**

```bash
export EMS_DATA="./data/Dataset"
```

The dataset should be arranged in the structure expected by the data-loading function in `scripts/ems_project.py`.

## 6. Running the Project

Run the main experiments:

```bash
python scripts/run_all.py
```

This executes the main controller comparisons, development parameter sweep, sensitivity analysis, stress testing, and numerical solver validation.

Generate daily savings:

```bash
python scripts/daily_savings.py
```

Generate dataset diagnostics:

```bash
python scripts/data_diagnostics.py
```

The main experiment generates the CSV tables and figures in the `results/` directory.

Forecast-based day-ahead experiments are supplementary and are not required to run the main forecast-free EMS implementation.

## 7. Energy Management Controllers

### 7.1 Rule-Based Baseline

Uses a fixed priority:

- PV supplies the load first.
- Surplus PV charges the battery.
- Remaining surplus is exported or curtailed.
- Battery supplies the remaining load deficit.
- The grid supplies any remaining deficit.

Grid charging is not enabled in this baseline.

### 7.2 Hand-Written TOU Controller

Uses a predefined time-of-use tariff:

- Charges the battery outside peak hours.
- Allows grid charging when additional charging power is required.
- Discharges the battery during peak hours.
- Avoids battery discharge outside peak hours.

### 7.3 LP PV-Only Controller

Uses a per-minute optimization strategy to allocate PV and battery power.

Battery charging is restricted to available solar surplus or diverted PV power. Grid charging is disabled.

### 7.4 LP Grid-Charging Controller

Uses the same LP-based decision strategy but allows grid charging when the economic value of stored energy exceeds the current electricity price.

The implementation uses a closed-form solution for computational efficiency and is independently checked against SciPy's linear-programming solver.

## 8. System Parameters and Assumptions

| Parameter | Value |
|---|---:|
| Battery capacity | 30.72 kWh |
| Maximum charging power | 41.2 kW |
| Maximum discharging power | 16.3 kW |
| Default battery efficiency | 100% |
| Minimum SOC energy | 0 kWh |
| Development/test split | 165 / 75 days |
| Selected kappa | 0.7 |

The project uses an assumed three-band tariff:

| Tariff period | Time | Price |
|---|---|---:|
| Off-peak | 22:00–06:00 | 4 cu/kWh |
| Normal | 06:00–18:00 | 6 cu/kWh |
| Peak | 18:00–22:00 | 9 cu/kWh |

The tariff is an experimental assumption, not a verified utility tariff. Export credit is set to zero.

The battery starts each simulated day from the recorded initial energy. The simulations do not carry battery energy continuously between days unless a separate continuous-operation experiment is used.

## 9. Main Experimental Results

The following results are from the 75-day test period.

| Controller | Net cost (cu) | Savings vs baseline |
|---|---:|---:|
| Recorded system operation | 67,313.35 | — |
| Rule-based baseline | 63,425.79 | Reference |
| LP PV-only charging | 60,529.23 | 4.57% |
| Hand-written TOU rule | 58,538.06 | 7.71% |
| LP grid charging | 58,538.06 | 7.71% |

The hand-written TOU controller and LP grid-charging controller produce identical aggregate results in the current implementation. Therefore, the improvement should not be attributed to the optimizer alone.

The LP PV-only controller reduces net cost compared with the baseline while restricting charging to PV power.

The grid-charging strategy achieves a lower net cost under the assumed time-of-use tariff, but increases grid imports.

## 10. Stress Testing

The controllers were evaluated under simulated operating disturbances:

- Sudden PV generation drops
- Increased electrical load
- Combined PV drops and load spikes

Each disturbed scenario was evaluated using five random seeds.

The LP controllers maintained lower average net costs than the rule-based baseline in the tested scenarios.

No battery SOC violations were observed in the reported stress-test results.

## 11. Validation

The implementation includes the following checks:

- Energy balance verification across all 345,600 dataset samples.
- Battery charging and discharging sign-convention verification.
- Comparison of the fast LP implementation with an independent SciPy `linprog` solution.
- Battery SOC limit validation.
- Battery charging-power limit validation.
- Battery discharging-power limit validation.
- Stress testing under disturbed PV and load conditions.

The fast solver and independent LP solver agreed on the tested validation cases, with zero reported differences in battery energy and daily cost at the displayed precision.

All four main controllers passed the battery operating-limit checks over the 75 test days.

## 12. Generated Results

Important generated files include:

| File | Description |
|---|---|
| `table_main_test.csv` | Main controller comparison |
| `table_monthly_net_cost.csv` | Monthly cost comparison |
| `table_stress_tests.csv` | Disturbance evaluation |
| `table_dev_sweep_kappa.csv` | Development parameter tuning |
| `table_sensitivity.csv` | Parameter sensitivity |
| `table_validation_linprog_vs_fast.csv` | LP solver validation |
| `table_data_diagnostics.csv` | Dataset diagnostics |
| `table_daily_savings.csv` | Daily savings analysis |

Generated figures include:

- `fig_main_comparison.png`
- `fig_monthly_net_cost.png`
- `fig_stress_tests.png`
- `fig_dev_sweep_kappa.png`
- `fig_tou_day.png`

## 13. Limitations

1. The electricity tariff is assumed and does not represent a verified utility tariff.
2. Battery efficiency defaults to 100% because the recorded energy data are modelled without an explicit loss term.
3. The battery power limits are based on maximum observed values.
4. Each simulated day starts from its recorded initial battery energy.
5. The project evaluates one operational dataset and does not establish general performance across all PV-battery installations.
6. Controller results are simulations and counterfactual comparisons, not measured outcomes from physically deploying the proposed controllers.
7. Forecast-based experiments are supplementary and are not part of the main forecast-free implementation.

## 14. License

The source code is distributed under the MIT License.

The dataset is subject to its own license and redistribution conditions. Refer to its original Mendeley Data page.

## 15. Citation

Dataset:

J. M. Cespedes Piña, "PV_Battery_EMS_Operational_Dataset," Mendeley Data, Version 1, DOI: https://doi.org/10.17632/p4bvdjrgzr.1

Repository:

Jaisree B, "An Adaptive Framework for Real-Time Energy Management and Optimization in Renewable Integrated Smart Grid"

---

**Project focus:** Forecast-free energy allocation using rule-based and linear-programming strategies for grid-connected PV-battery energy management.
