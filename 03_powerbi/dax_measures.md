# Power BI DAX Measures — Palm Oil Mill Intelligence Platform

## TEACHING OVERVIEW
DAX (Data Analysis Expressions) is Power BI's formula language.
Think of it as Excel formulas, but smarter — they understand relationships
between tables, filter contexts, and time intelligence automatically.

Every measure below is placed in a dedicated **Measures Table** (an empty
query loaded as a table called `_Measures`). This keeps your model clean.

---

## HOW TO CREATE A MEASURES TABLE IN POWER BI
1. Get Data → Blank Query
2. Name it `_Measures`
3. In Advanced Editor paste: `= #table({},{})`
4. Right-click the table → New Measure (for each DAX below)

---

## 1. THROUGHPUT & PRODUCTION MEASURES

```dax
-- ============================================================
-- Total FFB Received (MT)
-- TEACHING: SUMX iterates each row; SUM is faster for a single column.
-- ============================================================
Total FFB Received MT =
    SUM ( fact_production_daily[ffb_received_mt] )


-- Total FFB Processed (MT)
Total FFB Processed MT =
    SUM ( fact_production_daily[ffb_processed_mt] )


-- Total CPO Produced (MT)
Total CPO Produced MT =
    SUM ( fact_production_daily[cpo_produced_mt] )


-- Total Palm Kernel Produced (MT)
Total PK Produced MT =
    SUM ( fact_production_daily[pk_produced_mt] )


-- Mill Utilisation %
-- TEACHING: DIVIDE safely handles division by zero (returns 0 instead of error).
Mill Utilisation % =
    DIVIDE (
        SUM ( fact_production_daily[ffb_processed_mt] ),
        SUM ( fact_production_daily[ffb_received_mt] ),
        0
    ) * 100
```

---

## 2. OER — OIL EXTRACTION RATE
> **What it is:** The percentage of CPO you extract from every tonne of FFB.
> Industry benchmark: **≥ 20%**. World-class: **≥ 22%**.
> Formula: OER = (CPO Produced ÷ FFB Processed) × 100

```dax
-- OER % (period average, weighted by volume)
-- TEACHING: We use DIVIDE(SUM, SUM) not AVERAGE(oer_pct) because
--           we want volume-weighted average, not a simple average of daily rates.
OER % =
    DIVIDE (
        SUM ( fact_production_daily[cpo_produced_mt] ),
        SUM ( fact_production_daily[ffb_processed_mt] ),
        0
    ) * 100


-- OER vs Target (difference)
OER vs Target =
    [OER %] - 20.0   -- 20% is the KPI target


-- OER Status (for conditional formatting)
OER Status =
    SWITCH (
        TRUE (),
        [OER %] >= 22,   "Excellent",
        [OER %] >= 20,   "On Target",
        [OER %] >= 18,   "Below Target",
        "Critical"
    )


-- OER Rolling 7-Day Average (trend smoothing)
-- TEACHING: DATESINPERIOD creates a dynamic date range relative to the last date.
OER 7-Day Avg =
    CALCULATE (
        [OER %],
        DATESINPERIOD (
            dim_date[full_date],
            LASTDATE ( dim_date[full_date] ),
            -7,
            DAY
        )
    )


-- OER Month-over-Month Change
OER MoM Change =
    VAR CurrentOER = [OER %]
    VAR PrevMonthOER =
        CALCULATE (
            [OER %],
            DATEADD ( dim_date[full_date], -1, MONTH )
        )
    RETURN
        CurrentOER - PrevMonthOER


-- OER Year-to-Date
OER YTD =
    CALCULATE (
        [OER %],
        DATESYTD ( dim_date[full_date] )
    )
```

---

## 3. KER — KERNEL EXTRACTION RATE
> **What it is:** Palm Kernel output per tonne of FFB processed.
> Industry benchmark: **≥ 4.5%**. Formula: KER = (PK ÷ FFB) × 100

```dax
-- KER % (volume-weighted)
KER % =
    DIVIDE (
        SUM ( fact_production_daily[pk_produced_mt] ),
        SUM ( fact_production_daily[ffb_processed_mt] ),
        0
    ) * 100


-- KER Status
KER Status =
    SWITCH (
        TRUE (),
        [KER %] >= 5.0,  "Excellent",
        [KER %] >= 4.5,  "On Target",
        [KER %] >= 4.0,  "Below Target",
        "Critical"
    )


-- KER vs Target
KER vs Target =
    [KER %] - 4.5
```

---

## 4. CPO YIELD (Revenue-Weighted)
> **CPO Yield per MT FFB:** How much CPO revenue each tonne of FFB generates.
> Combines OER with market price — the true financial efficiency metric.

```dax
-- CPO Yield MYR per MT FFB
CPO Yield MYR per MT FFB =
    DIVIDE (
        SUMX (
            fact_financial,
            fact_financial[cpo_revenue]
        ),
        [Total FFB Processed MT],
        0
    )


-- CPO Revenue Total
CPO Revenue =
    SUM ( fact_financial[cpo_revenue] )


-- PK Revenue Total
PK Revenue =
    SUM ( fact_financial[pk_revenue] )


-- Total Mill Revenue
Total Revenue =
    SUM ( fact_financial[cpo_revenue] ) + SUM ( fact_financial[pk_revenue] )


-- Gross Profit
Gross Profit =
    [Total Revenue] - SUM ( fact_financial[total_cost] )


-- Gross Margin %
Gross Margin % =
    DIVIDE ( [Gross Profit], [Total Revenue], 0 ) * 100


-- Cost per MT CPO
Cost per MT CPO =
    DIVIDE (
        SUM ( fact_financial[total_cost] ),
        [Total CPO Produced MT],
        0
    )
```

---

## 5. STEAM EFFICIENCY
> **What it is:** How efficiently the boiler converts fuel into useful steam.
> Target: **≥ 75% boiler efficiency**, steam consumption **450–550 kg/MT FFB**.

```dax
-- Average Boiler Efficiency %
-- TEACHING: AVERAGEX gives a weighted average across rows.
Boiler Efficiency % =
    AVERAGEX (
        fact_production_daily,
        fact_production_daily[boiler_efficiency_pct]
    )


-- Steam Consumption kg per MT FFB
Steam per MT FFB =
    DIVIDE (
        SUM ( fact_production_daily[total_steam_generated_mt] ) * 1000,
        [Total FFB Processed MT],
        0
    )


-- Steam Efficiency Status
Steam Efficiency Status =
    SWITCH (
        TRUE (),
        [Steam per MT FFB] <= 450, "Excellent",
        [Steam per MT FFB] <= 520, "On Target",
        [Steam per MT FFB] <= 580, "Below Target",
        "Critical"
    )


-- Power Self-Sufficiency %
-- TEACHING: A palm mill should generate more power than it consumes (from fibre/shell).
Power Self-Sufficiency % =
    DIVIDE (
        SUM ( fact_production_daily[power_generated_kwh] ),
        SUM ( fact_production_daily[power_consumed_kwh] ),
        0
    ) * 100


-- Total Power Generated (kWh)
Total Power Generated kWh =
    SUM ( fact_production_daily[power_generated_kwh] )


-- Power Export (kWh)
Power Export kWh =
    [Total Power Generated kWh] - SUM ( fact_production_daily[power_consumed_kwh] )
```

---

## 6. DOWNTIME %
> **What it is:** Percentage of scheduled operating hours lost to breakdowns/maintenance.
> Target: **Unplanned downtime < 2%** of operating hours.
> Formula: Downtime% = (Total Downtime Hours ÷ Total Available Hours) × 100

```dax
-- Total Downtime Hours
Total Downtime Hours =
    SUM ( fact_production_daily[total_downtime_hr] )


-- Planned Downtime Hours
Planned Downtime Hours =
    SUM ( fact_production_daily[planned_downtime_hr] )


-- Unplanned Downtime Hours
Unplanned Downtime Hours =
    SUM ( fact_production_daily[unplanned_downtime_hr] )


-- Total Available Hours (scheduled operating hours)
-- TEACHING: COUNTROWS counts the number of selected days × 24 hours.
Total Available Hours =
    COUNTROWS ( DISTINCT ( fact_production_daily[date_key] ) ) * 24


-- Downtime % (Overall)
Downtime % =
    DIVIDE (
        [Total Downtime Hours],
        [Total Available Hours],
        0
    ) * 100


-- Unplanned Downtime % (the critical KPI)
Unplanned Downtime % =
    DIVIDE (
        [Unplanned Downtime Hours],
        [Total Available Hours],
        0
    ) * 100


-- Equipment Availability %
Availability % =
    AVERAGEX (
        fact_production_daily,
        fact_production_daily[availability_pct]
    )


-- Downtime Status
Downtime Status =
    SWITCH (
        TRUE (),
        [Unplanned Downtime %] <= 1,   "Excellent",
        [Unplanned Downtime %] <= 2,   "On Target",
        [Unplanned Downtime %] <= 4,   "Below Target",
        "Critical"
    )


-- Breakdown Count
Breakdown Count =
    CALCULATE (
        COUNTROWS ( fact_maintenance ),
        fact_maintenance[maint_type_key] = 4   -- 4 = Breakdown
    )


-- MTBF (Mean Time Between Failures) — hours
-- TEACHING: Total operating hours divided by number of breakdowns.
MTBF Hours =
    DIVIDE (
        SUM ( fact_production_daily[operating_hours] ),
        [Breakdown Count],
        0
    )


-- MTTR (Mean Time To Repair) — hours
MTTR Hours =
    CALCULATE (
        AVERAGEX (
            fact_maintenance,
            fact_maintenance[downtime_hr]
        ),
        fact_maintenance[maint_type_key] = 4
    )
```

---

## 7. ESTATE QUALITY SCORE
> **What it is:** A composite 0–100 score rating incoming FFB quality by estate.
> Drives both OER and FFA quality. Scored as:
> Score = Ripe×1.0 + Overripe×0.7 + Underripe×0.5 + Unripe×0.1

```dax
-- Average FFB Quality Score
FFB Quality Score =
    AVERAGEX (
        fact_production_daily,
        fact_production_daily[avg_ffb_quality_score]
    )


-- Quality Score by Estate (use in matrix or bar chart)
Estate Quality Score =
    AVERAGEX (
        fact_ffb_intake,
        fact_ffb_intake[ffb_quality_score]
    )


-- Ripe % Average
Avg Ripe % =
    AVERAGEX (
        fact_ffb_intake,
        fact_ffb_intake[ripe_pct]
    )


-- Unripe % Average (quality risk indicator)
Avg Unripe % =
    AVERAGEX (
        fact_ffb_intake,
        fact_ffb_intake[unripe_pct]
    )


-- Estate Ranking (1=best quality)
-- TEACHING: RANKX ranks estates by their quality score across all estates.
Estate Quality Rank =
    RANKX (
        ALL ( dim_estate[estate_name] ),
        [Estate Quality Score],
        ,
        DESC,
        DENSE
    )


-- FFB Quality Status
FFB Quality Status =
    SWITCH (
        TRUE (),
        [FFB Quality Score] >= 80, "Premium",
        [FFB Quality Score] >= 70, "Good",
        [FFB Quality Score] >= 60, "Average",
        "Poor"
    )


-- Total Lorry Count
Total Lorries =
    COUNTROWS ( fact_ffb_intake )


-- Average Nett FFB per Lorry
Avg FFB per Lorry MT =
    DIVIDE (
        SUMX ( fact_ffb_intake, fact_ffb_intake[gross_weight_mt] - fact_ffb_intake[tare_weight_mt] ),
        [Total Lorries],
        0
    )
```

---

## 8. CPO QUALITY MEASURES

```dax
-- Average FFA %  (target < 5%)
Avg FFA % =
    AVERAGEX ( fact_production_daily, fact_production_daily[ffa_pct] )


-- FFA Status
FFA Status =
    SWITCH (
        TRUE (),
        [Avg FFA %] < 3.5, "Premium",
        [Avg FFA %] < 5.0, "Standard",
        [Avg FFA %] < 7.0, "Below Grade",
        "Rejected"
    )


-- Average DOBI Value  (target > 2.5)
Avg DOBI =
    AVERAGEX ( fact_production_daily, fact_production_daily[dobi_value] )


-- Average Moisture & Impurities %  (target < 0.25%)
Avg M&I % =
    AVERAGEX ( fact_production_daily, fact_production_daily[moisture_impurities_pct] )
```

---

## 9. FINANCIAL MEASURES

```dax
-- Total Processing Cost
Total Processing Cost =
    SUM ( fact_financial[total_cost] )


-- FFB Purchase Cost
FFB Purchase Cost =
    SUM ( fact_financial[ffb_purchase_cost] )


-- Revenue per MT FFB (overall profitability index)
Revenue per MT FFB =
    DIVIDE ( [Total Revenue], [Total FFB Processed MT], 0 )


-- Cost Breakdown % — FFB
FFB Cost % of Total =
    DIVIDE ( [FFB Purchase Cost], [Total Processing Cost], 0 ) * 100


-- CPO Price (average)
Avg CPO Price per MT =
    AVERAGEX ( fact_financial, fact_financial[cpo_price_per_mt] )


-- Daily P&L
Daily PL =
    SUM ( fact_financial[cpo_revenue] )
    + SUM ( fact_financial[pk_revenue] )
    - SUM ( fact_financial[total_cost] )
```

---

## 10. TIME INTELLIGENCE HELPERS

```dax
-- Previous Month OER
OER Prev Month =
    CALCULATE (
        [OER %],
        PREVIOUSMONTH ( dim_date[full_date] )
    )


-- Previous Year OER
OER Prev Year =
    CALCULATE (
        [OER %],
        SAMEPERIODLASTYEAR ( dim_date[full_date] )
    )


-- YTD CPO Production
CPO YTD MT =
    CALCULATE (
        [Total CPO Produced MT],
        DATESYTD ( dim_date[full_date] )
    )


-- QTD Revenue
Revenue QTD =
    CALCULATE (
        [Total Revenue],
        DATESQTD ( dim_date[full_date] )
    )


-- Running Total CPO (cumulative sum)
CPO Running Total =
    CALCULATE (
        [Total CPO Produced MT],
        FILTER (
            ALL ( dim_date ),
            dim_date[full_date] <= MAX ( dim_date[full_date] )
        )
    )
```

---

# POWER BI DASHBOARD LAYOUT GUIDE

## Page 1 — Executive Dashboard
**Purpose:** CEO / GM daily overview. One-page summary of all critical KPIs.

**Layout (1280×720, 3-column grid):**

```
┌─────────────────────────────────────────────────────────────────┐
│  LOGO   │  Palm Oil Mill Intelligence Platform   │  Date Slicer │
├──────────┬──────────┬──────────┬──────────┬──────────┬──────────┤
│  KPI Card│  KPI Card│  KPI Card│  KPI Card│  KPI Card│  KPI Card│
│  OER %   │  KER %   │ CPO (MT) │  FFA %   │ Avail %  │ Revenue  │
│  21.4%   │  4.8%    │ 2,450 MT │  3.8%    │  96.2%   │ MYR 10M  │
├──────────┴──────────┴──────────┴──────────┴──────────┴──────────┤
│                                          │                        │
│  Line Chart: OER% & KER% Trend (12 mo)  │ Donut: Revenue Split  │
│  - OER line (primary axis)               │ (CPO 82% / PK 18%)    │
│  - KER line (secondary axis)             │                        │
│  - Target reference lines                │                        │
├──────────────────────────────────────────┼────────────────────────┤
│                                          │                        │
│  Clustered Bar: Monthly CPO Production   │ Gauge: Mill Utilisation│
│  vs. Target (600 MT/day × working days)  │ Current: 78%          │
│                                          │ Target:  85%           │
├──────────────────────────────────────────┴────────────────────────┤
│  Table: Top 5 issues this month (anomalies + downtime events)     │
└──────────────────────────────────────────────────────────────────┘
```

**Visuals to use:**
- KPI Cards: Use Card visual, conditional formatting (red/amber/green)
- OER Trend: Line & Clustered Column chart
- Revenue Donut: Donut chart
- Mill Utilisation: Gauge visual
- Issues Table: Table visual with conditional formatting

---

## Page 2 — Yard Analytics
**Purpose:** Yard supervisor. Monitor FFB quality by estate and supplier.

```
┌────────────────────────────────────────────────────────────────┐
│  Slicer: Estate Type  │  Slicer: Month  │  Slicer: Region      │
├───────────────────────┬────────────────────────────────────────┤
│  KPI: Total FFB (MT)  │  Stacked Bar: Ripeness Grade by Estate │
│  KPI: Avg Quality Sc. │  (Unripe/Underripe/Ripe/Overripe/Empty)│
│  KPI: Avg Ripe %      │                                        │
│  KPI: Lorry Count     │                                        │
├───────────────────────┴────────────────────────────────────────┤
│  Map/Bar: FFB Volume by Estate (horizontal bar chart)          │
│  Colour encoded by Estate Quality Score (red→green)            │
├──────────────────────────────────┬─────────────────────────────┤
│  Line: Daily FFB Intake Trend    │  Matrix: Estate × Month     │
│  with seasonal crop annotation   │  values = Avg Quality Score  │
│                                  │  conditional format: heatmap │
└──────────────────────────────────┴─────────────────────────────┘
```

---

## Page 3 — Sterilizer Analytics
**Purpose:** Process engineer. Monitor sterilization cycle performance.

```
┌────────────────────────────────────────────────────────────────┐
│  Slicer: Vessel (1/2/3)  │  Slicer: Shift  │  Slicer: Month   │
├─────────────────┬──────────────────────────────────────────────┤
│  KPI: Avg Cycle │  Column Chart: Daily Cycle Count by Vessel   │
│  Time (min)     │                                              │
│  KPI: Steam/MT  │                                              │
│  KPI: Abort Ct. │                                              │
├─────────────────┴──────────────────────────────────────────────┤
│  Scatter: Cycle Duration vs Steam Consumed  (coloured by result)│
│  - Normal cycles: blue dots                                     │
│  - Aborted/Overcooked: red dots                                 │
│  - Reference lines: target 90 min, target 280 kg steam/MT      │
├──────────────────────────────────┬─────────────────────────────┤
│  Line: Peak3 Pressure Trend       │  Box Plot / Violin:         │
│  target line at 2.80 bar          │  Cycle Duration Distribution│
└──────────────────────────────────┴─────────────────────────────┘
```

---

## Page 4 — Oil Room Analytics
**Purpose:** Extraction efficiency deep-dive. Find OER loss sources.

```
┌────────────────────────────────────────────────────────────────┐
│  Slicer: Shift  │  Slicer: Date Range  │  Slicer: OER Status  │
├───────────┬─────┴───────────────────────────────────────────── ┤
│  KPI: OER │  Waterfall Chart: OER Loss Breakdown               │
│  KPI: FFA │  Start: Theoretical Max OER (25%)                  │
│  KPI: DOBI│  - Press Oil Loss                                  │
│  KPI: M&I │  - Fibre Oil Loss                                  │
│           │  - Sludge Oil Loss                                 │
│           │  = Actual OER                                      │
├───────────┴────────────────────────────────────────────────────┤
│  Scatter: Clarifier Temp vs Sludge Loss (correlation insight)  │
├──────────────────────────────────┬─────────────────────────────┤
│  Line: OER vs FFA Trend (daily)  │  Bar: Shift-wise OER        │
│  dual axis                       │  A/B/C shift comparison     │
└──────────────────────────────────┴─────────────────────────────┘
```

---

## Page 5 — Boiler Analytics
**Purpose:** Utilities engineer. Monitor energy generation and efficiency.

```
┌────────────────────────────────────────────────────────────────┐
│  Slicer: Boiler No.  │  Slicer: Shift  │  Slicer: Month       │
├───────────┬────────────────────────────────────────────────────┤
│  KPI:     │  Area Chart: Steam Generated vs Steam Consumed     │
│  Boiler   │  (filled area = surplus steam available for process)│
│  Eff. %   │                                                    │
│  KPI:     ├────────────────────────────────────────────────────┤
│  Steam/MT │  Line: Boiler Efficiency % Trend with 75% target   │
│  KPI:     ├────────────────────────────────────────────────────┤
│  Power Ex.│  Clustered Bar: Power Generated vs Consumed         │
├───────────┴────────────────────────────────────────────────────┤
│  Scatter: Flue Gas Temp vs Boiler Efficiency (inverse relation)│
│  TEACHING: High flue gas temp = heat escaping up the chimney   │
└────────────────────────────────────────────────────────────────┘
```

---

## Page 6 — Financial Dashboard
**Purpose:** Finance manager. P&L, pricing, and cost driver analysis.

```
┌────────────────────────────────────────────────────────────────┐
│  Slicer: Month  │  Slicer: Quarter  │  KPI: Total Revenue      │
│                 │                   │  KPI: Gross Profit        │
│                 │                   │  KPI: Gross Margin %      │
├─────────────────────────────────────┬──────────────────────────┤
│  Column+Line: Monthly Revenue vs    │  Donut: Cost Breakdown    │
│  Processing Cost (combo chart)       │  FFB / Labour / Maint /  │
│                                     │  Chemicals / Transport    │
├─────────────────────────────────────┴──────────────────────────┤
│  Line: CPO Market Price Trend (MYR/MT) with 30-day moving avg  │
├──────────────────────────────────┬─────────────────────────────┤
│  Scatter: OER% vs Gross Profit   │  Waterfall: Monthly P&L     │
│  (shows ROI of OER improvement)  │  Bridge chart               │
└──────────────────────────────────┴─────────────────────────────┘
```

---

## POWER BI DATA MODEL RELATIONSHIPS

```
dim_date ──< fact_production_daily  (date_key)
dim_date ──< fact_ffb_intake        (date_key)
dim_date ──< fact_sterilizer        (date_key)
dim_date ──< fact_oil_room          (date_key)
dim_date ──< fact_kernel_recovery   (date_key)
dim_date ──< fact_boiler            (date_key)
dim_date ──< fact_financial         (date_key)
dim_date ──< fact_maintenance       (date_key)

dim_shift   ──< fact_ffb_intake     (shift_key)
dim_shift   ──< fact_sterilizer     (shift_key)
dim_shift   ──< fact_oil_room       (shift_key)
dim_shift   ──< fact_boiler         (shift_key)
dim_shift   ──< fact_maintenance    (shift_key)

dim_estate  ──< fact_ffb_intake     (estate_key)
dim_station ──< fact_sterilizer     (station_key)
dim_station ──< fact_oil_room       (station_key)
dim_station ──< fact_boiler         (station_key)
dim_station ──< fact_maintenance    (station_key)
```

**Relationship type:** All are **Many-to-One**, **Single direction** (dimension → fact).

---

## CONDITIONAL FORMATTING RULES

| KPI               | Green (Good)  | Amber (Warning) | Red (Critical) |
|-------------------|---------------|-----------------|----------------|
| OER %             | ≥ 20.0        | 18.0 – 19.9     | < 18.0         |
| KER %             | ≥ 4.5         | 4.0 – 4.4       | < 4.0          |
| FFA %             | < 3.5         | 3.5 – 5.0       | > 5.0          |
| DOBI              | > 2.5         | 2.0 – 2.5       | < 2.0          |
| Boiler Eff %      | ≥ 78          | 73 – 77         | < 73           |
| Unplanned DT %    | ≤ 1           | 1 – 2           | > 2            |
| FFB Quality Score | ≥ 80          | 65 – 79         | < 65           |
| Gross Margin %    | ≥ 25          | 15 – 24         | < 15           |
