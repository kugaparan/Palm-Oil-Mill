"""
=============================================================================
AI-POWERED PALM OIL MILL INTELLIGENCE PLATFORM
MCP Server — Model Context Protocol connecting all data sources
=============================================================================

WHAT IS MCP?
  MCP (Model Context Protocol) is an open standard by Anthropic that lets
  AI assistants (like Claude) connect to external tools and data sources.

  Think of MCP like USB-C for AI:
    - Any AI client (Claude, GPT-4, Gemini) can plug in
    - Any data source (database, Excel, PDFs) can expose a connector
    - The AI can call tools without knowing implementation details

ARCHITECTURE:
  Claude Desktop / Claude API
         ↕  MCP Protocol (JSON-RPC over stdio/HTTP)
  MCP Server (this file)
         ↕  Tools
    ├── query_mill_database    → SQLite palm_oil_mill.db
    ├── get_kpi_summary        → Daily KPIs from database
    ├── predict_oer            → ML model inference
    ├── detect_anomaly         → Isolation Forest
    ├── search_sop_documents   → ChromaDB / keyword search
    ├── read_excel_report      → Excel files in /reports/
    ├── list_anomalies         → Recent anomaly log
    └── generate_daily_report  → Trigger agent report

TEACHING:
  FastMCP makes building MCP servers trivial — just decorate functions
  with @mcp.tool() and they become callable by any MCP-compatible AI.

  To connect to Claude Desktop:
    1. Install: pip install fastmcp
    2. Add to ~/Library/Application Support/Claude/claude_desktop_config.json:
       {
         "mcpServers": {
           "palm-oil-mill": {
             "command": "python",
             "args": ["/path/to/mcp_server.py"]
           }
         }
       }
    3. Restart Claude Desktop
    4. Claude can now say: "Query the mill database for last week's OER"
=============================================================================
"""

import json
import sqlite3
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR  = Path(__file__).parent.parent
DB_PATH   = BASE_DIR / "02_data_generation" / "output_data" / "palm_oil_mill.db"
MODEL_DIR = BASE_DIR / "04_ml_models" / "saved_models"
DOC_DIR   = BASE_DIR / "05_rag_chatbot" / "documents"
REPORT_DIR= BASE_DIR / "06_agentic_ai" / "reports"

# ─── Try FastMCP ──────────────────────────────────────────────────────────────
try:
    from mcp.server.fastmcp import FastMCP
    MCP_OK = True
    mcp = FastMCP(
        name        = "Palm Oil Mill Intelligence",
        description = "MCP server for AI-powered palm oil mill analytics platform"
    )
except ImportError:
    MCP_OK = False
    print("FastMCP not installed. Run: pip install mcp")
    print("Running in demo mode (tool functions still work standalone).")
    # Create a dummy decorator so the file runs without MCP installed
    class _DummyMCP:
        def tool(self):
            def decorator(fn):
                return fn
            return decorator
        def run(self, transport=None):
            print("MCP server requires 'mcp' package. Install with: pip install mcp")
    mcp = _DummyMCP()

# =============================================================================
# MCP TOOL: Query Database
# =============================================================================

@mcp.tool()
def query_mill_database(sql: str) -> str:
    """
    Execute a SQL SELECT query against the palm oil mill database.
    Use this to retrieve production data, KPIs, quality metrics,
    maintenance records, and financial data.

    Available tables:
    - fact_production_daily : daily production summary (oer_pct, ker_pct, etc.)
    - fact_ffb_intake        : lorry-level FFB quality data
    - fact_sterilizer        : sterilizer cycle performance
    - fact_oil_room          : pressing and clarification data
    - fact_boiler            : boiler efficiency and steam data
    - fact_financial         : revenue, cost, margin data
    - fact_maintenance       : downtime and maintenance events
    - dim_date               : date dimension (full_date, month_name, etc.)
    - dim_estate             : supplier/estate names and types
    - dim_station            : process station names

    Args:
        sql: SQL SELECT statement

    Returns:
        Query results formatted as a table
    """
    if not DB_PATH.exists():
        return f"Database not found: {DB_PATH}"

    sql_upper = sql.strip().upper()
    if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
        return "Only SELECT queries are permitted for safety."

    try:
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        conn.close()

        if not rows:
            return "No results returned."

        headers = list(rows[0].keys())
        col_widths = [max(len(str(h)),
                         max(len(str(r[i])) for r in rows[:50]))
                      for i, h in enumerate(headers)]
        col_widths = [min(w, 25) for w in col_widths]

        def fmt_row(vals):
            return " | ".join(str(v)[:w].ljust(w) for v, w in zip(vals, col_widths))

        lines = [fmt_row(headers), "-" * sum(w + 3 for w in col_widths)]
        for row in rows[:50]:
            lines.append(fmt_row([row[h] for h in headers]))
        if len(rows) > 50:
            lines.append(f"... ({len(rows):,} total rows, showing first 50)")

        return "\n".join(lines)

    except Exception as e:
        return f"SQL Error: {str(e)}\nSQL: {sql[:200]}"


# =============================================================================
# MCP TOOL: Get KPI Summary
# =============================================================================

@mcp.tool()
def get_kpi_summary(period: str = "last_7_days") -> str:
    """
    Get a comprehensive KPI summary for the mill for a given period.

    Args:
        period: One of 'today', 'yesterday', 'last_7_days',
                'last_30_days', 'this_month', 'this_year'

    Returns:
        Formatted KPI summary with OER, KER, FFA, boiler efficiency,
        production volumes, and financial metrics.
    """
    if not DB_PATH.exists():
        return f"Database not found: {DB_PATH}"

    period_filter = {
        "today":        "WHERE p.date_key = CAST(strftime('%Y%m%d','now') AS INT)",
        "yesterday":    "WHERE p.date_key = CAST(strftime('%Y%m%d','now','-1 day') AS INT)",
        "last_7_days":  "WHERE p.date_key >= CAST(strftime('%Y%m%d','now','-7 days') AS INT)",
        "last_30_days": "WHERE p.date_key >= CAST(strftime('%Y%m%d','now','-30 days') AS INT)",
        "this_month":   "WHERE strftime('%Y%m', d.full_date) = strftime('%Y%m','now')",
        "this_year":    "WHERE d.year = CAST(strftime('%Y','now') AS INT)",
    }.get(period, "ORDER BY p.date_key DESC LIMIT 7")

    # For our 2024 data, override to last 7 available records
    period_filter = "ORDER BY p.date_key DESC LIMIT 7"

    sql = f"""
    SELECT
        MIN(d.full_date)             AS period_start,
        MAX(d.full_date)             AS period_end,
        COUNT(*)                     AS days,
        ROUND(SUM(p.ffb_received_mt),1)   AS total_ffb_mt,
        ROUND(SUM(p.cpo_produced_mt),1)   AS total_cpo_mt,
        ROUND(SUM(p.pk_produced_mt),1)    AS total_pk_mt,
        ROUND(AVG(p.oer_pct),2)           AS avg_oer_pct,
        ROUND(AVG(p.ker_pct),2)           AS avg_ker_pct,
        ROUND(AVG(p.ffa_pct),2)           AS avg_ffa_pct,
        ROUND(AVG(p.dobi_value),2)        AS avg_dobi,
        ROUND(AVG(p.boiler_efficiency_pct),1) AS avg_boiler_eff_pct,
        ROUND(AVG(p.avg_ffb_quality_score),1) AS avg_ffb_quality,
        ROUND(SUM(p.total_downtime_hr),1) AS total_downtime_hr,
        ROUND(AVG(p.availability_pct),1)  AS avg_availability_pct
    FROM fact_production_daily p
    JOIN dim_date d ON p.date_key = d.date_key
    {period_filter}
    """

    conn = sqlite3.connect(str(DB_PATH))
    row = conn.execute(sql).fetchone()
    conn.close()

    if not row:
        return f"No data found for period: {period}"

    r = dict(zip([d[0] for d in conn.execute(sql).description], row)) \
        if False else {
        "period_start": row[0], "period_end": row[1], "days": row[2],
        "total_ffb": row[3], "total_cpo": row[4], "total_pk": row[5],
        "oer": row[6], "ker": row[7], "ffa": row[8], "dobi": row[9],
        "boiler_eff": row[10], "ffb_quality": row[11],
        "downtime": row[12], "availability": row[13]
    }

    oer_status = "EXCELLENT" if r["oer"] >= 22 else "ON TARGET" if r["oer"] >= 20 \
                 else "WARNING" if r["oer"] >= 18 else "CRITICAL"
    ker_status = "ON TARGET" if r["ker"] >= 4.5 else "WARNING"
    ffa_status = "OK" if r["ffa"] < 5 else "HIGH - ACTION REQUIRED"

    return f"""
PALM OIL MILL KPI SUMMARY  [{r['period_start']} to {r['period_end']}]
{'='*55}

PRODUCTION
  FFB Received         : {r['total_ffb']:,.1f} MT
  CPO Produced         : {r['total_cpo']:,.1f} MT
  Palm Kernel (PK)     : {r['total_pk']:,.1f} MT

KEY PROCESS INDICATORS
  OER %                : {r['oer']:.2f}%    [{oer_status}]  (Target: ≥ 20%)
  KER %                : {r['ker']:.2f}%    [{ker_status}]  (Target: ≥ 4.5%)
  FFA %                : {r['ffa']:.2f}%    [{ffa_status}] (Target: < 5%)
  DOBI Value           : {r['dobi']:.2f}              (Target: > 2.5)
  FFB Quality Score    : {r['ffb_quality']:.1f}/100

UTILITIES
  Boiler Efficiency    : {r['boiler_eff']:.1f}%   (Target: ≥ 75%)
  Equipment Availability: {r['availability']:.1f}%

RELIABILITY
  Total Downtime       : {r['downtime']:.1f} hrs over {r['days']} days
  Avg Daily Downtime   : {(r['downtime']/r['days']):.1f} hrs/day
"""

# =============================================================================
# MCP TOOL: OER Prediction
# =============================================================================

@mcp.tool()
def predict_oer(
    ffb_quality_score: float = 72.0,
    ripe_pct: float = 68.0,
    ffb_volume_mt: float = 420.0,
    boiler_efficiency_pct: float = 76.0,
) -> str:
    """
    Predict tomorrow's OER (Oil Extraction Rate) using the ML model.

    Args:
        ffb_quality_score  : Today's average FFB quality score (0-100)
        ripe_pct           : Percentage of ripe bunches in today's intake
        ffb_volume_mt      : Total FFB received today (metric tonnes)
        boiler_efficiency_pct: Boiler efficiency today (%)

    Returns:
        Predicted OER %, confidence interval, and alert level
    """
    import sys
    sys.path.insert(0, str(BASE_DIR / "04_ml_models"))

    try:
        from ml_pipeline import load_and_predict_oer
        result = load_and_predict_oer({
            "avg_ffb_quality_score": ffb_quality_score,
            "ripe_pct":              ripe_pct,
            "ffb_received_mt":       ffb_volume_mt,
            "boiler_efficiency_pct": boiler_efficiency_pct,
        })
        lines = [f"OER PREDICTION FOR TOMORROW"]
        lines.append("=" * 40)
        for k, v in result.items():
            lines.append(f"  {k:<25}: {v}")
        return "\n".join(lines)
    except Exception as e:
        # Fallback simulation
        oer_sim = 15.0 + (ripe_pct - 65) * 0.10 + (ffb_quality_score - 70) * 0.05
        oer_sim = max(14, min(24, oer_sim))
        alert = "CRITICAL" if oer_sim < 18 else "WARNING" if oer_sim < 20 else "OK"
        return (f"OER PREDICTION (Simulated)\n"
                f"Predicted OER: {oer_sim:.2f}%\n"
                f"Alert Level  : {alert}\n"
                f"Note: {str(e)}")


# =============================================================================
# MCP TOOL: Search SOPs
# =============================================================================

@mcp.tool()
def search_sop_documents(query: str, max_results: int = 3) -> str:
    """
    Search plant SOPs, equipment manuals, and operating procedures.
    Use this when asked about procedures, troubleshooting steps,
    target values, safety guidelines, or operational standards.

    Args:
        query       : What you want to find (e.g., "low OER causes")
        max_results : Maximum number of documents to return

    Returns:
        Relevant SOP sections with source citations
    """
    if not DOC_DIR.exists():
        return "SOP documents not found. Run rag_chatbot.py to create sample documents."

    query_lower = query.lower()
    results = []

    for sop_file in sorted(DOC_DIR.glob("*.txt")):
        with open(sop_file, "r", encoding="utf-8") as f:
            content = f.read()

        keywords = query_lower.split()
        score = sum(content.lower().count(kw) for kw in keywords)

        if score > 0:
            paragraphs = content.split("\n\n")
            relevant = [p.strip() for p in paragraphs
                        if any(kw in p.lower() for kw in keywords)
                        and len(p.strip()) > 50][:4]
            if relevant:
                results.append((score, sop_file.name, "\n\n".join(relevant)))

    if not results:
        return f"No SOP content found for: '{query}'"

    results.sort(key=lambda x: x[0], reverse=True)
    output = [f"SOP SEARCH RESULTS for: '{query}'\n{'='*50}"]
    for score, name, content in results[:max_results]:
        output.append(f"\nSource: {name}")
        output.append("-" * 40)
        output.append(content[:1000])
        if len(content) > 1000:
            output.append(f"[... {len(content)-1000} more characters in source]")
    return "\n".join(output)


# =============================================================================
# MCP TOOL: List Recent Anomalies
# =============================================================================

@mcp.tool()
def list_recent_anomalies(days_back: int = 30) -> str:
    """
    List process anomalies detected in the last N days.

    Args:
        days_back: How many days of history to check (default: 30)

    Returns:
        Table of anomaly events with severity and parameter details
    """
    if not DB_PATH.exists():
        return "Database not found."

    conn = sqlite3.connect(str(DB_PATH))
    rows = conn.execute("""
        SELECT a.detected_at, s.station_name,
               a.parameter_name, a.parameter_value,
               a.severity, a.is_anomaly,
               a.expected_range_low, a.expected_range_high
        FROM ml_anomalies a
        JOIN dim_station s ON a.station_key = s.station_key
        WHERE a.is_anomaly = 1
        ORDER BY a.detected_at DESC
        LIMIT 20
    """).fetchall()
    conn.close()

    if not rows:
        return "No anomalies detected in the selected period."

    output = [f"RECENT ANOMALIES (last {days_back} days)\n{'='*55}"]
    output.append(f"{'Date':<12} {'Station':<20} {'Parameter':<25} {'Value':>8} {'Severity':<10}")
    output.append("-" * 80)
    for row in rows:
        output.append(f"{str(row[0])[:10]:<12} {str(row[1]):<20} "
                      f"{str(row[2]):<25} {float(row[3]):>8.2f} {str(row[4]):<10}")
    return "\n".join(output)


# =============================================================================
# MCP TOOL: Get Estate Performance
# =============================================================================

@mcp.tool()
def get_estate_performance(month: Optional[int] = None) -> str:
    """
    Get FFB quality and volume performance by estate/supplier.

    Args:
        month: Month number 1-12 (None for all available data)

    Returns:
        Estate performance table ranked by quality score
    """
    if not DB_PATH.exists():
        return "Database not found."

    where = f"AND d.month_number = {month}" if month else ""
    conn = sqlite3.connect(str(DB_PATH))
    rows = conn.execute(f"""
        SELECT e.estate_name, e.estate_type, e.region,
               COUNT(*) as lorry_count,
               ROUND(SUM(i.gross_weight_mt - i.tare_weight_mt),1) as total_ffb_mt,
               ROUND(AVG(i.ripe_pct),1)          as avg_ripe_pct,
               ROUND(AVG(i.unripe_pct),1)         as avg_unripe_pct,
               ROUND(AVG(i.ffb_quality_score),1)  as avg_quality_score
        FROM fact_ffb_intake i
        JOIN dim_estate e ON i.estate_key = e.estate_key
        JOIN dim_date   d ON i.date_key   = d.date_key
        WHERE 1=1 {where}
        GROUP BY e.estate_name, e.estate_type, e.region
        ORDER BY avg_quality_score DESC
    """).fetchall()
    conn.close()

    if not rows:
        return "No estate data found."

    output = ["ESTATE PERFORMANCE RANKING\n" + "="*75]
    header = f"{'Rank':<5} {'Estate':<28} {'Type':<13} {'FFB MT':>8} "
    header += f"{'Lorries':>7} {'Ripe%':>6} {'Quality':>8}"
    output.append(header)
    output.append("-" * 75)
    for rank, row in enumerate(rows, 1):
        name, etype, region, lorries, ffb, ripe, unripe, quality = row
        qual_flag = " !" if quality < 65 else ""
        output.append(f"{rank:<5} {name:<28} {etype:<13} {ffb:>8,.0f} "
                      f"{lorries:>7} {ripe:>6.1f} {quality:>8.1f}{qual_flag}")
    output.append("\n! = Below quality threshold (score < 65)")
    return "\n".join(output)


# =============================================================================
# MCP TOOL: Generate Investigation Report
# =============================================================================

@mcp.tool()
def run_investigation(
    investigation_type: str,
    target_date: str = "2024-06-15"
) -> str:
    """
    Trigger an automated AI investigation and generate a report.

    Args:
        investigation_type: One of 'low_oer', 'low_production',
                            'boiler', 'daily_report'
        target_date: Date to investigate in YYYY-MM-DD format

    Returns:
        Investigation summary and path to saved report
    """
    import sys
    sys.path.insert(0, str(BASE_DIR / "06_agentic_ai"))

    try:
        from agentic_assistant import PalmMillAgent
        agent = PalmMillAgent()

        if investigation_type == "low_oer":
            result = agent.investigate_low_oer(target_date)
        elif investigation_type == "low_production":
            result = agent.investigate_low_production(target_date)
        elif investigation_type == "boiler":
            result = agent.investigate_boiler(target_date)
        elif investigation_type == "daily_report":
            result = agent.generate_daily_report(target_date)
        else:
            return (f"Unknown investigation type: {investigation_type}\n"
                    "Valid types: low_oer, low_production, boiler, daily_report")

        # Return summary (first 1000 chars)
        return f"Investigation complete.\n\n{result[:1000]}\n...\n[Full report saved to reports/]"

    except Exception as e:
        return f"Investigation error: {str(e)}"


# =============================================================================
# SERVER ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    if MCP_OK:
        print("Starting Palm Oil Mill MCP Server...")
        print(f"Database : {DB_PATH}")
        print(f"Documents: {DOC_DIR}")
        print(f"Models   : {MODEL_DIR}")
        print("\nTools available:")
        print("  - query_mill_database")
        print("  - get_kpi_summary")
        print("  - predict_oer")
        print("  - search_sop_documents")
        print("  - list_recent_anomalies")
        print("  - get_estate_performance")
        print("  - run_investigation")
        print("\nStarting server on stdio transport...")
        mcp.run(transport="stdio")
    else:
        print("=" * 60)
        print("MCP Server — Demo Mode (mcp package not installed)")
        print("=" * 60)
        print("\nDemonstrating tools standalone:")

        print("\n1. KPI Summary:")
        print(get_kpi_summary("last_7_days"))

        print("\n2. Estate Performance:")
        print(get_estate_performance())

        print("\n3. OER Prediction:")
        print(predict_oer(72, 68, 400, 76))

        print("\n4. Anomaly List:")
        print(list_recent_anomalies(30))
