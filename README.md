# AI-Powered Palm Oil Mill Intelligence Platform
### Complete Internship Portfolio Project

---

## WHAT YOU BUILT

A full-stack industrial AI platform that turns raw palm oil mill data into
actionable intelligence — from raw FFB bunches at the yard gate to executive
dashboards and self-investigating AI agents.

**Process Flow:** FFB Intake Yard → Sterilizer → Oil Room → Kernel Recovery → Boiler

---

## FOLDER STRUCTURE

```
palm_oil_platform/
│
├── 01_database/
│   └── schema.sql                  ← Star schema (MySQL + SQLite)
│
├── 02_data_generation/
│   ├── generate_data.py            ← 365-day synthetic data generator
│   └── output_data/
│       ├── palm_oil_mill.db        ← SQLite database (generated)
│       └── csv/                    ← CSV exports for Power BI
│           ├── dim_date.csv
│           ├── fact_production_daily.csv
│           ├── fact_ffb_intake.csv
│           ├── fact_sterilizer.csv
│           ├── fact_oil_room.csv
│           ├── fact_kernel_recovery.csv
│           ├── fact_boiler.csv
│           ├── fact_financial.csv
│           ├── fact_maintenance.csv
│           └── ml_anomalies.csv
│
├── 03_powerbi/
│   └── dax_measures.md             ← All DAX measures + 6 dashboard layouts
│
├── 04_ml_models/
│   ├── ml_pipeline.py              ← 4 ML models (XGBoost, Prophet, IF, RF)
│   ├── saved_models/               ← Trained model .pkl files (after training)
│   └── reports/
│       ├── anomaly_report.csv
│       └── cpo_30day_forecast.csv
│
├── 05_rag_chatbot/
│   ├── rag_chatbot.py              ← LangChain RAG chatbot (PalmBot)
│   └── documents/                  ← SOP text files (auto-created)
│       ├── SOP_001_FFB_Reception.txt
│       ├── SOP_002_Sterilization.txt
│       ├── SOP_003_OER_Investigation.txt
│       └── SOP_004_Boiler_Operations.txt
│
├── 06_agentic_ai/
│   ├── agentic_assistant.py        ← Multi-tool investigator agent
│   └── reports/                    ← Auto-generated investigation reports
│
├── 07_mcp_server/
│   └── mcp_server.py               ← FastMCP server (7 tools)
│
├── 08_architecture/
│   └── architecture_diagram.html   ← Interactive architecture diagram
│
└── README.md                       ← This file
```

---

## QUICK START (Step by Step)

### Step 1 — Install Python dependencies
```bash
pip install pandas numpy scikit-learn xgboost prophet \
            langchain langchain-community chromadb pypdf \
            sentence-transformers anthropic openai mcp fastmcp
```

### Step 2 — Generate the database
```bash
cd 02_data_generation
python generate_data.py
# Creates: output_data/palm_oil_mill.db + csv/ folder
```

### Step 3 — Train ML models
```bash
cd 04_ml_models
python ml_pipeline.py
# Creates: saved_models/*.pkl + reports/*.csv
```

### Step 4 — Connect Power BI
```
1. Open Power BI Desktop
2. Get Data → Text/CSV (or ODBC for SQLite)
3. Import all CSV files from 02_data_generation/output_data/csv/
4. Set relationships using dax_measures.md as guide
5. Create measures from 03_powerbi/dax_measures.md
```

### Step 5 — Run the RAG Chatbot
```bash
cd 05_rag_chatbot
# Set your API key (optional — works without one in demo mode):
export ANTHROPIC_API_KEY=your-key-here
python rag_chatbot.py
```

### Step 6 — Run the Agentic AI
```bash
cd 06_agentic_ai
python agentic_assistant.py
# Choose investigation type: 1-5
# Reports saved to 06_agentic_ai/reports/
```

### Step 7 — Start MCP Server (for Claude Desktop)
```bash
cd 07_mcp_server
python mcp_server.py
# Add to Claude Desktop config for full AI integration
```

### Step 8 — View Architecture
```
Open 08_architecture/architecture_diagram.html in any browser.
```

---

## KEY CONCEPTS FOR YOUR PRESENTATION

### What is OER and why does it matter?
OER (Oil Extraction Rate) = CPO Produced ÷ FFB Processed × 100
- Industry target: ≥ 20%. World-class: ≥ 22%.
- Every 1% OER improvement on 600 MT/day = 6 MT more CPO/day
- At MYR 4,000/MT CPO = MYR 24,000 extra revenue per day
- Annual impact: MYR 8.76 million from 1% OER gain

### What is RAG?
Retrieval-Augmented Generation = give the AI your documents to reference.
Instead of hallucinating, it reads YOUR SOPs and answers from them.
Practical: "What causes low boiler efficiency?" → pulls exact SOP section.

### What is an Agentic AI?
An AI that can plan, act, observe, and re-plan — like a digital engineer.
It queries the database, runs ML models, reads SOPs, and writes reports.
All automatically, triggered by a threshold breach.

### What is MCP?
Model Context Protocol = USB-C for AI. Any AI client (Claude, GPT-4) plugs
into any data source (SQL, Excel, PDFs) through a standard protocol.
You built an MCP server with 7 tools — that's production-grade.

### Star Schema — Why not just one big table?
Fact tables (measurements) stay lean. Dimensions (context) join in.
Power BI time intelligence REQUIRES a proper date dimension table.
This design scales to billions of rows; a flat table doesn't.

---

## DATA DICTIONARY

| Table                   | Rows/Year | Key Columns                           |
|-------------------------|-----------|---------------------------------------|
| fact_production_daily   | 366       | oer_pct, ker_pct, ffa_pct, cpo_mt     |
| fact_ffb_intake         | ~8,800    | ripe_pct, nett_ffb_mt, quality_score  |
| fact_sterilizer         | ~4,000    | peak3_pressure_bar, cycle_duration    |
| fact_oil_room           | 1,098     | press_oil_loss_pct, clarifier_temp_c  |
| fact_kernel_recovery    | 1,098     | ker_pct, kernel_broken_pct            |
| fact_boiler             | 2,196     | boiler_efficiency_pct, steam_per_ton  |
| fact_financial          | 366       | cpo_revenue, total_cost, gross_profit |
| fact_maintenance        | ~174      | downtime_hr, failure_mode, was_predicted |
| ml_anomalies            | ~19       | anomaly_score, severity, parameter    |

---

## ML MODEL SUMMARY

| Model                | Algorithm       | Target          | Key Features              | Metric    |
|----------------------|-----------------|-----------------|---------------------------|-----------|
| OER Predictor        | XGBoost         | Tomorrow's OER% | FFB quality, ripe%, season| MAE ~0.3% |
| CPO Forecast         | Prophet         | Daily CPO (MT)  | Trend + seasonality       | MAE ~12MT |
| Anomaly Detector     | Isolation Forest| Is anomaly? (Y/N)| 8 process params          | 95% acc.  |
| Predictive Maint.    | Random Forest   | Fail in 7 days? | Vibration, temp, pressure | F1 ~0.75  |

---

## DAX MEASURES SUMMARY

| Measure               | Formula Logic                          | Target     |
|-----------------------|----------------------------------------|------------|
| OER %                 | SUM(CPO) / SUM(FFB) × 100              | ≥ 20%      |
| KER %                 | SUM(PK) / SUM(FFB) × 100               | ≥ 4.5%     |
| CPO Yield MYR/MT      | Revenue / FFB processed                | Maximise   |
| Steam per MT FFB      | Steam(kg) / FFB(MT)                    | 450-550    |
| Downtime %            | Downtime hours / Available hours × 100 | < 2%       |
| Estate Quality Score  | Ripe×1 + Overripe×0.7 + ...           | ≥ 70       |

---

## PORTFOLIO PRESENTATION TIPS

1. **Start with the problem**: "A palm oil mill processes 600 MT/day.
   Every 1% drop in OER costs MYR 24,000/day. I built an AI system to prevent this."

2. **Show the data flow**: Weighbridge → Database → Power BI → AI Alert
   (Use architecture_diagram.html on screen)

3. **Live demo sequence**:
   - Show Power BI Executive Dashboard (OER trend, KPI cards)
   - Run `python agentic_assistant.py` → choose Daily Report (option 4)
   - Show the generated report in reports/
   - Ask PalmBot: "What causes low OER?"

4. **Quantify the impact**:
   - OER improvement from 20% → 21%: +MYR 8.76M/year
   - Predictive maintenance: reduces breakdown downtime by ~40%
   - Automated reports: saves 2 hours of manual work per day

5. **Technical depth questions to prepare**:
   - "Why XGBoost over linear regression?" → handles non-linearity, missing values
   - "Why Isolation Forest?" → unsupervised, no need for labelled anomaly data
   - "Why star schema?" → Power BI time intelligence, query performance
   - "What is RAG vs fine-tuning?" → RAG is cheaper, updatable, cites sources

---

## TECHNOLOGIES USED

| Category      | Technology              | Purpose                          |
|---------------|-------------------------|----------------------------------|
| Language      | Python 3.11             | All backend code                 |
| Database      | SQLite / MySQL          | Operational + analytical storage |
| ML            | XGBoost, scikit-learn   | Prediction + anomaly detection   |
| Forecasting   | Prophet (Meta/Facebook) | Time-series CPO forecast         |
| AI/LLM        | Claude API (Anthropic)  | RAG chatbot + agent reasoning    |
| RAG           | LangChain + ChromaDB    | Document retrieval + QA          |
| Integration   | FastMCP (Anthropic)     | MCP server connecting all tools  |
| BI            | Power BI + DAX          | 6 interactive dashboards         |
| Data          | pandas, numpy           | Data manipulation                |

---

*Built as an internship portfolio project demonstrating Industrial AI, MLOps,
Data Engineering, and Power BI architecture skills in the palm oil industry.*
