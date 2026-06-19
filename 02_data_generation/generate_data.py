"""
=============================================================================
AI-POWERED PALM OIL MILL INTELLIGENCE PLATFORM
Synthetic Data Generator — 365 Days of Realistic Operational Data
=============================================================================

TEACHING OVERVIEW:
  Real palm oil mills generate data from SCADA systems, weighbridges, lab
  instruments, and maintenance systems. Since we don't have a real mill, we
  simulate 365 days of data with:

    1. Realistic SEASONALITY  — FFB crop peaks in Apr-Nov, slow Jan-Mar
    2. AUTOCORRELATION        — today's OER is correlated with yesterday's
    3. PROCESS RELATIONSHIPS  — FFB quality drives OER (upstream → downstream)
    4. RANDOM EVENTS           — breakdowns, maintenance, bad batches
    5. CONTROLLED ANOMALIES   — 5% of days have anomalous readings (for ML)

  Output: CSV files + SQLite database in outputs/data/
=============================================================================
"""

import sqlite3
import os
import random
import math
import csv
from datetime import datetime, date, timedelta
from pathlib import Path

# ─── Reproducibility ──────────────────────────────────────────────────────────
random.seed(42)

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).parent.parent
DATA_DIR   = BASE_DIR / "02_data_generation" / "output_data"
DB_PATH    = DATA_DIR / "palm_oil_mill.db"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# =============================================================================
# HELPER UTILITIES
# =============================================================================

def clamp(value, lo, hi):
    """Keep value within [lo, hi]."""
    return max(lo, min(hi, value))

def gauss(mean, std, lo=None, hi=None):
    """Normal random with optional clamping."""
    v = random.gauss(mean, std)
    if lo is not None or hi is not None:
        v = clamp(v, lo if lo is not None else -1e9,
                      hi if hi is not None else  1e9)
    return v

def seasonal_factor(day_of_year):
    """
    TEACHING: Malaysian palm oil has two crop peaks per year.
      - Main crop peak : ~Sep-Nov  (days 240-320)
      - Off-crop period: ~Feb-Mar  (days 30-90)
    We model this with a cosine wave tuned to the Malaysian calendar.
    """
    # Main crop: peak at day ~270 (late Sep), trough at day ~60 (early Mar)
    factor = 0.5 + 0.5 * math.cos(2 * math.pi * (day_of_year - 270) / 365)
    return 0.7 + 0.55 * factor   # range: [0.70, 1.25]

def date_key(d: date) -> int:
    """Convert date to integer key: 20240101"""
    return int(d.strftime("%Y%m%d"))

# =============================================================================
# DATE DIMENSION GENERATOR
# =============================================================================

def generate_dim_date(start: date, end: date):
    """Generate all dates between start and end inclusive."""
    rows = []
    d = start
    # Malaysian public holidays 2024 (simplified)
    holidays = {
        date(2024, 1, 1),  date(2024, 1, 25), date(2024, 2, 10),
        date(2024, 4, 10), date(2024, 5, 1),  date(2024, 6, 3),
        date(2024, 8, 31), date(2024, 9, 16), date(2024, 12, 25)
    }
    while d <= end:
        fy_month = ((d.month - 4) % 12) + 1   # fiscal year starts April
        fy_year  = d.year if d.month >= 4 else d.year - 1
        rows.append({
            "date_key":         date_key(d),
            "full_date":        d.isoformat(),
            "day_of_week":      d.isoweekday(),      # 1=Mon
            "day_name":         d.strftime("%A"),
            "week_number":      int(d.strftime("%W")),
            "month_number":     d.month,
            "month_name":       d.strftime("%B"),
            "quarter":          (d.month - 1) // 3 + 1,
            "year":             d.year,
            "is_weekend":       1 if d.isoweekday() >= 6 else 0,
            "is_public_holiday":1 if d in holidays else 0,
            "fiscal_month":     fy_month,
            "fiscal_year":      fy_year,
        })
        d += timedelta(days=1)
    return rows

# =============================================================================
# ESTATE / SUPPLIER PROFILES
# =============================================================================

ESTATES = [
    # (key, name, base_quality, base_ripe_pct, type_weight)
    (1, "Ladang Maju Jaya",     85, 72, 0.30),   # own estate, high quality
    (2, "Ladang Sri Pinang",    82, 70, 0.25),   # own estate
    (3, "Ladang Hijau Emas",    78, 68, 0.20),   # own estate
    (4, "Smallholder A Group",  70, 63, 0.12),   # smallholder, variable
    (5, "Smallholder B Group",  68, 60, 0.08),   # smallholder
    (6, "Third Party Supplier", 60, 55, 0.05),   # third-party, lowest quality
]
ESTATE_WEIGHTS = [e[4] for e in ESTATES]

# =============================================================================
# MAIN DATA GENERATION
# =============================================================================

def generate_all_data(start_year=2024):
    """
    Generate all 365 days of synthetic data and return as dictionaries.
    Returns: dict with keys matching table names.
    """
    start = date(start_year, 1, 1)
    end   = date(start_year, 12, 31)

    print(f"Generating data from {start} to {end} ...")

    dim_dates   = generate_dim_date(start, end)

    ffb_intake_rows   = []
    sterilizer_rows   = []
    oil_room_rows     = []
    kernel_rows       = []
    boiler_rows       = []
    daily_rows        = []
    financial_rows    = []
    maintenance_rows  = []
    anomaly_rows      = []

    # Track previous-day OER for autocorrelation
    prev_oer   = 20.5
    prev_ffb   = 400.0
    intake_id  = 1
    ster_id    = 1
    maint_id   = 1
    anomaly_id = 1

    for day_rec in dim_dates:
        d            = date.fromisoformat(day_rec["full_date"])
        dk           = day_rec["date_key"]
        doy          = d.timetuple().tm_yday
        sf           = seasonal_factor(doy)
        is_sunday    = (d.isoweekday() == 7)   # mills often run Sunday too but slower

        # ── Daily FFB volume ──────────────────────────────────────────────────
        # TEACHING: Mill capacity ~600 MT/day. Actual throughput varies with
        # crop season (sf), weekday effects, and random daily noise.
        base_ffb = 580 * sf
        if is_sunday:
            base_ffb *= 0.6
        ffb_today = gauss(base_ffb, 30, lo=80, hi=700)
        ffb_today = 0.4 * prev_ffb + 0.6 * ffb_today   # smooth day-to-day

        # ── Anomaly flag ──────────────────────────────────────────────────────
        is_anomaly_day = (random.random() < 0.05)   # 5% days have anomalies
        anomaly_type   = random.choice(["low_oer","boiler","quality","downtime"]) \
                         if is_anomaly_day else None

        # ── FFB Quality ───────────────────────────────────────────────────────
        # TEACHING: Quality degrades in off-crop (January–March) and for
        # third-party suppliers. Ripeness affects OER significantly.
        base_ripe    = 68 + 5 * (sf - 0.7) / 0.55   # 68-73% with season
        if anomaly_type == "quality":
            base_ripe = gauss(45, 5, lo=35, hi=55)   # bad batch
        ripe_pct     = gauss(base_ripe, 4, lo=30, hi=95)
        overripe_pct = gauss(8,  2, lo=1, hi=20)
        underripe_pct= gauss(10, 3, lo=2, hi=25)
        unripe_pct   = gauss(7,  2, lo=1, hi=18)
        empty_pct    = gauss(5,  1, lo=1, hi=12)
        total_grade  = ripe_pct + overripe_pct + underripe_pct + unripe_pct + empty_pct
        # Normalise grades to sum 100
        ripe_pct      = (ripe_pct      / total_grade) * 100
        overripe_pct  = (overripe_pct  / total_grade) * 100
        underripe_pct = (underripe_pct / total_grade) * 100
        unripe_pct    = (unripe_pct    / total_grade) * 100
        empty_pct     = (empty_pct     / total_grade) * 100

        # FFB quality score formula:
        #   score = ripe*1.0 + overripe*0.7 + underripe*0.5 + unripe*0.1 + empty*0
        ffb_quality = (ripe_pct*1.0 + overripe_pct*0.7 +
                       underripe_pct*0.5 + unripe_pct*0.1)
        ffb_quality = clamp(ffb_quality, 0, 100)

        # ── Lorry arrivals per day ────────────────────────────────────────────
        lorry_count = max(1, int(ffb_today / gauss(22, 3, lo=15, hi=35)))
        for i in range(lorry_count):
            # Pick estate weighted by volume share
            est = random.choices(ESTATES, weights=ESTATE_WEIGHTS)[0]
            nett = ffb_today / lorry_count * gauss(1.0, 0.1, lo=0.7, hi=1.3)
            gross = nett + gauss(8, 0.5, lo=6, hi=10)   # lorry ~8 MT tare
            shift = random.choices([1, 2, 3], weights=[0.5, 0.35, 0.15])[0]
            arr_hour = clamp((6 + (shift-1)*8) + gauss(2, 1.5, lo=0, hi=7.5), 0, 23)
            arr_time = datetime(d.year, d.month, d.day,
                                int(arr_hour), int((arr_hour % 1)*60))
            proc_time = arr_time + timedelta(hours=gauss(2, 0.5, lo=0.5, hi=6))

            ffb_intake_rows.append({
                "intake_id":            intake_id,
                "date_key":             dk,
                "shift_key":            shift,
                "estate_key":           est[0],
                "gross_weight_mt":      round(gross, 3),
                "tare_weight_mt":       round(gross - nett, 3),
                "unripe_pct":           round(unripe_pct * gauss(1,0.15,lo=0.5,hi=2), 2),
                "underripe_pct":        round(underripe_pct * gauss(1,0.15,lo=0.5,hi=2), 2),
                "ripe_pct":             round(ripe_pct, 2),
                "overripe_pct":         round(overripe_pct * gauss(1,0.15,lo=0.5,hi=2), 2),
                "empty_bunch_pct":      round(empty_pct * gauss(1,0.15,lo=0.5,hi=2), 2),
                "moisture_content_pct": round(gauss(15, 1.5, lo=10, hi=22), 2),
                "bruising_score":       random.randint(1, 8),
                "lot_number":           f"LOT-{dk}-{i+1:03d}",
                "lorry_number":         f"BKM-{random.randint(1000,9999)}",
                "arrival_time":         arr_time.isoformat(),
                "processing_time":      proc_time.isoformat(),
                "ffb_quality_score":    round(ffb_quality * gauss(1,0.05,lo=0.8,hi=1.2), 2),
            })
            intake_id += 1

        # ── OER Calculation ───────────────────────────────────────────────────
        # TEACHING: OER is driven by:
        #   1. FFB ripeness (ripe_pct)     — biggest driver
        #   2. Sterilisation quality       — under-cooked → poor stripping
        #   3. Press efficiency            — worn cages → high oil loss
        #   4. Clarifier performance       — high sludge → oil lost in effluent
        #   5. Dilution water temperature  — cold water → poor separation
        oer_base = (
            15.0                          # base OER %
            + (ripe_pct - 65) * 0.10      # ripeness effect
            + gauss(0, 0.3)               # random process noise
            + 0.3 * (prev_oer - 20.5)     # autocorrelation with yesterday
        )
        if anomaly_type == "low_oer":
            oer_base -= gauss(3.5, 0.5, lo=2, hi=5)   # inject anomaly
        oer_pct = clamp(oer_base, 14.0, 24.5)

        # ── Oil Room Parameters ───────────────────────────────────────────────
        ffb_processed = ffb_today * gauss(0.97, 0.02, lo=0.85, hi=1.0)
        cpo_produced  = ffb_processed * (oer_pct / 100)
        ffa_pct       = gauss(3.8 + (100 - ripe_pct)*0.05, 0.3, lo=2.0, hi=6.5)
        m_i_pct       = gauss(0.18, 0.03, lo=0.08, hi=0.30)
        dobi          = gauss(3.2 - (ffa_pct - 3.8)*0.2, 0.15, lo=2.0, hi=4.5)
        press_oil_loss= gauss(5.2, 0.4, lo=4.0, hi=7.5)   # % on pressed fibre
        fibre_oc      = gauss(4.8, 0.3, lo=3.5, hi=6.5)   # oil in fibre %
        fibre_moist   = gauss(36, 1.5, lo=30, hi=42)
        sludge_loss   = gauss(0.8, 0.1, lo=0.4, hi=1.5)
        clar_temp     = gauss(90, 2, lo=82, hi=98)
        dilution      = ffb_processed * gauss(0.8, 0.05, lo=0.6, hi=1.2)

        # ── KER Calculation ───────────────────────────────────────────────────
        ker_pct   = gauss(4.8 + (ripe_pct - 65)*0.02, 0.15, lo=3.8, hi=6.0)
        pk_produced  = ffb_processed * (ker_pct / 100)
        nut_produced = pk_produced * gauss(1.35, 0.05, lo=1.2, hi=1.5)
        shell_mt     = nut_produced - pk_produced
        efb_mt       = ffb_processed * gauss(0.22, 0.02, lo=0.17, hi=0.28)
        kernel_moist = gauss(6.5, 0.5, lo=4.5, hi=8.5)
        kernel_broken= gauss(13, 1.5, lo=8, hi=22)
        kernel_dirt  = gauss(0.5, 0.1, lo=0.2, hi=1.2)

        # ── Sterilizer Cycles ─────────────────────────────────────────────────
        # TEACHING: Standard 3-peak cycle: ~90 min total.
        # Each sterilizer loads ~45 MT. So 3 vessels × ~9 cycles/shift × 3 shifts
        n_cycles_today = max(1, int(ffb_processed / 45))
        for cyc in range(n_cycles_today):
            vessel  = (cyc % 3) + 1
            total_min = (6*60 + cyc * 90) % (24*60)
            c_start = datetime(d.year, d.month, d.day,
                               total_min // 60, total_min % 60)
            c_end   = c_start + timedelta(minutes=int(gauss(92, 5, lo=75, hi=120)))
            ffb_load= gauss(42, 3, lo=30, hi=50)
            steam_kg= ffb_load * gauss(280, 20, lo=220, hi=360)   # ~280 kg/MT FFB
            shift_k = 1 if c_start.hour < 14 else (2 if c_start.hour < 22 else 3)

            sterilizer_rows.append({
                "sterilizer_id":      ster_id,
                "date_key":           dk,
                "shift_key":          shift_k,
                "station_key":        vessel + 1,
                "sterilizer_no":      vessel,
                "cycle_number":       cyc + 1,
                "cycle_start":        c_start.isoformat(),
                "cycle_end":          c_end.isoformat(),
                "ffb_loaded_mt":      round(ffb_load, 3),
                "peak1_pressure_bar": round(gauss(1.50, 0.05, lo=1.3, hi=1.7), 2),
                "peak2_pressure_bar": round(gauss(2.00, 0.05, lo=1.8, hi=2.2), 2),
                "peak3_pressure_bar": round(gauss(2.80, 0.05, lo=2.6, hi=3.0), 2),
                "max_temp_c":         round(gauss(140, 2, lo=130, hi=148), 2),
                "avg_temp_c":         round(gauss(132, 2, lo=122, hi=140), 2),
                "steam_consumed_kg":  round(steam_kg, 2),
                "steam_pressure_bar": round(gauss(2.8, 0.1, lo=2.4, hi=3.2), 2),
                "condensate_mt":      round(ffb_load * gauss(0.12, 0.01), 3),
                "cycle_result":       random.choices(
                    ["Normal","Abort","Overcooked"],
                    weights=[0.96, 0.02, 0.02])[0],
                "operator_id":        f"OP{random.randint(1,8):02d}",
            })
            ster_id += 1

        # ── Oil Room record (one per shift per day for simplicity) ────────────
        for shift_k in [1, 2, 3]:
            ffb_shift = ffb_processed / 3
            cpo_shift = cpo_produced   / 3
            oil_room_rows.append({
                "date_key":                dk,
                "shift_key":               shift_k,
                "station_key":             6,   # PRESS station
                "ffb_processed_mt":        round(ffb_shift, 3),
                "cpo_produced_mt":         round(cpo_shift, 3),
                "ffa_pct":                 round(ffa_pct   * gauss(1,0.02), 3),
                "moisture_impurities_pct": round(m_i_pct   * gauss(1,0.05), 3),
                "dobi_value":              round(dobi      * gauss(1,0.03), 3),
                "iodine_value":            round(gauss(53, 0.5, lo=50, hi=56), 3),
                "press_oil_loss_pct":      round(press_oil_loss * gauss(1,0.05), 3),
                "fibre_moisture_pct":      round(fibre_moist    * gauss(1,0.02), 3),
                "fibre_oil_content_pct":   round(fibre_oc       * gauss(1,0.05), 3),
                "sludge_oil_loss_pct":     round(sludge_loss    * gauss(1,0.08), 3),
                "clarifier_temp_c":        round(clar_temp      * gauss(1,0.01), 2),
                "dilution_water_m3":       round(dilution / 3, 3),
            })

        # ── Kernel Recovery record ─────────────────────────────────────────────
        for shift_k in [1, 2, 3]:
            kernel_rows.append({
                "date_key":                   dk,
                "shift_key":                  shift_k,
                "station_key":                8,
                "ffb_processed_mt":           round(ffb_processed / 3, 3),
                "nut_produced_mt":            round(nut_produced   / 3, 3),
                "pk_produced_mt":             round(pk_produced    / 3, 3),
                "kernel_moisture_pct":        round(kernel_moist * gauss(1,0.03), 3),
                "kernel_broken_pct":          round(kernel_broken * gauss(1,0.05), 3),
                "kernel_dirt_pct":            round(kernel_dirt  * gauss(1,0.1),  3),
                "shell_produced_mt":          round(shell_mt / 3, 3),
                "efb_produced_mt":            round(efb_mt   / 3, 3),
                "nut_cracking_efficiency_pct":round(gauss(96, 1, lo=90, hi=99), 3),
                "ltds_efficiency_pct":        round(gauss(92, 1.5, lo=85, hi=98), 3),
            })

        # ── Boiler ────────────────────────────────────────────────────────────
        # TEACHING: Shell + fibre provide all the fuel. The mill aims to be
        # energy self-sufficient. Total steam generated / FFB processed = ~500 kg/MT.
        fibre_avail = ffb_processed * gauss(0.13, 0.01, lo=0.10, hi=0.16)
        shell_avail = shell_mt
        if anomaly_type == "boiler":
            boiler_eff = gauss(62, 3, lo=50, hi=70)   # anomaly: low efficiency
        else:
            boiler_eff = gauss(78, 2, lo=70, hi=88)
        steam_per_ton = gauss(500, 20, lo=430, hi=580)
        steam_gen_total = (ffb_processed * steam_per_ton) / 1000   # MT
        power_gen = steam_gen_total * gauss(180, 10, lo=150, hi=220)  # kWh/MT steam
        power_con = power_gen * gauss(0.82, 0.04, lo=0.70, hi=0.95)

        for b_no in [1, 2]:
            frac = gauss(0.5, 0.05, lo=0.4, hi=0.6)   # split between 2 boilers
            for shift_k in [1, 2, 3]:
                boiler_rows.append({
                    "date_key":             dk,
                    "shift_key":            shift_k,
                    "station_key":          8 + b_no,   # 9=BOIL1, 10=BOIL2
                    "boiler_no":            b_no,
                    "fibre_consumed_mt":    round((fibre_avail * frac) / 3, 3),
                    "shell_consumed_mt":    round((shell_avail * frac) / 3, 3),
                    "steam_generated_mt":   round((steam_gen_total * frac) / 3, 3),
                    "steam_pressure_bar":   round(gauss(25, 1.5, lo=18, hi=32), 2),
                    "steam_temp_c":         round(gauss(270, 8,  lo=240, hi=310), 2),
                    "steam_flow_rate_kg_hr":round((steam_gen_total*frac/3)*1000/8, 2),
                    "boiler_efficiency_pct":round(boiler_eff * gauss(1,0.02), 2),
                    "steam_per_ton_ffb":    round(steam_per_ton * gauss(1,0.03), 3),
                    "water_feed_m3":        round((steam_gen_total*frac/3)*gauss(1.05,0.02), 3),
                    "water_temp_c":         round(gauss(60, 3, lo=50, hi=75), 2),
                    "blowdown_m3":          round(gauss(0.3, 0.05, lo=0.1, hi=0.6), 3),
                    "power_generated_kwh":  round((power_gen * frac) / 3, 2),
                    "power_consumed_kwh":   round((power_con * frac) / 3, 2),
                    "flue_gas_temp_c":      round(gauss(220, 10, lo=180, hi=280), 2),
                    "o2_pct":               round(gauss(6.5, 0.8, lo=4, hi=12), 2),
                    "co2_pct":              round(gauss(12, 0.8, lo=9, hi=15), 2),
                })

        # ── Maintenance Events ────────────────────────────────────────────────
        # TEACHING: Preventive maintenance is scheduled. Breakdowns are random.
        # We model ~2 PM events/week and ~1 BD event/week.
        if random.random() < 2/7:   # PM event
            station = random.choice([2, 3, 4, 6, 7, 8, 9, 10])
            dur_hr  = gauss(3, 1, lo=0.5, hi=8)
            maint_start = datetime(d.year, d.month, d.day,
                                   random.randint(6, 18), random.randint(0, 59))
            maintenance_rows.append({
                "maintenance_id":     maint_id,
                "date_key":           dk,
                "shift_key":          random.choice([1,2]),
                "station_key":        station,
                "maint_type_key":     1,   # PM
                "equipment_code":     f"EQ-{station:02d}-{random.randint(1,5):02d}",
                "equipment_name":     random.choice([
                    "Screw Press", "Clarifier", "Sterilizer Vessel",
                    "Boiler Feed Pump", "Depericarper Fan",
                    "Kernel Silo", "Stripping Drum"]),
                "failure_mode":       None,
                "work_order":         f"WO-{dk}-{maint_id:04d}",
                "start_datetime":     maint_start.isoformat(),
                "end_datetime":       (maint_start + timedelta(hours=dur_hr)).isoformat(),
                "labour_hours":       round(dur_hr * random.randint(1,3), 2),
                "parts_cost":         round(gauss(500, 200, lo=0, hi=3000), 2),
                "labour_cost":        round(dur_hr * 35 * random.randint(1,3), 2),
                "vibration_before":   round(gauss(3.5, 0.5, lo=1, hi=8), 4),
                "temperature_before": round(gauss(65, 5, lo=40, hi=90), 2),
                "oil_pressure_before":round(gauss(3.8, 0.3, lo=2, hi=6), 2),
                "was_predicted":      1,
                "prediction_days_ahead": random.randint(3, 14),
                "technician_id":      f"TECH{random.randint(1,6):02d}",
                "notes":              "Scheduled preventive maintenance",
            })
            maint_id += 1

        if random.random() < 1/7:   # Breakdown event
            station = random.choice([2, 3, 4, 6, 7, 8, 9, 10])
            dur_hr  = gauss(5, 2, lo=0.5, hi=16)
            bd_start = datetime(d.year, d.month, d.day,
                                random.randint(0, 22), random.randint(0, 59))
            maintenance_rows.append({
                "maintenance_id":     maint_id,
                "date_key":           dk,
                "shift_key":          random.choice([1,2,3]),
                "station_key":        station,
                "maint_type_key":     4,   # BD
                "equipment_code":     f"EQ-{station:02d}-{random.randint(1,5):02d}",
                "equipment_name":     random.choice([
                    "Screw Press", "Clarifier", "Boiler Feed Pump",
                    "Sterilizer Valve", "Kernel Cracker", "Vibrating Screen"]),
                "failure_mode":       random.choice([
                    "Bearing failure", "Seal leakage", "Overheating",
                    "Electrical fault", "Shaft breakage", "Blockage"]),
                "work_order":         f"WO-{dk}-{maint_id:04d}",
                "start_datetime":     bd_start.isoformat(),
                "end_datetime":       (bd_start + timedelta(hours=dur_hr)).isoformat(),
                "labour_hours":       round(dur_hr * random.randint(2,4), 2),
                "parts_cost":         round(gauss(2000, 1000, lo=100, hi=15000), 2),
                "labour_cost":        round(dur_hr * 35 * random.randint(2,4), 2),
                "vibration_before":   round(gauss(7.5, 1.5, lo=4, hi=15), 4),
                "temperature_before": round(gauss(85, 8,  lo=65, hi=120), 2),
                "oil_pressure_before":round(gauss(2.5, 0.5, lo=0.5, hi=4), 2),
                "was_predicted":      0,
                "prediction_days_ahead": None,
                "technician_id":      f"TECH{random.randint(1,6):02d}",
                "notes":              "Unplanned breakdown — immediate repair",
            })
            maint_id += 1

        # ── Compute daily downtime from maintenance events ─────────────────────
        day_maint = [m for m in maintenance_rows if m["date_key"] == dk]
        planned_dt   = sum(
            (datetime.fromisoformat(m["end_datetime"]) -
             datetime.fromisoformat(m["start_datetime"])).total_seconds() / 3600
            for m in day_maint if m["maint_type_key"] == 1)
        unplanned_dt = sum(
            (datetime.fromisoformat(m["end_datetime"]) -
             datetime.fromisoformat(m["start_datetime"])).total_seconds() / 3600
            for m in day_maint if m["maint_type_key"] == 4)
        total_dt     = planned_dt + unplanned_dt
        operating_hr = max(0, 24 - total_dt)

        # ── Daily Production Summary ──────────────────────────────────────────
        pko_produced = pk_produced * 0.46 * gauss(0.98, 0.02, lo=0.90, hi=1.05)
        daily_rows.append({
            "date_key":               dk,
            "ffb_received_mt":        round(ffb_today, 3),
            "ffb_processed_mt":       round(ffb_processed, 3),
            "mill_utilisation_pct":   round(ffb_processed / 600 * 100, 2),
            "cpo_produced_mt":        round(cpo_produced, 3),
            "pk_produced_mt":         round(pk_produced, 3),
            "pko_produced_mt":        round(pko_produced, 3),
            "oer_pct":                round(oer_pct, 3),
            "ker_pct":                round(ker_pct, 3),
            "ffa_pct":                round(ffa_pct, 3),
            "moisture_impurities_pct":round(m_i_pct, 3),
            "dobi_value":             round(dobi, 3),
            "total_cycles":           n_cycles_today,
            "avg_cycle_time_min":     round(gauss(92, 5, lo=75, hi=120), 2),
            "steam_consumed_mt":      round(steam_gen_total, 3),
            "total_steam_generated_mt":round(steam_gen_total, 3),
            "boiler_efficiency_pct":  round(boiler_eff, 2),
            "power_generated_kwh":    round(power_gen, 2),
            "power_consumed_kwh":     round(power_con, 2),
            "avg_ffb_quality_score":  round(ffb_quality, 2),
            "ripe_pct":               round(ripe_pct, 2),
            "total_downtime_hr":      round(total_dt, 2),
            "planned_downtime_hr":    round(planned_dt, 2),
            "unplanned_downtime_hr":  round(unplanned_dt, 2),
            "operating_hours":        round(operating_hr, 2),
        })

        # ── Financial ─────────────────────────────────────────────────────────
        # TEACHING: CPO spot price in Malaysia typically MYR 3,500–5,000/MT
        # PK price is ~40-50% of CPO price.
        cpo_price = gauss(4200 + 300*math.sin(2*math.pi*doy/365), 150, lo=3200, hi=5500)
        pk_price  = cpo_price * gauss(0.42, 0.03, lo=0.35, hi=0.55)
        cpo_rev   = cpo_produced * cpo_price
        pk_rev    = pk_produced  * pk_price
        ffb_cost  = ffb_today * gauss(700, 40, lo=550, hi=900)   # MYR/MT FFB
        chem_cost = ffb_processed * gauss(8, 1, lo=5, hi=15)
        lab_cost  = gauss(12000, 1500, lo=7000, hi=20000)
        fuel_cost = 0  # self-sufficient (shell+fibre)
        maint_cost= sum(m.get("parts_cost",0) + m.get("labour_cost",0)
                        for m in day_maint)
        if maint_cost == 0:
            maint_cost = gauss(500, 200, lo=100, hi=2000)
        transport_cost= ffb_today * gauss(12, 2, lo=8, hi=20)
        overhead_cost = gauss(5000, 500, lo=3000, hi=8000)
        total_cost = ffb_cost+chem_cost+lab_cost+fuel_cost+maint_cost+transport_cost+overhead_cost

        financial_rows.append({
            "date_key":          dk,
            "cpo_price_per_mt":  round(cpo_price, 2),
            "pk_price_per_mt":   round(pk_price, 2),
            "cpo_revenue":       round(cpo_rev, 2),
            "pk_revenue":        round(pk_rev, 2),
            "ffb_purchase_cost": round(ffb_cost, 2),
            "chemical_cost":     round(chem_cost, 2),
            "labour_cost":       round(lab_cost, 2),
            "fuel_cost":         round(fuel_cost, 2),
            "maintenance_cost":  round(maint_cost, 2),
            "transport_cost":    round(transport_cost, 2),
            "overhead_cost":     round(overhead_cost, 2),
            "total_cost":        round(total_cost, 2),
            "cost_per_mt_ffb":   round(total_cost / max(ffb_today, 1), 2),
            "cost_per_mt_cpo":   round(total_cost / max(cpo_produced, 1), 2),
        })

        # ── Anomaly Records ───────────────────────────────────────────────────
        if is_anomaly_day:
            param_map = {
                "low_oer":   ("oer_pct",            oer_pct,    18.0, 23.0),
                "boiler":    ("boiler_efficiency_pct",boiler_eff,73.0, 85.0),
                "quality":   ("ffb_quality_score",  ffb_quality, 65.0, 85.0),
                "downtime":  ("total_downtime_hr",  total_dt,    0.0,  4.0),
            }
            param_name, val, lo_r, hi_r = param_map[anomaly_type]
            anomaly_rows.append({
                "anomaly_id":        anomaly_id,
                "detected_at":       datetime(d.year, d.month, d.day, 8, 0).isoformat(),
                "date_key":          dk,
                "station_key":       random.choice([2, 6, 9]),
                "parameter_name":    param_name,
                "parameter_value":   round(val, 4),
                "anomaly_score":     round(gauss(0.75, 0.1, lo=0.5, hi=1.0), 6),
                "is_anomaly":        1,
                "severity":          "High" if val < lo_r * 0.9 else "Medium",
                "expected_range_low": round(lo_r, 4),
                "expected_range_high":round(hi_r, 4),
                "acknowledged":      0,
                "acknowledged_by":   None,
                "root_cause":        None,
            })
            anomaly_id += 1

        prev_oer = oer_pct
        prev_ffb = ffb_today

    return {
        "dim_date":           dim_dates,
        "fact_ffb_intake":    ffb_intake_rows,
        "fact_sterilizer":    sterilizer_rows,
        "fact_oil_room":      oil_room_rows,
        "fact_kernel_recovery": kernel_rows,
        "fact_boiler":        boiler_rows,
        "fact_production_daily": daily_rows,
        "fact_financial":     financial_rows,
        "fact_maintenance":   maintenance_rows,
        "ml_anomalies":       anomaly_rows,
    }

# =============================================================================
# EXPORT TO CSV
# =============================================================================

def export_csv(data: dict, out_dir: Path):
    """Write each table to a CSV file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for table, rows in data.items():
        if not rows:
            continue
        path = out_dir / f"{table}.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        print(f"  ✓ {table}.csv  ({len(rows):,} rows)")

# =============================================================================
# EXPORT TO SQLITE
# =============================================================================

def export_sqlite(data: dict, db_path: Path):
    """
    TEACHING: We write to SQLite so anyone (no MySQL needed) can run the ML code.
    Power BI can also connect directly to SQLite via ODBC.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    cur  = conn.cursor()

    # Drop and recreate tables (simplified schema for SQLite)
    table_ddl = {
        "dim_date": """CREATE TABLE IF NOT EXISTS dim_date (
            date_key INT PRIMARY KEY, full_date TEXT, day_of_week INT,
            day_name TEXT, week_number INT, month_number INT, month_name TEXT,
            quarter INT, year INT, is_weekend INT, is_public_holiday INT,
            fiscal_month INT, fiscal_year INT)""",
        "fact_ffb_intake": """CREATE TABLE IF NOT EXISTS fact_ffb_intake (
            intake_id INT PRIMARY KEY, date_key INT, shift_key INT,
            estate_key INT, gross_weight_mt REAL, tare_weight_mt REAL,
            unripe_pct REAL, underripe_pct REAL, ripe_pct REAL,
            overripe_pct REAL, empty_bunch_pct REAL, moisture_content_pct REAL,
            bruising_score INT, lot_number TEXT, lorry_number TEXT,
            arrival_time TEXT, processing_time TEXT, ffb_quality_score REAL)""",
        "fact_sterilizer": """CREATE TABLE IF NOT EXISTS fact_sterilizer (
            sterilizer_id INT PRIMARY KEY, date_key INT, shift_key INT,
            station_key INT, sterilizer_no INT, cycle_number INT,
            cycle_start TEXT, cycle_end TEXT, ffb_loaded_mt REAL,
            peak1_pressure_bar REAL, peak2_pressure_bar REAL, peak3_pressure_bar REAL,
            max_temp_c REAL, avg_temp_c REAL, steam_consumed_kg REAL,
            steam_pressure_bar REAL, condensate_mt REAL, cycle_result TEXT,
            operator_id TEXT)""",
        "fact_oil_room": """CREATE TABLE IF NOT EXISTS fact_oil_room (
            date_key INT, shift_key INT, station_key INT,
            ffb_processed_mt REAL, cpo_produced_mt REAL,
            ffa_pct REAL, moisture_impurities_pct REAL, dobi_value REAL,
            iodine_value REAL, press_oil_loss_pct REAL, fibre_moisture_pct REAL,
            fibre_oil_content_pct REAL, sludge_oil_loss_pct REAL,
            clarifier_temp_c REAL, dilution_water_m3 REAL)""",
        "fact_kernel_recovery": """CREATE TABLE IF NOT EXISTS fact_kernel_recovery (
            date_key INT, shift_key INT, station_key INT,
            ffb_processed_mt REAL, nut_produced_mt REAL, pk_produced_mt REAL,
            kernel_moisture_pct REAL, kernel_broken_pct REAL, kernel_dirt_pct REAL,
            shell_produced_mt REAL, efb_produced_mt REAL,
            nut_cracking_efficiency_pct REAL, ltds_efficiency_pct REAL)""",
        "fact_boiler": """CREATE TABLE IF NOT EXISTS fact_boiler (
            date_key INT, shift_key INT, station_key INT, boiler_no INT,
            fibre_consumed_mt REAL, shell_consumed_mt REAL,
            steam_generated_mt REAL, steam_pressure_bar REAL, steam_temp_c REAL,
            steam_flow_rate_kg_hr REAL, boiler_efficiency_pct REAL,
            steam_per_ton_ffb REAL, water_feed_m3 REAL, water_temp_c REAL,
            blowdown_m3 REAL, power_generated_kwh REAL, power_consumed_kwh REAL,
            flue_gas_temp_c REAL, o2_pct REAL, co2_pct REAL)""",
        "fact_production_daily": """CREATE TABLE IF NOT EXISTS fact_production_daily (
            date_key INT PRIMARY KEY, ffb_received_mt REAL, ffb_processed_mt REAL,
            mill_utilisation_pct REAL, cpo_produced_mt REAL, pk_produced_mt REAL,
            pko_produced_mt REAL, oer_pct REAL, ker_pct REAL,
            ffa_pct REAL, moisture_impurities_pct REAL, dobi_value REAL,
            total_cycles INT, avg_cycle_time_min REAL, steam_consumed_mt REAL,
            total_steam_generated_mt REAL, boiler_efficiency_pct REAL,
            power_generated_kwh REAL, power_consumed_kwh REAL,
            avg_ffb_quality_score REAL, ripe_pct REAL,
            total_downtime_hr REAL, planned_downtime_hr REAL,
            unplanned_downtime_hr REAL, operating_hours REAL)""",
        "fact_financial": """CREATE TABLE IF NOT EXISTS fact_financial (
            date_key INT PRIMARY KEY, cpo_price_per_mt REAL, pk_price_per_mt REAL,
            cpo_revenue REAL, pk_revenue REAL,
            ffb_purchase_cost REAL, chemical_cost REAL, labour_cost REAL,
            fuel_cost REAL, maintenance_cost REAL, transport_cost REAL,
            overhead_cost REAL, total_cost REAL,
            cost_per_mt_ffb REAL, cost_per_mt_cpo REAL)""",
        "fact_maintenance": """CREATE TABLE IF NOT EXISTS fact_maintenance (
            maintenance_id INT PRIMARY KEY, date_key INT, shift_key INT,
            station_key INT, maint_type_key INT, equipment_code TEXT,
            equipment_name TEXT, failure_mode TEXT, work_order TEXT,
            start_datetime TEXT, end_datetime TEXT,
            labour_hours REAL, parts_cost REAL, labour_cost REAL,
            vibration_before REAL, temperature_before REAL,
            oil_pressure_before REAL, was_predicted INT,
            prediction_days_ahead INT, technician_id TEXT, notes TEXT)""",
        "ml_anomalies": """CREATE TABLE IF NOT EXISTS ml_anomalies (
            anomaly_id INT PRIMARY KEY, detected_at TEXT, date_key INT,
            station_key INT, parameter_name TEXT, parameter_value REAL,
            anomaly_score REAL, is_anomaly INT, severity TEXT,
            expected_range_low REAL, expected_range_high REAL,
            acknowledged INT, acknowledged_by TEXT, root_cause TEXT)""",
    }

    for tbl, ddl in table_ddl.items():
        cur.execute(f"DROP TABLE IF EXISTS {tbl}")
        cur.execute(ddl)

    for table, rows in data.items():
        if not rows or table not in table_ddl:
            continue
        cols    = list(rows[0].keys())
        placeholders = ",".join(["?"] * len(cols))
        sql     = f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({placeholders})"
        values  = [[r.get(c) for c in cols] for r in rows]
        cur.executemany(sql, values)
        print(f"  ✓ SQLite: {table}  ({len(rows):,} rows)")

    conn.commit()
    conn.close()

# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Palm Oil Mill — Synthetic Data Generator")
    print("=" * 60)

    data = generate_all_data(start_year=2024)

    print("\n[CSV] Exporting CSV files ...")
    export_csv(data, DATA_DIR / "csv")

    print("\n[DB] Exporting SQLite database ...")
    export_sqlite(data, DB_PATH)

    print("\n[DONE] Data written to: " + str(DATA_DIR))
    print("\nRow counts:")
    for tbl_name, rows in data.items():
        count = len(rows)
        print("   " + tbl_name.ljust(30) + str(count).rjust(8) + " rows")
