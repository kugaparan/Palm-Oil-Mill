-- =============================================================================
-- AI-POWERED PALM OIL MILL INTELLIGENCE PLATFORM
-- SQL Schema: Star Schema for Power BI + Operational Tables
-- Author   : Platform Design (Senior Data Engineer)
-- Version  : 1.0
-- =============================================================================
-- TEACHING NOTE:
--   A "star schema" puts one big FACT table in the centre (the measurements)
--   and small DIMENSION tables around it (the context: who, what, when, where).
--   Power BI loves this layout because every join is a single hop.
-- =============================================================================

-- ─────────────────────────────────────────────────────────────────────────────
-- 0. DATABASE SETUP
-- ─────────────────────────────────────────────────────────────────────────────
CREATE DATABASE IF NOT EXISTS palm_oil_mill;
USE palm_oil_mill;

-- ─────────────────────────────────────────────────────────────────────────────
-- 1. DIMENSION TABLES  (the "spokes" of the star)
-- ─────────────────────────────────────────────────────────────────────────────

-- 1A. Date Dimension  ← every fact table FK points here
CREATE TABLE dim_date (
    date_key        INT           NOT NULL PRIMARY KEY,   -- surrogate key e.g. 20240101
    full_date       DATE          NOT NULL,
    day_of_week     TINYINT       NOT NULL,               -- 1=Mon … 7=Sun
    day_name        VARCHAR(10)   NOT NULL,
    week_number     TINYINT       NOT NULL,
    month_number    TINYINT       NOT NULL,
    month_name      VARCHAR(10)   NOT NULL,
    quarter         TINYINT       NOT NULL,               -- 1-4
    year            SMALLINT      NOT NULL,
    is_weekend      BOOLEAN       NOT NULL DEFAULT FALSE,
    is_public_holiday BOOLEAN     NOT NULL DEFAULT FALSE,
    fiscal_month    TINYINT       NOT NULL,
    fiscal_year     SMALLINT      NOT NULL,
    INDEX idx_full_date (full_date)
);

-- 1B. Shift Dimension
CREATE TABLE dim_shift (
    shift_key       TINYINT       NOT NULL PRIMARY KEY,
    shift_code      VARCHAR(5)    NOT NULL,
    shift_name      VARCHAR(20)   NOT NULL,
    start_time      TIME          NOT NULL,
    end_time        TIME          NOT NULL,
    hours           DECIMAL(4,2)  NOT NULL DEFAULT 8.00
);

-- 1C. Station/Department Dimension
CREATE TABLE dim_station (
    station_key     TINYINT       NOT NULL PRIMARY KEY,
    station_code    VARCHAR(10)   NOT NULL,
    station_name    VARCHAR(50)   NOT NULL,
    station_area    VARCHAR(30)   NOT NULL,
    capacity_tons_hr DECIMAL(6,2) NULL
);

-- 1D. Estate/Supplier Dimension
CREATE TABLE dim_estate (
    estate_key      SMALLINT      NOT NULL PRIMARY KEY AUTO_INCREMENT,
    estate_code     VARCHAR(10)   NOT NULL UNIQUE,
    estate_name     VARCHAR(60)   NOT NULL,
    location        VARCHAR(60)   NULL,
    region          VARCHAR(30)   NULL,
    estate_type     VARCHAR(20)   NOT NULL,   -- 'Own','Smallholder','Third-Party'
    distance_km     DECIMAL(6,1)  NULL,
    transport_mode  VARCHAR(20)   NULL
);

-- 1E. Product Dimension
CREATE TABLE dim_product (
    product_key     TINYINT       NOT NULL PRIMARY KEY,
    product_code    VARCHAR(10)   NOT NULL,
    product_name    VARCHAR(40)   NOT NULL,
    unit_of_measure VARCHAR(10)   NOT NULL,
    product_category VARCHAR(20)  NOT NULL
);

-- 1F. Maintenance Type Dimension
CREATE TABLE dim_maintenance_type (
    maint_type_key  TINYINT       NOT NULL PRIMARY KEY,
    type_code       VARCHAR(10)   NOT NULL,
    type_name       VARCHAR(30)   NOT NULL,
    urgency_level   TINYINT       NOT NULL
);

-- ─────────────────────────────────────────────────────────────────────────────
-- 2. FACT TABLES
-- ─────────────────────────────────────────────────────────────────────────────

-- 2A. FFB Intake (Yard)
-- TEACHING: Every lorry of Fresh Fruit Bunches is weighed & graded here.
--           OER starts here — low-quality FFB = low OER downstream.
CREATE TABLE fact_ffb_intake (
    intake_id           BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key            INT           NOT NULL,
    shift_key           TINYINT       NOT NULL,
    estate_key          SMALLINT      NOT NULL,
    gross_weight_mt     DECIMAL(10,3) NOT NULL,
    tare_weight_mt      DECIMAL(10,3) NOT NULL,
    nett_ffb_mt         DECIMAL(10,3) GENERATED ALWAYS AS
                          (gross_weight_mt - tare_weight_mt) STORED,
    unripe_pct          DECIMAL(5,2)  NOT NULL DEFAULT 0,
    underripe_pct       DECIMAL(5,2)  NOT NULL DEFAULT 0,
    ripe_pct            DECIMAL(5,2)  NOT NULL DEFAULT 0,
    overripe_pct        DECIMAL(5,2)  NOT NULL DEFAULT 0,
    empty_bunch_pct     DECIMAL(5,2)  NOT NULL DEFAULT 0,
    moisture_content_pct DECIMAL(5,2) NULL,
    bruising_score      TINYINT       NULL,
    lot_number          VARCHAR(20)   NULL,
    lorry_number        VARCHAR(15)   NULL,
    arrival_time        DATETIME      NOT NULL,
    processing_time     DATETIME      NULL,
    ffb_quality_score   DECIMAL(5,2)  NULL,   -- 0-100 composite score
    FOREIGN KEY (date_key)   REFERENCES dim_date(date_key),
    FOREIGN KEY (shift_key)  REFERENCES dim_shift(shift_key),
    FOREIGN KEY (estate_key) REFERENCES dim_estate(estate_key),
    INDEX idx_date   (date_key),
    INDEX idx_estate (estate_key)
);

-- 2B. Sterilizer
-- TEACHING: Bunches are cooked in autoclaves (3-peak steam cycle).
--           This deactivates the lipase enzyme (prevents FFA rise)
--           and loosens fruitlets for easy stripping.
CREATE TABLE fact_sterilizer (
    sterilizer_id       BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key            INT           NOT NULL,
    shift_key           TINYINT       NOT NULL,
    station_key         TINYINT       NOT NULL,
    sterilizer_no       TINYINT       NOT NULL,
    cycle_number        SMALLINT      NOT NULL,
    cycle_start         DATETIME      NOT NULL,
    cycle_end           DATETIME      NULL,
    cycle_duration_min  INT           GENERATED ALWAYS AS
                          (TIMESTAMPDIFF(MINUTE, cycle_start, cycle_end)) STORED,
    ffb_loaded_mt       DECIMAL(8,3)  NOT NULL,
    peak1_pressure_bar  DECIMAL(5,2)  NOT NULL,
    peak2_pressure_bar  DECIMAL(5,2)  NOT NULL,
    peak3_pressure_bar  DECIMAL(5,2)  NOT NULL,
    max_temp_c          DECIMAL(6,2)  NOT NULL,
    avg_temp_c          DECIMAL(6,2)  NOT NULL,
    steam_consumed_kg   DECIMAL(10,2) NOT NULL,
    steam_pressure_bar  DECIMAL(5,2)  NOT NULL,
    condensate_mt       DECIMAL(8,3)  NULL,
    cycle_result        VARCHAR(20)   NOT NULL DEFAULT 'Normal',
    operator_id         VARCHAR(10)   NULL,
    FOREIGN KEY (date_key)    REFERENCES dim_date(date_key),
    FOREIGN KEY (shift_key)   REFERENCES dim_shift(shift_key),
    FOREIGN KEY (station_key) REFERENCES dim_station(station_key),
    INDEX idx_date   (date_key),
    INDEX idx_vessel (sterilizer_no)
);

-- 2C. Oil Room (Pressing + Clarification + Purification)
-- TEACHING: Stripped fruit → screw presses → crude oil → clarifier → vacuum dryer.
--           OER = CPO_out / FFB_in × 100. Industry target ≥ 20%.
CREATE TABLE fact_oil_room (
    oil_room_id             BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key                INT           NOT NULL,
    shift_key               TINYINT       NOT NULL,
    station_key             TINYINT       NOT NULL,
    ffb_processed_mt        DECIMAL(10,3) NOT NULL,
    cpo_produced_mt         DECIMAL(10,3) NOT NULL,
    oer_pct                 DECIMAL(5,3)  GENERATED ALWAYS AS
                              (CASE WHEN ffb_processed_mt > 0
                               THEN (cpo_produced_mt / ffb_processed_mt) * 100
                               ELSE NULL END) STORED,
    ffa_pct                 DECIMAL(5,3)  NOT NULL,   -- target <5%
    moisture_impurities_pct DECIMAL(5,3)  NOT NULL,   -- target <0.25%
    dobi_value              DECIMAL(5,3)  NULL,        -- target >2.5
    iodine_value            DECIMAL(5,3)  NULL,
    press_oil_loss_pct      DECIMAL(5,3)  NOT NULL,
    fibre_moisture_pct      DECIMAL(5,3)  NOT NULL,
    fibre_oil_content_pct   DECIMAL(5,3)  NOT NULL,
    sludge_oil_loss_pct     DECIMAL(5,3)  NOT NULL,
    clarifier_temp_c        DECIMAL(6,2)  NOT NULL,
    dilution_water_m3       DECIMAL(8,3)  NOT NULL,
    FOREIGN KEY (date_key)    REFERENCES dim_date(date_key),
    FOREIGN KEY (shift_key)   REFERENCES dim_shift(shift_key),
    FOREIGN KEY (station_key) REFERENCES dim_station(station_key),
    INDEX idx_date (date_key)
);

-- 2D. Kernel Recovery
-- TEACHING: Nut/fibre cake → depericarper → cracker → LTDS → kernels.
--           KER = PK_out / FFB_in × 100. Target ≥ 4.5%.
CREATE TABLE fact_kernel_recovery (
    kernel_id               BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key                INT           NOT NULL,
    shift_key               TINYINT       NOT NULL,
    station_key             TINYINT       NOT NULL,
    ffb_processed_mt        DECIMAL(10,3) NOT NULL,
    nut_produced_mt         DECIMAL(10,3) NOT NULL,
    pk_produced_mt          DECIMAL(10,3) NOT NULL,
    ker_pct                 DECIMAL(5,3)  GENERATED ALWAYS AS
                              (CASE WHEN ffb_processed_mt > 0
                               THEN (pk_produced_mt / ffb_processed_mt) * 100
                               ELSE NULL END) STORED,
    kernel_moisture_pct     DECIMAL(5,3)  NOT NULL,   -- target <7%
    kernel_broken_pct       DECIMAL(5,3)  NOT NULL,   -- target <15%
    kernel_dirt_pct         DECIMAL(5,3)  NOT NULL,
    shell_produced_mt       DECIMAL(10,3) NOT NULL,   -- boiler fuel
    efb_produced_mt         DECIMAL(10,3) NOT NULL,
    nut_cracking_efficiency_pct DECIMAL(5,3) NOT NULL,
    ltds_efficiency_pct        DECIMAL(5,3) NOT NULL,
    FOREIGN KEY (date_key)    REFERENCES dim_date(date_key),
    FOREIGN KEY (shift_key)   REFERENCES dim_shift(shift_key),
    FOREIGN KEY (station_key) REFERENCES dim_station(station_key),
    INDEX idx_date (date_key)
);

-- 2E. Boiler / Utilities
-- TEACHING: Palm fibre + shell are burned → steam → back-pressure turbine → electricity.
--           Steam efficiency target: 450-550 kg steam / MT FFB processed.
--           Boiler efficiency target: >75%.
CREATE TABLE fact_boiler (
    boiler_id               BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key                INT           NOT NULL,
    shift_key               TINYINT       NOT NULL,
    station_key             TINYINT       NOT NULL,
    boiler_no               TINYINT       NOT NULL,
    fibre_consumed_mt       DECIMAL(8,3)  NOT NULL,
    shell_consumed_mt       DECIMAL(8,3)  NOT NULL,
    total_fuel_mt           DECIMAL(8,3)  GENERATED ALWAYS AS
                              (fibre_consumed_mt + shell_consumed_mt) STORED,
    steam_generated_mt      DECIMAL(10,3) NOT NULL,
    steam_pressure_bar      DECIMAL(6,2)  NOT NULL,   -- target 20-30 bar
    steam_temp_c            DECIMAL(6,2)  NOT NULL,   -- target 250-300°C
    steam_flow_rate_kg_hr   DECIMAL(10,2) NOT NULL,
    boiler_efficiency_pct   DECIMAL(5,2)  NOT NULL,   -- target >75%
    steam_per_ton_ffb       DECIMAL(8,3)  NOT NULL,   -- kg/MT FFB
    water_feed_m3           DECIMAL(8,3)  NOT NULL,
    water_temp_c            DECIMAL(6,2)  NOT NULL,
    blowdown_m3             DECIMAL(6,3)  NOT NULL,
    power_generated_kwh     DECIMAL(10,2) NOT NULL,
    power_consumed_kwh      DECIMAL(10,2) NOT NULL,
    power_export_kwh        DECIMAL(10,2) GENERATED ALWAYS AS
                              (power_generated_kwh - power_consumed_kwh) STORED,
    flue_gas_temp_c         DECIMAL(6,2)  NOT NULL,   -- target <250°C
    o2_pct                  DECIMAL(5,2)  NOT NULL,   -- target 5-8%
    co2_pct                 DECIMAL(5,2)  NOT NULL,
    FOREIGN KEY (date_key)    REFERENCES dim_date(date_key),
    FOREIGN KEY (shift_key)   REFERENCES dim_shift(shift_key),
    FOREIGN KEY (station_key) REFERENCES dim_station(station_key),
    INDEX idx_date   (date_key),
    INDEX idx_boiler (boiler_no)
);

-- 2F. Daily Production Summary (main Power BI table)
CREATE TABLE fact_production_daily (
    prod_daily_id       BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key            INT           NOT NULL UNIQUE,
    ffb_received_mt     DECIMAL(12,3) NOT NULL,
    ffb_processed_mt    DECIMAL(12,3) NOT NULL,
    mill_utilisation_pct DECIMAL(5,2) NOT NULL,
    cpo_produced_mt     DECIMAL(12,3) NOT NULL,
    pk_produced_mt      DECIMAL(12,3) NOT NULL,
    pko_produced_mt     DECIMAL(12,3) NOT NULL,
    oer_pct             DECIMAL(5,3)  NOT NULL,
    ker_pct             DECIMAL(5,3)  NOT NULL,
    ffa_pct             DECIMAL(5,3)  NOT NULL,
    moisture_impurities_pct DECIMAL(5,3) NOT NULL,
    dobi_value          DECIMAL(5,3)  NULL,
    total_cycles        SMALLINT      NOT NULL,
    avg_cycle_time_min  DECIMAL(6,2)  NOT NULL,
    steam_consumed_mt   DECIMAL(10,3) NOT NULL,
    total_steam_generated_mt DECIMAL(10,3) NOT NULL,
    boiler_efficiency_pct DECIMAL(5,2) NOT NULL,
    power_generated_kwh   DECIMAL(12,2) NOT NULL,
    power_consumed_kwh    DECIMAL(12,2) NOT NULL,
    avg_ffb_quality_score DECIMAL(5,2) NOT NULL,
    ripe_pct              DECIMAL(5,2) NOT NULL,
    total_downtime_hr     DECIMAL(6,2) NOT NULL DEFAULT 0,
    planned_downtime_hr   DECIMAL(6,2) NOT NULL DEFAULT 0,
    unplanned_downtime_hr DECIMAL(6,2) NOT NULL DEFAULT 0,
    operating_hours       DECIMAL(6,2) NOT NULL,
    availability_pct      DECIMAL(5,2) GENERATED ALWAYS AS
                            (CASE WHEN (operating_hours + total_downtime_hr) > 0
                             THEN (operating_hours / (operating_hours + total_downtime_hr)) * 100
                             ELSE NULL END) STORED,
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    INDEX idx_date (date_key)
);

-- 2G. Financial
CREATE TABLE fact_financial (
    finance_id          BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key            INT           NOT NULL UNIQUE,
    cpo_price_per_mt    DECIMAL(10,2) NOT NULL,
    pk_price_per_mt     DECIMAL(10,2) NOT NULL,
    cpo_revenue         DECIMAL(15,2) NOT NULL,
    pk_revenue          DECIMAL(15,2) NOT NULL,
    total_revenue       DECIMAL(15,2) GENERATED ALWAYS AS (cpo_revenue + pk_revenue) STORED,
    ffb_purchase_cost   DECIMAL(15,2) NOT NULL,
    chemical_cost       DECIMAL(12,2) NOT NULL,
    labour_cost         DECIMAL(12,2) NOT NULL,
    fuel_cost           DECIMAL(12,2) NOT NULL,
    maintenance_cost    DECIMAL(12,2) NOT NULL,
    transport_cost      DECIMAL(12,2) NOT NULL,
    overhead_cost       DECIMAL(12,2) NOT NULL,
    total_cost          DECIMAL(15,2) NOT NULL,
    gross_profit        DECIMAL(15,2) GENERATED ALWAYS AS (total_revenue - total_cost) STORED,
    cost_per_mt_ffb     DECIMAL(10,2) NOT NULL,
    cost_per_mt_cpo     DECIMAL(10,2) NOT NULL,
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    INDEX idx_date (date_key)
);

-- 2H. Maintenance & Downtime
CREATE TABLE fact_maintenance (
    maintenance_id      BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key            INT           NOT NULL,
    shift_key           TINYINT       NOT NULL,
    station_key         TINYINT       NOT NULL,
    maint_type_key      TINYINT       NOT NULL,
    equipment_code      VARCHAR(20)   NOT NULL,
    equipment_name      VARCHAR(60)   NOT NULL,
    failure_mode        VARCHAR(80)   NULL,
    work_order          VARCHAR(20)   NULL,
    start_datetime      DATETIME      NOT NULL,
    end_datetime        DATETIME      NULL,
    downtime_hr         DECIMAL(6,2)  GENERATED ALWAYS AS
                          (CASE WHEN end_datetime IS NOT NULL
                           THEN TIMESTAMPDIFF(MINUTE, start_datetime, end_datetime) / 60.0
                           ELSE NULL END) STORED,
    labour_hours        DECIMAL(6,2)  NULL,
    parts_cost          DECIMAL(10,2) NULL,
    labour_cost         DECIMAL(10,2) NULL,
    total_maint_cost    DECIMAL(10,2) NULL,
    vibration_before    DECIMAL(8,4)  NULL,   -- mm/s RMS (predictive signal)
    temperature_before  DECIMAL(6,2)  NULL,
    oil_pressure_before DECIMAL(6,2)  NULL,
    was_predicted       BOOLEAN       NOT NULL DEFAULT FALSE,
    prediction_days_ahead TINYINT     NULL,
    technician_id       VARCHAR(10)   NULL,
    notes               TEXT          NULL,
    FOREIGN KEY (date_key)       REFERENCES dim_date(date_key),
    FOREIGN KEY (shift_key)      REFERENCES dim_shift(shift_key),
    FOREIGN KEY (station_key)    REFERENCES dim_station(station_key),
    FOREIGN KEY (maint_type_key) REFERENCES dim_maintenance_type(maint_type_key),
    INDEX idx_date      (date_key),
    INDEX idx_equipment (equipment_code)
);

-- ─────────────────────────────────────────────────────────────────────────────
-- 3. ML / AI SUPPORT TABLES
-- ─────────────────────────────────────────────────────────────────────────────

CREATE TABLE ml_predictions (
    pred_id             BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    prediction_date     DATETIME      NOT NULL,
    model_name          VARCHAR(50)   NOT NULL,
    model_version       VARCHAR(20)   NOT NULL,
    target_date_key     INT           NOT NULL,
    target_variable     VARCHAR(30)   NOT NULL,
    predicted_value     DECIMAL(15,6) NOT NULL,
    actual_value        DECIMAL(15,6) NULL,
    lower_bound         DECIMAL(15,6) NULL,
    upper_bound         DECIMAL(15,6) NULL,
    confidence_pct      DECIMAL(5,2)  NULL,
    mae                 DECIMAL(15,6) NULL,
    input_features      JSON          NULL,
    INDEX idx_model_date (model_name, target_date_key)
);

CREATE TABLE ml_anomalies (
    anomaly_id          BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    detected_at         DATETIME      NOT NULL,
    date_key            INT           NOT NULL,
    station_key         TINYINT       NOT NULL,
    parameter_name      VARCHAR(40)   NOT NULL,
    parameter_value     DECIMAL(15,6) NOT NULL,
    anomaly_score       DECIMAL(8,6)  NOT NULL,
    is_anomaly          BOOLEAN       NOT NULL,
    severity            VARCHAR(10)   NOT NULL,
    expected_range_low  DECIMAL(15,6) NULL,
    expected_range_high DECIMAL(15,6) NULL,
    acknowledged        BOOLEAN       NOT NULL DEFAULT FALSE,
    acknowledged_by     VARCHAR(20)   NULL,
    root_cause          VARCHAR(200)  NULL,
    FOREIGN KEY (date_key)    REFERENCES dim_date(date_key),
    FOREIGN KEY (station_key) REFERENCES dim_station(station_key)
);

CREATE TABLE agent_investigations (
    investigation_id    BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    triggered_at        DATETIME      NOT NULL,
    agent_name          VARCHAR(50)   NOT NULL,
    trigger_reason      VARCHAR(200)  NOT NULL,
    date_key            INT           NOT NULL,
    steps_taken         JSON          NULL,
    findings            TEXT          NULL,
    recommendations     TEXT          NULL,
    report_path         VARCHAR(300)  NULL,
    severity            VARCHAR(10)   NOT NULL DEFAULT 'Medium',
    resolved            BOOLEAN       NOT NULL DEFAULT FALSE,
    INDEX idx_date (date_key)
);

-- ─────────────────────────────────────────────────────────────────────────────
-- 4. SEED DATA
-- ─────────────────────────────────────────────────────────────────────────────

INSERT INTO dim_shift VALUES
  (1,'A','Morning','06:00:00','14:00:00',8.00),
  (2,'B','Evening','14:00:00','22:00:00',8.00),
  (3,'C','Night',  '22:00:00','06:00:00',8.00);

INSERT INTO dim_station VALUES
  (1, 'YARD',  'FFB Intake Yard',       'Intake',    60.00),
  (2, 'STER1', 'Sterilizer No.1',       'Processing',45.00),
  (3, 'STER2', 'Sterilizer No.2',       'Processing',45.00),
  (4, 'STER3', 'Sterilizer No.3',       'Processing',45.00),
  (5, 'STRIP', 'Stripping Station',     'Processing',60.00),
  (6, 'PRESS', 'Screw Press',           'Oil Room',  60.00),
  (7, 'CLAR',  'Clarification',         'Oil Room',  60.00),
  (8, 'KERN',  'Kernel Recovery',       'Processing',30.00),
  (9, 'BOIL1', 'Boiler No.1',           'Utilities', NULL),
  (10,'BOIL2', 'Boiler No.2',           'Utilities', NULL),
  (11,'TURB',  'Back-Pressure Turbine', 'Utilities', NULL),
  (12,'ETP',   'Effluent Treatment',    'Utilities', NULL);

INSERT INTO dim_product VALUES
  (1,'CPO',  'Crude Palm Oil',         'MT', 'Primary'),
  (2,'PK',   'Palm Kernel',            'MT', 'Primary'),
  (3,'PKO',  'Palm Kernel Oil',        'MT', 'Secondary'),
  (4,'PKC',  'Palm Kernel Cake',       'MT', 'Secondary'),
  (5,'FIBRE','Palm Fibre',             'MT', 'Byproduct'),
  (6,'SHELL','Palm Kernel Shell',      'MT', 'Byproduct'),
  (7,'EFB',  'Empty Fruit Bunches',    'MT', 'Byproduct'),
  (8,'EFFL', 'POME Effluent',          'M3', 'Byproduct');

INSERT INTO dim_maintenance_type VALUES
  (1,'PM', 'Preventive Maintenance',1),
  (2,'PDM','Predictive Maintenance',2),
  (3,'CM', 'Corrective Maintenance',3),
  (4,'BD', 'Breakdown Maintenance', 4),
  (5,'MOD','Modification Work',     2);

INSERT INTO dim_estate VALUES
  (DEFAULT,'EST001','Ladang Maju Jaya',    'Perak',  'North','Own',        45.0,'Truck'),
  (DEFAULT,'EST002','Ladang Sri Pinang',   'Perak',  'North','Own',        62.0,'Truck'),
  (DEFAULT,'EST003','Ladang Hijau Emas',   'Selangor','South','Own',       88.0,'Truck'),
  (DEFAULT,'EST004','Smallholder A Group', 'Perak',  'North','Smallholder',30.0,'Truck'),
  (DEFAULT,'EST005','Smallholder B Group', 'Selangor','South','Smallholder',55.0,'Truck'),
  (DEFAULT,'EST006','Third Party Supplier','Pahang',  'East','Third-Party',120.0,'Truck');

-- ─────────────────────────────────────────────────────────────────────────────
-- 5. ANALYTICAL VIEWS (Power BI imports these)
-- ─────────────────────────────────────────────────────────────────────────────

CREATE OR REPLACE VIEW vw_executive_kpi AS
SELECT
    d.full_date, d.month_name, d.quarter, d.year,
    p.ffb_received_mt, p.ffb_processed_mt,
    p.cpo_produced_mt, p.pk_produced_mt,
    p.oer_pct, p.ker_pct, p.ffa_pct,
    p.boiler_efficiency_pct,
    p.total_downtime_hr, p.availability_pct,
    p.avg_ffb_quality_score,
    f.total_revenue, f.total_cost, f.gross_profit, f.cost_per_mt_cpo
FROM fact_production_daily p
JOIN dim_date    d ON p.date_key = d.date_key
JOIN fact_financial f ON p.date_key = f.date_key;

CREATE OR REPLACE VIEW vw_oer_drivers AS
SELECT
    d.full_date, o.shift_key,
    o.ffb_processed_mt, o.cpo_produced_mt, o.oer_pct,
    o.ffa_pct, o.moisture_impurities_pct, o.dobi_value,
    o.press_oil_loss_pct, o.fibre_oil_content_pct,
    o.sludge_oil_loss_pct, o.clarifier_temp_c
FROM fact_oil_room o
JOIN dim_date d ON o.date_key = d.date_key;

CREATE OR REPLACE VIEW vw_estate_quality AS
SELECT
    e.estate_name, e.estate_type, e.region,
    d.month_name, d.year,
    SUM(i.nett_ffb_mt)       AS total_ffb_mt,
    AVG(i.ripe_pct)          AS avg_ripe_pct,
    AVG(i.unripe_pct)        AS avg_unripe_pct,
    AVG(i.overripe_pct)      AS avg_overripe_pct,
    AVG(i.ffb_quality_score) AS avg_quality_score,
    COUNT(*)                 AS lorry_count
FROM fact_ffb_intake i
JOIN dim_date   d ON i.date_key   = d.date_key
JOIN dim_estate e ON i.estate_key = e.estate_key
GROUP BY e.estate_name, e.estate_type, e.region, d.month_name, d.year;
