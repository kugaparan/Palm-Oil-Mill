"""
=============================================================================
AI-POWERED PALM OIL MILL INTELLIGENCE PLATFORM
Agentic AI Assistant — Multi-Tool Investigator & Report Generator
=============================================================================

WHAT IS AN AI AGENT?
  An AI agent is more than a chatbot — it can:
    1. PLAN: decide which steps to take
    2. ACT: call tools (query DB, run ML, search docs)
    3. OBSERVE: read the tool output
    4. REFLECT: decide whether to act again or answer

  TEACHING: The ReAct (Reasoning + Acting) loop:
    Thought → Action → Observation → Thought → ... → Final Answer

  This agent is given 5 tools:
    - query_database      : run SQL against palm_oil_mill.db
    - get_oer_prediction  : call the ML model
    - detect_anomalies    : run Isolation Forest on current data
    - search_sop          : search plant manuals via RAG
    - generate_report     : write a formatted report to disk

  It uses these tools to:
    A) Investigate low OER
    B) Investigate low production
    C) Investigate boiler abnormalities
    D) Generate daily operational reports
=============================================================================
"""

import os
import json
import sqlite3
import pickle
from pathlib import Path
from datetime import datetime, date, timedelta
from typing import Callable, Optional
import textwrap

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent.parent
DB_PATH     = BASE_DIR / "02_data_generation" / "output_data" / "palm_oil_mill.db"
MODEL_DIR   = BASE_DIR / "04_ml_models" / "saved_models"
REPORT_DIR  = BASE_DIR / "06_agentic_ai" / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# =============================================================================
# TOOL DEFINITIONS
# =============================================================================
# TEACHING: Each tool is a Python function with a clear docstring.
# The agent receives the tool name + description and decides when to call it.

def query_database(sql: str) -> str:
    """
    Execute a SQL query against the palm oil mill database.
    Returns results as a formatted string.

    Args:
        sql: SQL query string (SELECT only for safety)

    Returns:
        Query results as string or error message
    """
    if not DB_PATH.exists():
        return f"Database not found at {DB_PATH}. Run generate_data.py first."

    # Safety: only allow SELECT
    sql_clean = sql.strip().upper()
    if not sql_clean.startswith("SELECT") and not sql_clean.startswith("WITH"):
        return "ERROR: Only SELECT queries are allowed."

    try:
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        conn.close()

        if not rows:
            return "Query returned no results."

        # Format as table
        headers = rows[0].keys()
        lines = [" | ".join(str(h) for h in headers)]
        lines.append("-" * len(lines[0]))
        for row in rows[:20]:  # limit to 20 rows for readability
            lines.append(" | ".join(str(v) if v is not None else "NULL"
                                    for v in row))
        if len(rows) > 20:
            lines.append(f"... ({len(rows)} total rows, showing first 20)")
        return "\n".join(lines)

    except Exception as e:
        return f"SQL Error: {str(e)}"


def get_oer_prediction(today_params: dict) -> str:
    """
    Run the OER prediction model with today's process parameters.

    Args:
        today_params: dict with keys like avg_ffb_quality_score,
                      ripe_pct, ffb_received_mt, boiler_efficiency_pct

    Returns:
        Prediction result as string
    """
    model_path = MODEL_DIR / "oer_predictor.pkl"
    if not model_path.exists():
        # Return simulated prediction
        quality = float(today_params.get("avg_ffb_quality_score", 72))
        ripe    = float(today_params.get("ripe_pct", 68))
        simulated_oer = 15.0 + (ripe - 65) * 0.10 + (quality - 70) * 0.05
        simulated_oer = max(14, min(24, simulated_oer))
        return (f"[Simulated - model not trained]\n"
                f"Predicted tomorrow OER: {simulated_oer:.2f}%\n"
                f"Alert: {'WARNING - below target' if simulated_oer < 20 else 'OK'}")

    try:
        import pandas as pd
        with open(model_path, "rb") as f:
            bundle = pickle.load(f)
        model    = bundle["model"]
        features = bundle["features"]
        defaults = {
            "avg_ffb_quality_score": 72.0, "ripe_pct": 68.0,
            "ffb_received_mt": 420.0, "boiler_efficiency_pct": 76.0,
            "avg_cycle_time_min": 92.0, "ffa_pct": 3.8,
            "total_downtime_hr": 0.5, "oer_pct_lag1": 20.5,
            "oer_pct_lag7": 20.3, "oer_7day_avg": 20.4,
            "quality_7day_avg": 71.0, "sin_season": 0.0,
            "cos_season": 1.0, "day_of_week": 1,
            "month_number": 6, "is_weekend": 0,
        }
        defaults.update(today_params)
        X = pd.DataFrame([defaults])[features]
        pred = float(model.predict(X)[0])
        alert = "CRITICAL" if pred < 18 else "WARNING" if pred < 20 else "OK"
        return (f"Predicted tomorrow OER: {pred:.2f}%\n"
                f"Status: {alert}\n"
                f"Model MAE: ±{bundle['mae']:.2f}%")
    except Exception as e:
        return f"Prediction error: {str(e)}"


def detect_anomalies(date_key_int: int) -> str:
    """
    Run anomaly detection on a specific day's process parameters.

    Args:
        date_key_int: date key integer e.g. 20240315

    Returns:
        Anomaly detection result as string
    """
    if not DB_PATH.exists():
        return "Database not found. Run generate_data.py first."

    conn = sqlite3.connect(str(DB_PATH))
    row = conn.execute("""
        SELECT p.oer_pct, p.ffa_pct, p.boiler_efficiency_pct,
               p.avg_ffb_quality_score, p.ripe_pct,
               p.total_downtime_hr, p.moisture_impurities_pct,
               p.steam_consumed_mt, p.ffb_processed_mt
        FROM fact_production_daily p
        WHERE p.date_key = ?
    """, (date_key_int,)).fetchone()
    conn.close()

    if not row:
        return f"No data found for date_key {date_key_int}"

    (oer, ffa, boil_eff, quality, ripe, downtime, mi, steam, ffb) = row
    steam_per_ton = (steam * 1000 / ffb) if ffb else 0

    # Reference ranges (normal operating bounds)
    checks = {
        "OER %":                 (oer,         18.0, 23.5, "Low OER detected"),
        "FFA %":                 (ffa,          0.0,  5.0, "High FFA — CPO quality risk"),
        "Boiler Efficiency %":   (boil_eff,    70.0, 88.0, "Low boiler efficiency"),
        "FFB Quality Score":     (quality,     60.0, 95.0, "Poor FFB quality"),
        "Ripe %":                (ripe,        55.0, 90.0, "Low ripe FFB proportion"),
        "Downtime Hours":        (downtime,     0.0,  4.0, "Excessive downtime"),
        "M&I %":                 (mi,           0.0,  0.30,"High moisture/impurities"),
        "Steam per ton FFB (kg)":(steam_per_ton,430.0,570.0,"Steam consumption abnormal"),
    }

    alerts = []
    normal = []
    for param, (val, lo, hi, msg) in checks.items():
        if val is None:
            continue
        if val < lo or val > hi:
            direction = "LOW" if val < lo else "HIGH"
            alerts.append(f"  ANOMALY [{direction}]: {param} = {val:.2f} "
                          f"(expected {lo}-{hi}) — {msg}")
        else:
            normal.append(f"  OK: {param} = {val:.2f}")

    if alerts:
        result = f"ANOMALIES DETECTED for {date_key_int}:\n"
        result += "\n".join(alerts)
        result += f"\n\nNormal parameters:\n" + "\n".join(normal)
    else:
        result = f"No anomalies detected for {date_key_int}. All parameters within range.\n"
        result += "\n".join(normal)

    return result


def search_sop(query: str) -> str:
    """
    Search plant SOPs and manuals for relevant information.

    Args:
        query: question or topic to search for

    Returns:
        Relevant SOP content as string
    """
    # Keyword-based SOP search (fallback when vector store isn't available)
    from pathlib import Path
    doc_dir = BASE_DIR / "05_rag_chatbot" / "documents"

    if not doc_dir.exists():
        return ("SOP documents not found. "
                "Run rag_chatbot.py to create sample documents.")

    query_lower = query.lower()
    results = []

    for sop_file in sorted(doc_dir.glob("*.txt")):
        with open(sop_file, "r", encoding="utf-8") as f:
            content = f.read()
        content_lower = content.lower()

        # Score relevance by keyword count
        keywords = query_lower.split()
        score = sum(content_lower.count(kw) for kw in keywords)

        if score > 0:
            # Extract most relevant paragraphs
            paragraphs = content.split("\n\n")
            relevant = [p.strip() for p in paragraphs
                       if any(kw in p.lower() for kw in keywords)][:3]
            if relevant:
                results.append((score, sop_file.name, "\n\n".join(relevant)))

    if not results:
        return f"No SOP content found relevant to: '{query}'"

    results.sort(key=lambda x: x[0], reverse=True)
    output = f"SOP RESULTS for '{query}':\n\n"
    for score, name, content in results[:2]:
        output += f"Source: {name} (relevance score: {score})\n"
        output += "-" * 40 + "\n"
        output += textwrap.fill(content, width=80) + "\n\n"

    return output


def generate_report(report_type: str, content: str, date_str: str = None) -> str:
    """
    Save an investigation or daily report to disk.

    Args:
        report_type: 'investigation', 'daily_ops', 'anomaly', 'maintenance'
        content: full report text
        date_str: date string YYYY-MM-DD (defaults to today)

    Returns:
        Path to saved report
    """
    if not date_str:
        date_str = datetime.now().strftime("%Y-%m-%d")

    filename = f"{date_str}_{report_type}.txt"
    path = REPORT_DIR / filename

    header = f"""
{'='*70}
PALM OIL MILL INTELLIGENCE PLATFORM
{report_type.upper().replace('_', ' ')} REPORT
Date     : {date_str}
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
Agent    : Agentic AI Assistant v1.0
{'='*70}

"""
    full_content = header + content
    with open(path, "w", encoding="utf-8") as f:
        f.write(full_content)

    return f"Report saved: {path}"

# =============================================================================
# AGENT TOOL REGISTRY
# =============================================================================

TOOLS = {
    "query_database": {
        "function":    query_database,
        "description": "Run SQL SELECT on palm oil mill database to get production data",
        "example":     "SELECT oer_pct, date_key FROM fact_production_daily ORDER BY date_key DESC LIMIT 7"
    },
    "get_oer_prediction": {
        "function":    get_oer_prediction,
        "description": "Predict tomorrow's OER using ML model",
        "example":     '{"avg_ffb_quality_score": 68, "ripe_pct": 63}'
    },
    "detect_anomalies": {
        "function":    detect_anomalies,
        "description": "Check if a specific date has anomalous process parameters",
        "example":     "20240315"
    },
    "search_sop": {
        "function":    search_sop,
        "description": "Search plant manuals and SOPs for operational guidance",
        "example":     "low OER causes and remediation"
    },
    "generate_report": {
        "function":    generate_report,
        "description": "Save a formatted report to disk",
        "example":     '{"report_type": "investigation", "content": "..."}'
    },
}

# =============================================================================
# SIMPLE RULE-BASED AGENT (works without LLM API key)
# =============================================================================

class PalmMillAgent:
    """
    TEACHING: This is a structured rule-based agent.
    Each investigation method follows a ReAct-style loop:
      1. Gather data (Act: query_database)
      2. Analyse (Thought: interpret results)
      3. Search for guidance (Act: search_sop)
      4. Conclude and recommend (Thought)
      5. Write report (Act: generate_report)

    In production you'd replace the rule-based logic with an LLM that
    generates the tool call sequence dynamically. But this version works
    without any API key and is fully deterministic.
    """

    def __init__(self):
        self.log = []
        print("PalmMill Agentic AI Assistant initialised.")
        print(f"Database: {DB_PATH}")
        print(f"Reports will be saved to: {REPORT_DIR}")

    def _think(self, thought: str):
        self.log.append(f"[THOUGHT] {thought}")
        print(f"\n  Thought: {thought}")

    def _act(self, tool: str, args) -> str:
        self.log.append(f"[ACTION] {tool}({str(args)[:80]})")
        print(f"  Action: {tool}()")
        result = TOOLS[tool]["function"](args) if not isinstance(args, dict) \
                 else TOOLS[tool]["function"](**args)
        self.log.append(f"[OBS]    {str(result)[:200]}")
        print(f"  Observation: {str(result)[:200]}...")
        return result

    # ─── Investigation A: Low OER ─────────────────────────────────────────────

    def investigate_low_oer(self, target_date: str = None) -> str:
        """
        TEACHING: This agent follows the OER investigation tree in SOP-003.
        It checks 5 possible root causes systematically.
        """
        print("\n" + "="*60)
        print("AGENT: Investigating Low OER")
        print("="*60)
        self.log = []

        if not target_date:
            target_date = (date.today() - timedelta(days=1)).isoformat()

        dk = int(target_date.replace("-", ""))

        # Step 1: Get current OER metrics
        self._think("First, let me retrieve the current OER and compare to recent average.")
        oer_data = self._act("query_database", f"""
            SELECT d.full_date, p.oer_pct, p.ffa_pct,
                   p.avg_ffb_quality_score, p.ripe_pct,
                   p.total_downtime_hr, p.boiler_efficiency_pct
            FROM fact_production_daily p
            JOIN dim_date d ON p.date_key = d.date_key
            ORDER BY p.date_key DESC LIMIT 8
        """)

        # Step 2: Check anomalies
        self._think(f"Now I'll check if {target_date} has any parameter anomalies.")
        anomaly_result = self._act("detect_anomalies", dk)

        # Step 3: Check FFB quality by estate
        self._think("FFB quality is the #1 driver of OER. Let me check estate quality.")
        estate_data = self._act("query_database", f"""
            SELECT e.estate_name, AVG(i.ripe_pct) as avg_ripe,
                   AVG(i.ffb_quality_score) as avg_quality,
                   SUM(i.gross_weight_mt - i.tare_weight_mt) as total_ffb
            FROM fact_ffb_intake i
            JOIN dim_estate e ON i.estate_key = e.estate_key
            WHERE i.date_key = {dk}
            GROUP BY e.estate_name
            ORDER BY avg_quality ASC
        """)

        # Step 4: Check oil room losses
        self._think("Now checking oil room extraction losses — press and clarifier.")
        oil_room_data = self._act("query_database", f"""
            SELECT shift_key,
                   ffb_processed_mt, cpo_produced_mt,
                   (cpo_produced_mt * 100.0 / ffb_processed_mt) as oer_pct,
                   press_oil_loss_pct, fibre_oil_content_pct,
                   sludge_oil_loss_pct, clarifier_temp_c
            FROM fact_oil_room
            WHERE date_key = {dk}
            ORDER BY shift_key
        """)

        # Step 5: Check sterilizer performance
        self._think("Let me check sterilizer performance — under-sterilization = poor OER.")
        ster_data = self._act("query_database", f"""
            SELECT sterilizer_no,
                   AVG(peak3_pressure_bar) as avg_peak3,
                   AVG(avg_temp_c) as avg_temp,
                   AVG(steam_consumed_kg / ffb_loaded_mt) as steam_per_mt,
                   COUNT(*) as cycles,
                   SUM(CASE WHEN cycle_result != 'Normal' THEN 1 ELSE 0 END) as bad_cycles
            FROM fact_sterilizer
            WHERE date_key = {dk}
            GROUP BY sterilizer_no
        """)

        # Step 6: Search SOP for guidance
        self._think("Consulting SOP for low OER investigation protocol.")
        sop_guidance = self._act("search_sop", "low OER investigation root cause press cage sludge")

        # Step 7: Get OER prediction for tomorrow
        self._think("Let me predict tomorrow's OER to assess if the problem is continuing.")
        pred_result = self._act("get_oer_prediction", {
            "avg_ffb_quality_score": 70.0,
            "ripe_pct": 65.0,
            "ffb_received_mt": 400.0,
            "boiler_efficiency_pct": 75.0,
        })

        # ── Compile Report ────────────────────────────────────────────────────
        report_content = f"""
INVESTIGATION: LOW OER ANALYSIS
Date Under Review: {target_date}
============================================================

1. RECENT OER TREND
{oer_data}

2. ANOMALY DETECTION RESULTS
{anomaly_result}

3. FFB QUALITY BY ESTATE (key OER driver)
{estate_data}

4. OIL ROOM SHIFT PERFORMANCE
{oil_room_data}

5. STERILIZER PERFORMANCE
{ster_data}

6. SOP GUIDANCE
{sop_guidance[:500]}

7. TOMORROW'S OER FORECAST
{pred_result}

============================================================
AGENT CONCLUSIONS:
- Primary investigation areas based on data above
- If ripe_pct < 65%: FFB quality is the root cause — escalate to estate
- If press_oil_loss > 6%: press cage maintenance required
- If clarifier_temp < 85°C: increase steam to clarifier
- If any sterilizer avg_peak3 < 2.7 bar: recalibrate pressure regulator
- If boiler_efficiency < 72%: see boiler anomaly investigation

AGENT RECOMMENDATION:
1. Review FFB intake for affected period — identify poor-quality supplier
2. Conduct press cage inspection if fibre oil content > 6%
3. Review clarifier temperature logs for low-temp periods
4. Verify sterilizer peak pressures against chart recorder
5. Submit Low OER Report to Production Manager within 4 hours

Investigation steps taken: {len(self.log)} actions
"""
        save_result = generate_report("low_oer_investigation", report_content, target_date)
        print(f"\n  {save_result}")
        return report_content

    # ─── Investigation B: Low Production ─────────────────────────────────────

    def investigate_low_production(self, target_date: str = None) -> str:
        print("\n" + "="*60)
        print("AGENT: Investigating Low Production")
        print("="*60)
        self.log = []

        if not target_date:
            target_date = (date.today() - timedelta(days=1)).isoformat()
        dk = int(target_date.replace("-", ""))

        self._think("Checking production volume against 30-day average.")
        prod_data = self._act("query_database", f"""
            SELECT d.full_date, p.ffb_received_mt, p.ffb_processed_mt,
                   p.cpo_produced_mt, p.mill_utilisation_pct,
                   p.total_downtime_hr, p.operating_hours
            FROM fact_production_daily p
            JOIN dim_date d ON p.date_key = d.date_key
            ORDER BY p.date_key DESC LIMIT 10
        """)

        self._think("Checking maintenance downtime events for this date.")
        maint_data = self._act("query_database", f"""
            SELECT m.equipment_name, m.failure_mode,
                   m.start_datetime, m.end_datetime, m.downtime_hr,
                   t.type_name
            FROM fact_maintenance m
            JOIN dim_maintenance_type t ON m.maint_type_key = t.maint_type_key
            WHERE m.date_key = {dk}
            ORDER BY m.downtime_hr DESC
        """)

        self._think("Checking if FFB supply was the constraint.")
        supply_data = self._act("query_database", f"""
            SELECT e.estate_name, e.estate_type,
                   COUNT(*) as lorry_count,
                   SUM(i.gross_weight_mt - i.tare_weight_mt) as total_nett_mt
            FROM fact_ffb_intake i
            JOIN dim_estate e ON i.estate_key = e.estate_key
            WHERE i.date_key = {dk}
            GROUP BY e.estate_name
            ORDER BY total_nett_mt DESC
        """)

        report_content = f"""
INVESTIGATION: LOW PRODUCTION ANALYSIS
Date Under Review: {target_date}

1. PRODUCTION TREND (Last 10 Days)
{prod_data}

2. DOWNTIME EVENTS ON {target_date}
{maint_data}

3. FFB SUPPLY BY ESTATE
{supply_data}

============================================================
AGENT CONCLUSIONS:
- Compare today's FFB received vs prior 7-day average
- If FFB < 80% of average: supply constraint — contact estates
- If downtime > 4 hours: equipment failure is production bottleneck
- If mill_utilisation < 70%: scheduling or throughput issue
"""
        save_result = generate_report("low_production_investigation", report_content, target_date)
        print(f"\n  {save_result}")
        return report_content

    # ─── Investigation C: Boiler Abnormalities ────────────────────────────────

    def investigate_boiler(self, target_date: str = None) -> str:
        print("\n" + "="*60)
        print("AGENT: Investigating Boiler Abnormalities")
        print("="*60)
        self.log = []

        if not target_date:
            target_date = (date.today() - timedelta(days=1)).isoformat()
        dk = int(target_date.replace("-", ""))

        self._think("Retrieving boiler operating parameters for the date.")
        boiler_data = self._act("query_database", f"""
            SELECT b.boiler_no, b.shift_key,
                   AVG(b.boiler_efficiency_pct) as avg_eff,
                   AVG(b.steam_pressure_bar) as avg_pressure,
                   AVG(b.steam_temp_c) as avg_temp,
                   AVG(b.flue_gas_temp_c) as avg_flue,
                   AVG(b.o2_pct) as avg_o2,
                   SUM(b.steam_generated_mt) as total_steam,
                   SUM(b.fibre_consumed_mt + b.shell_consumed_mt) as total_fuel
            FROM fact_boiler b
            WHERE b.date_key = {dk}
            GROUP BY b.boiler_no, b.shift_key
            ORDER BY b.boiler_no, b.shift_key
        """)

        self._think("Checking steam consumption vs production — is steam demand/supply balanced?")
        steam_balance = self._act("query_database", f"""
            SELECT p.ffb_processed_mt,
                   p.steam_consumed_mt * 1000 / p.ffb_processed_mt as steam_per_ton_ffb,
                   p.boiler_efficiency_pct,
                   p.power_generated_kwh,
                   p.power_consumed_kwh
            FROM fact_production_daily p
            WHERE p.date_key = {dk}
        """)

        self._think("Searching SOP for boiler efficiency troubleshooting guidance.")
        sop_guidance = self._act("search_sop", "boiler efficiency flue gas temperature excess oxygen soot")

        self._think("Checking if anomaly detector flags the boiler parameters.")
        anomaly_result = self._act("detect_anomalies", dk)

        report_content = f"""
INVESTIGATION: BOILER ABNORMALITY ANALYSIS
Date Under Review: {target_date}

1. BOILER OPERATING PARAMETERS
{boiler_data}

2. STEAM BALANCE
{steam_balance}

3. ANOMALY DETECTION
{anomaly_result}

4. SOP GUIDANCE
{sop_guidance[:600]}

============================================================
AGENT DIAGNOSTIC CHECKLIST:
[ ] Flue gas temp > 260°C → Soot on tubes → SCHEDULE TUBE CLEANING
[ ] O2 > 10%             → Air infiltration → INSPECT SEALS & DAMPERS
[ ] O2 < 4%              → Incomplete combustion → INCREASE AIR FLOW
[ ] Efficiency < 72%     → Combined losses → FULL INSPECTION REQUIRED
[ ] Pressure fluctuating  → Fuel feed issue → CHECK CONVEYOR & FEEDER
[ ] Steam temp < 240°C   → Superheater fouling → BOILER MAINTENANCE
"""
        save_result = generate_report("boiler_investigation", report_content, target_date)
        print(f"\n  {save_result}")
        return report_content

    # ─── Report D: Daily Operational Report ──────────────────────────────────

    def generate_daily_report(self, report_date: str = None) -> str:
        """
        TEACHING: This is a reporting agent — it gathers all KPIs from the
        database and formats them into a management-ready daily brief.
        This replaces the manual Excel report that most mills still use.
        """
        print("\n" + "="*60)
        print("AGENT: Generating Daily Operational Report")
        print("="*60)
        self.log = []

        if not report_date:
            report_date = (date.today() - timedelta(days=1)).isoformat()
        dk = int(report_date.replace("-", ""))

        self._think("Gathering all daily KPIs.")
        daily_kpi = self._act("query_database", f"""
            SELECT p.ffb_received_mt, p.ffb_processed_mt,
                   p.cpo_produced_mt, p.pk_produced_mt,
                   p.oer_pct, p.ker_pct, p.ffa_pct,
                   p.dobi_value, p.moisture_impurities_pct,
                   p.boiler_efficiency_pct, p.total_steam_generated_mt,
                   p.power_generated_kwh, p.power_consumed_kwh,
                   p.total_downtime_hr, p.unplanned_downtime_hr,
                   p.avg_ffb_quality_score, p.ripe_pct
            FROM fact_production_daily p
            WHERE p.date_key = {dk}
        """)

        self._think("Getting financial summary for the day.")
        finance_kpi = self._act("query_database", f"""
            SELECT f.cpo_price_per_mt, f.pk_price_per_mt,
                   f.cpo_revenue, f.pk_revenue,
                   f.total_cost, f.gross_profit
            FROM fact_financial f
            WHERE f.date_key = {dk}
        """)

        self._think("Checking for any maintenance events or breakdowns.")
        maint_summary = self._act("query_database", f"""
            SELECT t.type_name, COUNT(*) as events,
                   SUM(m.downtime_hr) as total_downtime
            FROM fact_maintenance m
            JOIN dim_maintenance_type t ON m.maint_type_key = t.maint_type_key
            WHERE m.date_key = {dk}
            GROUP BY t.type_name
        """)

        self._think("Getting FFB intake summary by estate.")
        estate_summary = self._act("query_database", f"""
            SELECT e.estate_name,
                   COUNT(*) as lorries,
                   SUM(i.gross_weight_mt - i.tare_weight_mt) as nett_ffb,
                   AVG(i.ripe_pct) as avg_ripe_pct,
                   AVG(i.ffb_quality_score) as avg_quality
            FROM fact_ffb_intake i
            JOIN dim_estate e ON i.estate_key = e.estate_key
            WHERE i.date_key = {dk}
            GROUP BY e.estate_name
            ORDER BY nett_ffb DESC
        """)

        self._think("Running tomorrow's OER forecast.")
        oer_forecast = self._act("get_oer_prediction", {
            "day_of_week": 1, "month_number": 6,
        })

        report_content = f"""
DAILY OPERATIONAL REPORT
Date: {report_date}

─────────────────────────────────────────────────────────
A. PRODUCTION SUMMARY
─────────────────────────────────────────────────────────
{daily_kpi}

─────────────────────────────────────────────────────────
B. FINANCIAL SUMMARY
─────────────────────────────────────────────────────────
{finance_kpi}

─────────────────────────────────────────────────────────
C. FFB INTAKE BY ESTATE
─────────────────────────────────────────────────────────
{estate_summary}

─────────────────────────────────────────────────────────
D. MAINTENANCE & DOWNTIME
─────────────────────────────────────────────────────────
{maint_summary}

─────────────────────────────────────────────────────────
E. TOMORROW'S OER FORECAST
─────────────────────────────────────────────────────────
{oer_forecast}

─────────────────────────────────────────────────────────
F. KPI TARGET COMPLIANCE
─────────────────────────────────────────────────────────
 OER Target    : ≥ 20.0%    | Status: [See OER row above]
 KER Target    : ≥ 4.5%     | Status: [See KER row above]
 FFA Target    : < 5.0%     | Status: [See FFA row above]
 Boiler Effic. : ≥ 75%      | Status: [See boiler row above]
 Unplanned DT  : < 2 hr/day | Status: [See maintenance above]
─────────────────────────────────────────────────────────
Report generated by Agentic AI Assistant
Actions taken: {len(self.log)}
"""
        save_result = generate_report("daily_operations", report_content, report_date)
        print(f"\n  {save_result}")
        return report_content

# =============================================================================
# ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Palm Oil Mill Agentic AI Assistant")
    print("=" * 60)

    agent = PalmMillAgent()

    # Use a date that exists in our generated data
    test_date = "2024-06-15"

    print("\nSelect investigation to run:")
    print("  1. Low OER Investigation")
    print("  2. Low Production Investigation")
    print("  3. Boiler Abnormality Investigation")
    print("  4. Daily Operational Report")
    print("  5. Run All")

    choice = input("\nEnter choice (1-5) [default=5]: ").strip() or "5"

    if choice in ("1", "5"):
        agent.investigate_low_oer(test_date)

    if choice in ("2", "5"):
        agent.investigate_low_production(test_date)

    if choice in ("3", "5"):
        agent.investigate_boiler(test_date)

    if choice in ("4", "5"):
        agent.generate_daily_report(test_date)

    print(f"\nAll reports saved to: {REPORT_DIR}")
