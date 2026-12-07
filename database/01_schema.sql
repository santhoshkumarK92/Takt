-- =====================================================================
--  KERNEL · Plant Intelligence Core for KERN LIEBERS
--  01_schema.sql  —  run first on your Neon database
--  Postgres 15+ (Neon default). Safe to re-run: drops and recreates.
-- =====================================================================

DROP SCHEMA IF EXISTS kernel CASCADE;
CREATE SCHEMA kernel;
SET search_path TO kernel, public;

-- ---------------------------------------------------------------------
-- 1. Access: roles, demo users, audit
-- ---------------------------------------------------------------------
CREATE TABLE roles (
    code         TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    persona      TEXT NOT NULL,
    home_page    TEXT NOT NULL,
    pages        TEXT[] NOT NULL,          -- pages this role can open
    can_approve  BOOLEAN NOT NULL DEFAULT FALSE,
    accent       TEXT NOT NULL DEFAULT '#3080C3',
    sort_order   INT NOT NULL DEFAULT 0
);

CREATE TABLE app_users (
    id         SERIAL PRIMARY KEY,
    email      TEXT UNIQUE NOT NULL,
    full_name  TEXT NOT NULL,
    role_code  TEXT NOT NULL REFERENCES roles(code),
    plant      TEXT NOT NULL DEFAULT 'KERN LIEBERS India',
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE audit_log (
    id         BIGSERIAL PRIMARY KEY,
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_email TEXT,
    role_code  TEXT,
    action     TEXT NOT NULL,
    detail     JSONB
);

CREATE TABLE settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    label       TEXT NOT NULL,
    unit        TEXT,
    description TEXT,
    is_sample   BOOLEAN NOT NULL DEFAULT TRUE
);

-- ---------------------------------------------------------------------
-- 2. Plant master data (REAL — from Kern Liebers files)
-- ---------------------------------------------------------------------
CREATE TABLE shifts (
    code          TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    start_time    TIME NOT NULL,
    end_time      TIME NOT NULL,
    duration_min  INT  NOT NULL,
    slots         TEXT NOT NULL,
    is_production BOOLEAN NOT NULL DEFAULT TRUE   -- S1/S2/S3 = 24h production cover
);

CREATE TABLE machines (
    machine_no      TEXT PRIMARY KEY,
    machine_name    TEXT NOT NULL,
    division        TEXT,
    cost_center     TEXT,
    cost_center_no  INT,
    is_oee_critical BOOLEAN NOT NULL DEFAULT FALSE,
    machine_type    TEXT,          -- derived from name
    tonnage         INT,           -- derived from name, where present
    is_tracked      BOOLEAN NOT NULL DEFAULT FALSE,  -- appears in loss data
    oee_mode        TEXT NOT NULL DEFAULT 'none',    -- 'full' | 'batch' | 'none'
    hour_rate_inr   NUMERIC(10,2), -- SAMPLE assumption
    spm_is_sample   BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE loss_codes (
    id          SERIAL PRIMARY KEY,
    loss_code   TEXT NOT NULL,     -- as in master (e.g. 'A 01', 'A05.0')
    norm_code   TEXT NOT NULL,     -- spaces removed (e.g. 'A01')
    description TEXT NOT NULL,
    category    TEXT NOT NULL,     -- Availability | Performance | Planned | Quality
    cost_center TEXT NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (cost_center, loss_code, description)
);

-- ---------------------------------------------------------------------
-- 3. Parts & routing (REAL map + SPM; commercial fields are SAMPLE)
-- ---------------------------------------------------------------------
CREATE TABLE customers (
    code      TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    country   TEXT NOT NULL,
    segment   TEXT NOT NULL,
    is_sample BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE parts (
    part_no        TEXT PRIMARY KEY,
    part_desc      TEXT,
    cost_center    TEXT,
    customer_code  TEXT REFERENCES customers(code),   -- SAMPLE
    unit_price_inr NUMERIC(12,2),                     -- SAMPLE
    net_weight_kg  NUMERIC(10,4),                     -- SAMPLE
    is_active      BOOLEAN NOT NULL DEFAULT FALSE     -- part in the sample demand plan
);

CREATE TABLE machine_parts (
    machine_no  TEXT NOT NULL,
    part_no     TEXT NOT NULL REFERENCES parts(part_no),
    spm         NUMERIC(10,3) NOT NULL,   -- strokes (pieces) per minute; 0 = not provided
    cost_center TEXT,
    is_primary  BOOLEAN NOT NULL DEFAULT FALSE,  -- SAMPLE: primary machine in the plan
    is_sample   BOOLEAN NOT NULL DEFAULT FALSE,  -- TRUE only for 650T Mori / 300T Seyi mappings
    PRIMARY KEY (machine_no, part_no)
);

-- ---------------------------------------------------------------------
-- 4. Shop-floor transactions (REAL)
-- ---------------------------------------------------------------------
CREATE TABLE loss_events (
    id          BIGSERIAL PRIMARY KEY,
    cost_center TEXT,
    machine_no  TEXT NOT NULL,
    category    TEXT,
    loss_code   TEXT,          -- NULL in source = uncoded
    norm_code   TEXT,
    loss_desc   TEXT,
    loss_value  NUMERIC(12,2) NOT NULL DEFAULT 0,  -- minutes, or pieces for Quality
    unit        TEXT NOT NULL DEFAULT 'min',       -- 'min' | 'pcs'
    loss_ts     TIMESTAMP NOT NULL,
    prod_date   DATE NOT NULL,                     -- production day (S3 after midnight -> previous day)
    shift_code  TEXT REFERENCES shifts(code),
    part_no     TEXT,
    source      TEXT NOT NULL DEFAULT 'import',    -- import | voice | manual
    transcript  TEXT,
    logged_by   TEXT,
    raw_date    TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_loss_machine_date ON loss_events (machine_no, prod_date);
CREATE INDEX ix_loss_code ON loss_events (norm_code);

CREATE TABLE breakdowns (
    issue_id          TEXT PRIMARY KEY,
    machine_no        TEXT,
    machine_name      TEXT,
    division          TEXT,
    cost_center       TEXT,
    breakdown_type    TEXT,
    is_major          BOOLEAN,
    start_ts          TIMESTAMP,
    end_ts            TIMESTAMP,
    duration_min      INT,
    shift_code        TEXT,
    problem           TEXT,
    potential_cause   TEXT,
    corrective_action TEXT,
    preventive_action TEXT,
    status            TEXT,
    fault_family      TEXT       -- derived keyword cluster (hydraulic, electrical, ...)
);
CREATE INDEX ix_bd_machine ON breakdowns (machine_no, start_ts);

-- ---------------------------------------------------------------------
-- 5. SAMPLE production (derived from real losses + real SPM)
-- ---------------------------------------------------------------------
CREATE TABLE production_log (
    id               BIGSERIAL PRIMARY KEY,
    prod_date        DATE NOT NULL,
    shift_code       TEXT NOT NULL REFERENCES shifts(code),
    machine_no       TEXT NOT NULL REFERENCES machines(machine_no),
    part_no          TEXT REFERENCES parts(part_no),
    shift_min        INT NOT NULL,
    planned_loss_min NUMERIC(10,2) NOT NULL,
    avail_loss_min   NUMERIC(10,2) NOT NULL,
    perf_loss_min    NUMERIC(10,2) NOT NULL,
    run_min          NUMERIC(10,2) NOT NULL,
    spm              NUMERIC(10,3) NOT NULL,
    ideal_qty        INT NOT NULL,
    actual_qty       INT NOT NULL,
    scrap_qty        INT NOT NULL,
    good_qty         INT NOT NULL,
    loss_source      TEXT NOT NULL,   -- 'real' = losses from loss_events; 'sample' = shift not logged
    is_sample        BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (prod_date, shift_code, machine_no)
);

CREATE TABLE setup_records (
    id                BIGSERIAL PRIMARY KEY,
    machine_no        TEXT NOT NULL,
    part_no           TEXT,
    prod_date         DATE NOT NULL,
    shift_code        TEXT,
    operator          TEXT,
    setting_scrap_pcs INT NOT NULL,      -- REAL (Q03 pieces in that shift)
    setup_min         NUMERIC(10,2),     -- REAL where changeover loss exists
    params            JSONB,             -- SAMPLE setting parameters
    notes             TEXT,
    is_sample         BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE tools (
    tool_id               TEXT PRIMARY KEY,
    machine_no            TEXT NOT NULL,
    part_no               TEXT,
    tool_type             TEXT,
    nominal_life_strokes  INT,      -- SAMPLE regrind interval
    strokes_at_window_start INT,    -- SAMPLE carry-over before 1-Oct
    last_regrind_date     DATE,
    is_sample             BOOLEAN NOT NULL DEFAULT TRUE
);

-- ---------------------------------------------------------------------
-- 6. SAMPLE commercial & material data (SAP not accessible)
-- ---------------------------------------------------------------------
CREATE TABLE sales_history (
    id            BIGSERIAL PRIMARY KEY,
    month         DATE NOT NULL,       -- first day of month
    customer_code TEXT NOT NULL REFERENCES customers(code),
    part_no       TEXT NOT NULL REFERENCES parts(part_no),
    qty           INT NOT NULL,
    value_inr     NUMERIC(14,2) NOT NULL,
    is_sample     BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX ix_sales_part ON sales_history (part_no, month);

CREATE TABLE customer_schedules (
    id            BIGSERIAL PRIMARY KEY,
    month         DATE NOT NULL,
    customer_code TEXT NOT NULL REFERENCES customers(code),
    part_no       TEXT NOT NULL REFERENCES parts(part_no),
    qty           INT NOT NULL,
    firmness      TEXT NOT NULL,       -- firm | planned
    is_sample     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE suppliers (
    code          TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    country       TEXT NOT NULL,
    otif_pct      NUMERIC(5,2),
    avg_lead_days INT,
    is_sample     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE materials (
    material_code     TEXT PRIMARY KEY,     -- SAP-style code (sample)
    description       TEXT NOT NULL,
    grade             TEXT,
    thickness_mm      NUMERIC(6,2),
    width_mm          NUMERIC(7,2),
    form              TEXT,                 -- Strip coil | Wire coil | Bar
    origin_country    TEXT,
    supplier_code     TEXT REFERENCES suppliers(code),
    lead_time_days    INT,
    price_inr_per_kg  NUMERIC(10,2),
    safety_stock_kg   NUMERIC(12,2),
    uom               TEXT NOT NULL DEFAULT 'kg',
    is_sample         BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE part_materials (
    part_no         TEXT NOT NULL REFERENCES parts(part_no),
    material_code   TEXT NOT NULL REFERENCES materials(material_code),
    gross_kg_per_pc NUMERIC(10,5) NOT NULL,
    is_sample       BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (part_no, material_code)
);

CREATE TABLE material_stock (
    material_code TEXT PRIMARY KEY REFERENCES materials(material_code),
    plant         TEXT NOT NULL DEFAULT 'KL India',
    on_hand_kg    NUMERIC(14,2) NOT NULL,
    coils         INT,
    as_of         DATE NOT NULL,
    is_sample     BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE purchase_orders (
    po_no         TEXT PRIMARY KEY,
    material_code TEXT NOT NULL REFERENCES materials(material_code),
    supplier_code TEXT REFERENCES suppliers(code),
    qty_kg        NUMERIC(14,2) NOT NULL,
    order_date    DATE NOT NULL,
    eta_date      DATE NOT NULL,
    status        TEXT NOT NULL,     -- Open | In transit | Received
    is_sample     BOOLEAN NOT NULL DEFAULT TRUE
);

-- ---------------------------------------------------------------------
-- 7. AI decisions (written by the app)
-- ---------------------------------------------------------------------
CREATE TABLE council_decisions (
    id         BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    plan_date  DATE NOT NULL,
    action_key TEXT NOT NULL,
    action     JSONB NOT NULL,
    decision   TEXT NOT NULL,          -- approved | rejected
    decided_by TEXT,
    role_code  TEXT,
    comment    TEXT
);

-- ---------------------------------------------------------------------
-- 8. Convenience views (also used by "Ask KERNEL" text-to-SQL)
-- ---------------------------------------------------------------------
CREATE VIEW v_oee_shift AS
SELECT p.prod_date, p.shift_code, p.machine_no, m.machine_name, m.cost_center, p.part_no,
       p.shift_min, p.planned_loss_min, p.avail_loss_min, p.perf_loss_min, p.run_min,
       p.ideal_qty, p.actual_qty, p.scrap_qty, p.good_qty,
       ROUND(p.run_min / NULLIF(p.shift_min - p.planned_loss_min, 0), 4)            AS availability,
       ROUND(p.actual_qty::numeric / NULLIF(p.run_min * p.spm, 0), 4)              AS performance,
       ROUND(p.good_qty::numeric / NULLIF(p.actual_qty, 0), 4)                    AS quality,
       ROUND( (p.run_min / NULLIF(p.shift_min - p.planned_loss_min, 0))
            * (p.actual_qty::numeric / NULLIF(p.run_min * p.spm, 0))
            * (p.good_qty::numeric / NULLIF(p.actual_qty, 0)), 4)                  AS oee
FROM production_log p JOIN machines m USING (machine_no);

CREATE VIEW v_losses AS
SELECT l.id, l.prod_date, l.shift_code, l.machine_no, m.machine_name, l.cost_center,
       l.category, l.norm_code AS loss_code, COALESCE(l.loss_desc,'Uncoded') AS loss_desc,
       l.loss_value, l.unit, l.loss_ts, l.source
FROM loss_events l LEFT JOIN machines m USING (machine_no);

CREATE VIEW v_sales_monthly AS
SELECT s.month, s.customer_code, c.name AS customer_name, s.part_no, p.part_desc, s.qty, s.value_inr
FROM sales_history s JOIN customers c ON c.code = s.customer_code JOIN parts p ON p.part_no = s.part_no;

-- Make the schema the default for the app role (optional, Neon-friendly)
-- ALTER ROLE <your_neon_role> SET search_path TO kernel, public;
