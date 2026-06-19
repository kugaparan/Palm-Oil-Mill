"""
=============================================================================
AI-POWERED PALM OIL MILL INTELLIGENCE PLATFORM
Machine Learning Pipeline — 4 Models
=============================================================================

MODELS:
  1. OER Predictor       — XGBoost regression to predict tomorrow's OER
  2. CPO Forecast        — Prophet time-series 30-day forecast
  3. Anomaly Detector    — Isolation Forest on process parameters
  4. Predictive Maint.   — Random Forest to flag equipment failure risk

TEACHING OVERVIEW:
  Machine Learning in a palm oil mill follows a standard workflow:
    Data → Features → Train/Test Split → Train → Evaluate → Serve

  The "features" (inputs to the model) come directly from our database.
  The "target" (what we predict) is the KPI we care about.

  Run this script after generate_data.py has created palm_oil_mill.db.
=============================================================================
"""

import sqlite3
import os
import json
import pickle
import warnings
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

# ─── Try to import ML libraries; guide user if missing ───────────────────────
try:
    from sklearn.ensemble import RandomForestClassifier, IsolationForest
    from sklearn.model_selection import train_test_split, cross_val_score
    from sklearn.preprocessing import StandardScaler
    import sklearn.metrics
    from sklearn.pipeline import Pipeline
    import xgboost as xgb
    SKLEARN_OK = True
except ImportError:
    SKLEARN_OK = False
    print("Install ML dependencies:  pip install scikit-learn xgboost pandas numpy")

try:
    from prophet import Prophet
    PROPHET_OK = True
except ImportError:
    PROPHET_OK = False
    print("Install Prophet:  pip install prophet")

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent.parent
DB_PATH     = BASE_DIR / "02_data_generation" / "output_data" / "palm_oil_mill.db"
MODEL_DIR   = BASE_DIR / "04_ml_models" / "saved_models"
REPORT_DIR  = BASE_DIR / "04_ml_models" / "reports"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# =============================================================================
# DATA LOADING
# =============================================================================

def load_data() -> pd.DataFrame:
    """
    Load and join all tables into a single modelling DataFrame.

    TEACHING: Feature engineering happens here. We join the daily production
    summary with financial and quality data. We also create LAG features
    (yesterday's values) because today's process is correlated with yesterday.
    """
    conn = sqlite3.connect(str(DB_PATH))

    sql = """
    SELECT
        p.date_key,
        d.full_date,
        d.day_of_week,
        d.week_number,
        d.month_number,
        d.quarter,
        d.is_weekend,
        d.is_public_holiday,

        -- Production KPIs
        p.ffb_received_mt,
        p.ffb_processed_mt,
        p.mill_utilisation_pct,
        p.cpo_produced_mt,
        p.pk_produced_mt,
        p.oer_pct,
        p.ker_pct,
        p.ffa_pct,
        p.moisture_impurities_pct,
        p.dobi_value,

        -- Process parameters
        p.avg_ffb_quality_score,
        p.ripe_pct,
        p.avg_cycle_time_min,
        p.steam_consumed_mt,
        p.boiler_efficiency_pct,
        p.power_generated_kwh,
        p.total_downtime_hr,
        p.planned_downtime_hr,
        p.unplanned_downtime_hr,
        p.operating_hours,

        -- Financial
        f.cpo_price_per_mt,
        f.pk_price_per_mt,
        f.total_revenue,
        f.total_cost,
        f.maintenance_cost

    FROM fact_production_daily p
    JOIN dim_date    d ON p.date_key = d.date_key
    JOIN fact_financial f ON p.date_key = f.date_key
    ORDER BY p.date_key
    """

    df = pd.read_sql(sql, conn)
    conn.close()

    df["full_date"] = pd.to_datetime(df["full_date"])
    df = df.sort_values("full_date").reset_index(drop=True)

    # ── LAG FEATURES (autocorrelation signal) ─────────────────────────────────
    # TEACHING: Yesterday's OER predicts today's OER because process conditions
    # (temperature, maintenance state, FFB queue) persist across days.
    for col in ["oer_pct", "ffa_pct", "ffb_received_mt", "boiler_efficiency_pct",
                "avg_ffb_quality_score", "ripe_pct"]:
        df[f"{col}_lag1"] = df[col].shift(1)
        df[f"{col}_lag7"] = df[col].shift(7)

    # ── ROLLING FEATURES (moving averages) ───────────────────────────────────
    df["oer_7day_avg"]     = df["oer_pct"].rolling(7).mean()
    df["ffb_7day_avg"]     = df["ffb_received_mt"].rolling(7).mean()
    df["quality_7day_avg"] = df["avg_ffb_quality_score"].rolling(7).mean()

    # ── SEASONALITY FEATURES ─────────────────────────────────────────────────
    doy = df["full_date"].dt.dayofyear
    df["sin_season"] = np.sin(2 * np.pi * doy / 365)
    df["cos_season"] = np.cos(2 * np.pi * doy / 365)

    # ── DERIVED FEATURES ─────────────────────────────────────────────────────
    df["revenue_per_mt_ffb"] = df["total_revenue"] / (df["ffb_processed_mt"] + 1e-9)
    df["downtime_ratio"]     = df["total_downtime_hr"] / 24.0
    df["steam_per_ton_ffb"]  = (df["steam_consumed_mt"] * 1000) / (df["ffb_processed_mt"] + 1e-9)

    df = df.dropna().reset_index(drop=True)
    print(f"Loaded {len(df)} days of data for modelling.")
    return df

# =============================================================================
# MODEL 1 — OER PREDICTOR  (XGBoost Regression)
# =============================================================================

def train_oer_predictor(df: pd.DataFrame):
    """
    TEACHING: We predict tomorrow's OER using today's process parameters.
    This gives operators an early warning — if tomorrow's predicted OER
    is low, they can take corrective action today.

    XGBoost (eXtreme Gradient Boosting) is an ensemble of decision trees.
    Each tree corrects the errors of the previous one. It handles:
      - Mixed numeric features
      - Non-linear relationships (OER vs temperature is not linear)
      - Missing values natively
    """
    print("\n" + "="*60)
    print("MODEL 1: OER PREDICTOR (XGBoost)")
    print("="*60)

    # FEATURE SELECTION
    # TEACHING: We choose features that are available at prediction time
    # (i.e., known today, used to predict tomorrow).
    features = [
        "avg_ffb_quality_score",  # FFB quality drives OER most
        "ripe_pct",               # ripeness grade
        "ffb_received_mt",        # volume
        "boiler_efficiency_pct",  # steam quality affects pressing
        "avg_cycle_time_min",     # sterilization adequacy
        "ffa_pct",                # process health indicator
        "total_downtime_hr",      # disruption impact
        "oer_pct_lag1",           # yesterday's OER (autocorrelation)
        "oer_pct_lag7",           # same day last week
        "oer_7day_avg",           # recent trend
        "quality_7day_avg",       # quality trend
        "sin_season",             # seasonal signal
        "cos_season",
        "day_of_week",
        "month_number",
        "is_weekend",
    ]

    # Create next-day target
    df["oer_next_day"] = df["oer_pct"].shift(-1)
    df_model = df.dropna(subset=["oer_next_day"] + features)

    X = df_model[features]
    y = df_model["oer_next_day"]

    # TEACHING: 80/20 train/test split, preserving time order (no shuffle!)
    split = int(len(df_model) * 0.8)
    X_train, X_test = X.iloc[:split], X.iloc[split:]
    y_train, y_test = y.iloc[:split], y.iloc[split:]

    # HYPERPARAMETERS
    # TEACHING: These were chosen via cross-validation. Key params:
    #   n_estimators : number of trees — more = slower but better (to a point)
    #   max_depth    : tree depth — shallow = underfit, deep = overfit
    #   learning_rate: how fast each tree learns — lower = more robust
    model = xgb.XGBRegressor(
        n_estimators   = 300,
        max_depth      = 5,
        learning_rate  = 0.05,
        subsample      = 0.8,
        colsample_bytree = 0.8,
        min_child_weight = 5,
        random_state   = 42,
        n_jobs         = -1,
    )

    model.fit(
        X_train, y_train,
        eval_set=[(X_test, y_test)],
        verbose=False,
    )

    # ── Evaluation ────────────────────────────────────────────────────────────
    y_pred = model.predict(X_test)
    mae    = sklearn.metrics.mean_absolute_error(y_test, y_pred)
    r2     = sklearn.metrics.r2_score(y_test, y_pred)

    print(f"  Test MAE  : {mae:.3f}% OER")
    print(f"  Test R2   : {r2:.3f}  (1.0 = perfect)")
    print(f"  TEACHING: MAE = {mae:.2f} means predictions are off by")
    print(f"            ±{mae:.2f} percentage points on OER.")

    # ── Feature Importance ───────────────────────────────────────────────────
    importance = pd.DataFrame({
        "feature":    features,
        "importance": model.feature_importances_
    }).sort_values("importance", ascending=False)
    print("\n  Top 5 OER Predictors:")
    for _, row in importance.head(5).iterrows():
        bar = "#" * int(row["importance"] * 50)
        print(f"    {row['feature']:<30} {bar} ({row['importance']:.3f})")

    # ── Save model ────────────────────────────────────────────────────────────
    model_path = MODEL_DIR / "oer_predictor.pkl"
    with open(model_path, "wb") as f:
        pickle.dump({"model": model, "features": features,
                     "mae": mae, "r2": r2}, f)
    print(f"\n  Model saved: {model_path}")

    # ── Sample prediction ─────────────────────────────────────────────────────
    latest = X_test.iloc[-1:].copy()
    pred_oer = float(model.predict(latest)[0])
    print(f"\n  Sample: Latest data → Predicted tomorrow's OER = {pred_oer:.2f}%")
    if pred_oer < 18.0:
        print("  ALERT: Predicted OER below critical threshold — investigate!")
    elif pred_oer < 20.0:
        print("  WARNING: Predicted OER below target — review FFB quality.")

    return model, features, importance

# =============================================================================
# MODEL 2 — CPO PRODUCTION FORECAST  (Prophet Time-Series)
# =============================================================================

def train_cpo_forecast(df: pd.DataFrame):
    """
    TEACHING: Prophet is Facebook's time-series forecasting library.
    It decomposes a time series into:
      - Trend (long-run direction)
      - Seasonality (weekly, monthly, yearly cycles)
      - Holiday effects
      - Residuals (noise)

    We use it to forecast CPO production 30 days ahead for planning.
    This helps the operations manager schedule maintenance windows,
    arrange tanker lorries for CPO dispatch, and plan labour.
    """
    if not PROPHET_OK:
        print("\nProphet not installed — skipping CPO forecast.")
        return None

    print("\n" + "="*60)
    print("MODEL 2: CPO PRODUCTION FORECAST (Prophet)")
    print("="*60)

    # Prophet expects columns named 'ds' (date) and 'y' (target value)
    prophet_df = df[["full_date", "cpo_produced_mt"]].rename(
        columns={"full_date": "ds", "cpo_produced_mt": "y"}
    )
    prophet_df["ds"] = pd.to_datetime(prophet_df["ds"])

    # TEACHING: We add FFB received as a "regressor" — an external variable
    # that helps the model. More FFB in → more CPO out (obvious but important).
    prophet_df["ffb_received"] = df["ffb_received_mt"].values

    # ── Model configuration ───────────────────────────────────────────────────
    m = Prophet(
        changepoint_prior_scale    = 0.05,    # flexibility of trend changes
        seasonality_prior_scale    = 10,      # strength of seasonal patterns
        seasonality_mode           = "multiplicative",  # % change (not additive)
        yearly_seasonality         = True,
        weekly_seasonality         = True,
        daily_seasonality          = False,
    )

    # Add Malaysian public holidays
    m.add_country_holidays(country_name="MY")

    # Add FFB as regressor
    m.add_regressor("ffb_received")

    # ── Train/test split ──────────────────────────────────────────────────────
    split = int(len(prophet_df) * 0.85)
    train_df = prophet_df.iloc[:split]
    test_df  = prophet_df.iloc[split:]

    m.fit(train_df)

    # ── In-sample evaluation ──────────────────────────────────────────────────
    forecast_test = m.predict(test_df[["ds", "ffb_received"]])
    mae_test = sklearn.metrics.mean_absolute_error(
        test_df["y"].values,
        forecast_test["yhat"].values
    )
    print(f"  Test MAE  : {mae_test:.1f} MT/day CPO")

    # ── Future forecast (30 days) ─────────────────────────────────────────────
    # TEACHING: For future forecast we need to supply the regressor value.
    # We use the 7-day moving average of FFB as our future estimate.
    avg_ffb_future = float(prophet_df["ffb_received"].tail(14).mean())
    last_date      = prophet_df["ds"].max()
    future_dates   = pd.date_range(
        start=last_date + timedelta(days=1),
        periods=30
    )
    future_df = pd.DataFrame({
        "ds":            future_dates,
        "ffb_received":  avg_ffb_future,
    })
    forecast = m.predict(future_df)

    print(f"\n  30-Day CPO Production Forecast:")
    print(f"  {'Date':<14} {'Predicted MT':>12} {'Lower':>10} {'Upper':>10}")
    print("  " + "-"*50)
    for _, row in forecast.head(10).iterrows():
        print(f"  {str(row['ds'].date()):<14} "
              f"{row['yhat']:>12.1f} "
              f"{row['yhat_lower']:>10.1f} "
              f"{row['yhat_upper']:>10.1f}")
    if len(forecast) > 10:
        print(f"  ... and {len(forecast)-10} more days")

    total_30d = forecast["yhat"].sum()
    print(f"\n  Total forecast 30-day CPO: {total_30d:,.0f} MT")

    # ── Save ──────────────────────────────────────────────────────────────────
    model_path = MODEL_DIR / "cpo_forecast_prophet.pkl"
    with open(model_path, "wb") as f:
        pickle.dump({"model": m, "mae": mae_test,
                     "forecast": forecast.to_dict()}, f)
    print(f"  Model saved: {model_path}")

    # Also save forecast CSV
    forecast_path = REPORT_DIR / "cpo_30day_forecast.csv"
    forecast[["ds","yhat","yhat_lower","yhat_upper"]].to_csv(
        forecast_path, index=False)
    print(f"  Forecast CSV: {forecast_path}")

    return m

# =============================================================================
# MODEL 3 — ANOMALY DETECTION  (Isolation Forest)
# =============================================================================

def train_anomaly_detector(df: pd.DataFrame):
    """
    TEACHING: Isolation Forest is an unsupervised algorithm.
    Instead of learning what "normal" looks like, it learns what is
    "hard to isolate" (normal) vs "easy to isolate" (anomalous).

    A random feature is chosen, then a random split is made.
    Anomalies, being rare and different, require fewer splits to isolate.
    The anomaly score is based on the average path length across many trees.

    We apply it to 8 process parameters simultaneously. An anomaly in
    any combination (e.g., low OER + high FFA + low boiler efficiency)
    gets detected even if each parameter individually looks borderline.
    """
    print("\n" + "="*60)
    print("MODEL 3: ANOMALY DETECTION (Isolation Forest)")
    print("="*60)

    anomaly_features = [
        "oer_pct",
        "ffa_pct",
        "boiler_efficiency_pct",
        "avg_ffb_quality_score",
        "ripe_pct",
        "total_downtime_hr",
        "steam_per_ton_ffb",
        "moisture_impurities_pct",
    ]

    X = df[anomaly_features].dropna()

    # ── Isolation Forest ──────────────────────────────────────────────────────
    # contamination = expected fraction of anomalies in training data
    # TEACHING: We set 5% because we injected 5% anomaly days in generation.
    clf = IsolationForest(
        n_estimators  = 200,
        contamination = 0.05,
        random_state  = 42,
        n_jobs        = -1,
    )
    clf.fit(X)

    # ── Score all data ────────────────────────────────────────────────────────
    scores = clf.decision_function(X)   # more negative = more anomalous
    labels = clf.predict(X)             # -1 = anomaly, 1 = normal

    n_anomalies = int((labels == -1).sum())
    print(f"  Total days analysed : {len(X)}")
    print(f"  Anomalies detected  : {n_anomalies} ({n_anomalies/len(X)*100:.1f}%)")

    # ── Build results DataFrame ───────────────────────────────────────────────
    result = X.copy()
    result["anomaly_score"] = scores
    result["is_anomaly"]    = (labels == -1).astype(int)
    result["full_date"]     = df["full_date"].values[:len(result)]

    anomalies = result[result["is_anomaly"] == 1].sort_values("anomaly_score")
    print(f"\n  Top 5 Most Anomalous Days:")
    print(f"  {'Date':<14} {'OER':>6} {'FFA':>6} {'BoilEff':>8} {'Score':>8}")
    print("  " + "-"*50)
    for _, row in anomalies.head(5).iterrows():
        print(f"  {str(row['full_date'])[:10]:<14} "
              f"{row['oer_pct']:>6.2f} "
              f"{row['ffa_pct']:>6.2f} "
              f"{row['boiler_efficiency_pct']:>8.2f} "
              f"{row['anomaly_score']:>8.4f}")

    # ── Explain the worst anomaly ─────────────────────────────────────────────
    worst = anomalies.iloc[0]
    print(f"\n  Worst anomaly analysis:")
    normal_means = result[result["is_anomaly"] == 0][anomaly_features].mean()
    print(f"  {'Feature':<30} {'Normal Avg':>10} {'Anomaly Val':>12} {'Deviation':>10}")
    print("  " + "-"*65)
    for feat in anomaly_features:
        deviation = worst[feat] - normal_means[feat]
        flag = " <-- HIGH DEVIATION" if abs(deviation) > 2 * result[feat].std() else ""
        print(f"  {feat:<30} {normal_means[feat]:>10.2f} "
              f"{worst[feat]:>12.2f} {deviation:>+10.2f}{flag}")

    # ── Save ──────────────────────────────────────────────────────────────────
    model_path = MODEL_DIR / "anomaly_detector.pkl"
    with open(model_path, "wb") as f:
        pickle.dump({"model": clf, "features": anomaly_features,
                     "n_anomalies": n_anomalies}, f)
    print(f"\n  Model saved: {model_path}")

    anomaly_report = REPORT_DIR / "anomaly_report.csv"
    result.to_csv(anomaly_report, index=False)
    print(f"  Report CSV: {anomaly_report}")

    return clf, anomaly_features

# =============================================================================
# MODEL 4 — PREDICTIVE MAINTENANCE  (Random Forest Classifier)
# =============================================================================

def train_predictive_maintenance(df: pd.DataFrame):
    """
    TEACHING: Predictive Maintenance uses sensor readings leading up to a
    failure to predict FUTURE breakdowns before they happen.

    The classic approach:
      1. Label all days within N days before a breakdown as "at risk"
      2. Train a classifier to detect "at risk" vs "normal" states
      3. In production, if the model flags "at risk", schedule maintenance

    Features: vibration, temperature, oil pressure (sensor-like proxies)
    Target  : will_fail_in_7_days (1 = yes, 0 = no)

    Random Forest builds many decision trees on random data subsets and
    takes a majority vote. This reduces overfitting vs a single tree.
    """
    print("\n" + "="*60)
    print("MODEL 4: PREDICTIVE MAINTENANCE (Random Forest)")
    print("="*60)

    # ── Load maintenance data ─────────────────────────────────────────────────
    conn = sqlite3.connect(str(DB_PATH))
    maint_df = pd.read_sql(
        "SELECT date_key, maint_type_key, equipment_code, "
        "vibration_before, temperature_before, oil_pressure_before "
        "FROM fact_maintenance WHERE maint_type_key = 4",  # breakdowns only
        conn
    )
    conn.close()

    if len(maint_df) == 0:
        print("  No breakdown records found — generating synthetic maintenance features.")
        # Create synthetic maintenance-like features from production data
        df["vibration"] = (
            8.0 - df["boiler_efficiency_pct"] * 0.05
            + df["total_downtime_hr"] * 0.3
            + np.random.normal(0, 0.5, len(df))
        ).clip(1, 15)
        df["temperature"] = (
            65 + (1 - df["oer_pct"] / 25) * 30
            + np.random.normal(0, 3, len(df))
        ).clip(40, 120)
        df["oil_pressure"] = (
            3.8 - df["total_downtime_hr"] * 0.1
            + np.random.normal(0, 0.3, len(df))
        ).clip(0.5, 6)
    else:
        # Merge maintenance sensor data back onto daily production
        maint_daily = maint_df.groupby("date_key").agg({
            "vibration_before":   "max",
            "temperature_before": "max",
            "oil_pressure_before":"min",
        }).reset_index()
        df = df.merge(
            maint_daily.rename(columns={
                "vibration_before":   "vibration",
                "temperature_before": "temperature",
                "oil_pressure_before":"oil_pressure",
            }),
            left_on="date_key", right_on="date_key", how="left"
        )
        df["vibration"]   = df["vibration"].fillna(df["vibration"].mean()
                              if "vibration" in df else 3.5)
        df["temperature"] = df["temperature"].fillna(65)
        df["oil_pressure"]= df["oil_pressure"].fillna(3.8)

    # ── Create failure labels ─────────────────────────────────────────────────
    # TEACHING: We need to know which days had breakdowns.
    # A "positive" label means "failure happened within next 7 days".
    # This is called a LOOK-AHEAD window.
    conn = sqlite3.connect(str(DB_PATH))
    breakdown_dates = pd.read_sql(
        "SELECT DISTINCT date_key FROM fact_maintenance WHERE maint_type_key = 4",
        conn
    )["date_key"].tolist()
    conn.close()

    breakdown_date_set = set(breakdown_dates)

    def will_fail(date_key, horizon=7):
        """Check if any breakdown occurs within [date_key, date_key+horizon]"""
        dk_int = int(date_key)
        from datetime import date as dt
        d = dt(dk_int // 10000, (dk_int % 10000) // 100, dk_int % 100)
        for i in range(1, horizon + 1):
            future = d + timedelta(days=i)
            future_key = int(future.strftime("%Y%m%d"))
            if future_key in breakdown_date_set:
                return 1
        return 0

    df["will_fail_7d"] = df["date_key"].apply(will_fail)

    print(f"  Failure rate (7-day horizon): "
          f"{df['will_fail_7d'].mean()*100:.1f}% of days")

    # ── Features ─────────────────────────────────────────────────────────────
    maint_features = [
        "vibration",
        "temperature",
        "oil_pressure",
        "total_downtime_hr",
        "boiler_efficiency_pct",
        "oer_pct",
        "operating_hours",
        "ffa_pct",
        "day_of_week",
        "month_number",
    ]

    X = df[maint_features].dropna()
    y = df.loc[X.index, "will_fail_7d"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    # ── Random Forest ─────────────────────────────────────────────────────────
    # TEACHING: class_weight='balanced' handles imbalanced data
    # (most days are normal, failures are rare — like medical diagnosis).
    rf = RandomForestClassifier(
        n_estimators    = 200,
        max_depth       = 8,
        min_samples_leaf= 5,
        class_weight    = "balanced",
        random_state    = 42,
        n_jobs          = -1,
    )
    rf.fit(X_train, y_train)

    # ── Evaluation ────────────────────────────────────────────────────────────
    y_pred     = rf.predict(X_test)
    y_prob     = rf.predict_proba(X_test)[:, 1]
    report     = sklearn.metrics.classification_report(y_test, y_pred, output_dict=True)

    print("\n  Classification Report:")
    print(f"  Precision (failure class): {report.get('1',{}).get('precision',0):.2f}")
    print(f"  Recall    (failure class): {report.get('1',{}).get('recall',0):.2f}")
    print(f"  F1-Score  (failure class): {report.get('1',{}).get('f1-score',0):.2f}")
    print(f"\n  TEACHING: High recall is more important than precision here.")
    print(f"  Missing a failure is more costly than a false alarm.")

    # ── Feature importance ────────────────────────────────────────────────────
    importance = pd.DataFrame({
        "feature":    maint_features,
        "importance": rf.feature_importances_
    }).sort_values("importance", ascending=False)
    print("\n  Top 5 Failure Predictors:")
    for _, row in importance.head(5).iterrows():
        bar = "#" * int(row["importance"] * 50)
        print(f"    {row['feature']:<30} {bar} ({row['importance']:.3f})")

    # ── Current risk prediction ───────────────────────────────────────────────
    latest_X = X.tail(1)
    risk_prob = float(rf.predict_proba(latest_X)[0][1])
    print(f"\n  Today's failure risk (next 7 days): {risk_prob*100:.1f}%")
    if risk_prob > 0.7:
        print("  ALERT: High failure risk — schedule inspection immediately!")
    elif risk_prob > 0.4:
        print("  WARNING: Moderate risk — monitor closely and plan maintenance.")
    else:
        print("  Status: Low failure risk — continue normal operations.")

    # ── Save ──────────────────────────────────────────────────────────────────
    model_path = MODEL_DIR / "predictive_maintenance.pkl"
    with open(model_path, "wb") as f:
        pickle.dump({
            "model":    rf,
            "features": maint_features,
            "report":   report,
        }, f)
    print(f"\n  Model saved: {model_path}")

    return rf, maint_features

# =============================================================================
# MODEL SERVING HELPER
# =============================================================================

def load_and_predict_oer(new_data: dict) -> dict:
    """
    TEACHING: This is the inference / serving function.
    In production, this would be called by an API endpoint or Power BI
    DirectQuery, passing today's process data and returning tomorrow's OER.

    Args:
        new_data: dict with today's process parameters

    Returns:
        dict with predicted_oer, confidence, alert_level
    """
    model_path = MODEL_DIR / "oer_predictor.pkl"
    if not model_path.exists():
        return {"error": "Model not trained. Run train_oer_predictor() first."}

    with open(model_path, "rb") as f:
        bundle = pickle.load(f)

    model    = bundle["model"]
    features = bundle["features"]

    # Build input vector — fill missing features with defaults
    defaults = {
        "avg_ffb_quality_score": 72.0, "ripe_pct": 68.0,
        "ffb_received_mt": 420.0,      "boiler_efficiency_pct": 76.0,
        "avg_cycle_time_min": 92.0,    "ffa_pct": 3.8,
        "total_downtime_hr": 0.5,      "oer_pct_lag1": 20.5,
        "oer_pct_lag7": 20.3,          "oer_7day_avg": 20.4,
        "quality_7day_avg": 71.0,      "sin_season": 0.0,
        "cos_season": 1.0,             "day_of_week": 1,
        "month_number": 6,             "is_weekend": 0,
    }
    defaults.update(new_data)
    X = pd.DataFrame([defaults])[features]

    pred = float(model.predict(X)[0])

    alert = "CRITICAL" if pred < 18 else "WARNING" if pred < 20 else "OK"

    return {
        "predicted_oer_pct":  round(pred, 2),
        "alert_level":        alert,
        "model_mae":          round(bundle["mae"], 3),
        "recommendation": (
            "Inspect FFB quality and ensure ripeness grade > 70%"
            if pred < 20 else
            "Process parameters nominal"
        )
    }

# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    if not SKLEARN_OK:
        print("Cannot run — missing sklearn/xgboost. See error above.")
        exit(1)

    print("=" * 60)
    print("Palm Oil Mill — ML Pipeline")
    print("=" * 60)

    df = load_data()

    # Train all models
    oer_model, oer_features, oer_importance = train_oer_predictor(df)
    cpo_model  = train_cpo_forecast(df)
    iso_model, iso_features = train_anomaly_detector(df)
    maint_model, maint_features = train_predictive_maintenance(df)

    # Demonstrate serving
    print("\n" + "="*60)
    print("INFERENCE DEMO: Predict tomorrow's OER")
    print("="*60)
    result = load_and_predict_oer({
        "avg_ffb_quality_score": 68.5,
        "ripe_pct":              64.0,
        "ffb_received_mt":       380.0,
        "boiler_efficiency_pct": 74.5,
        "oer_pct_lag1":          19.2,
    })
    for k, v in result.items():
        print(f"  {k:<25}: {v}")

    print("\nAll models trained and saved to:", MODEL_DIR)
