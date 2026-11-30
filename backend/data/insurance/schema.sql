-- Mock payer database used by the insurance verification agent.
-- Money values are in USD. Coinsurance and allowed percentages are fractions (0.20 = 20%).

PRAGMA foreign_keys = ON;

CREATE TABLE cpt_codes (
    code        TEXT PRIMARY KEY,
    category    TEXT NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE clinic_charges (
    cpt_code TEXT PRIMARY KEY REFERENCES cpt_codes(code),
    charge   REAL NOT NULL
);

CREATE TABLE payers (
    payer_id       TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    payer_type     TEXT NOT NULL CHECK (payer_type IN ('commercial', 'medicare', 'medicaid')),
    phone          TEXT,
    claims_address TEXT
);

CREATE TABLE plans (
    plan_id                        TEXT PRIMARY KEY,
    payer_id                       TEXT NOT NULL REFERENCES payers(payer_id),
    plan_name                      TEXT NOT NULL,
    plan_type                      TEXT NOT NULL CHECK (plan_type IN ('PPO', 'HMO', 'EPO', 'POS')),
    network_name                   TEXT NOT NULL,
    requires_referral              INTEGER NOT NULL DEFAULT 0,
    out_of_network_covered         INTEGER NOT NULL DEFAULT 0,
    deductible_individual          REAL NOT NULL,
    deductible_family              REAL NOT NULL,
    oon_deductible_individual      REAL,
    oop_max_individual             REAL NOT NULL,
    oop_max_family                 REAL NOT NULL,
    oon_oop_max_individual         REAL,
    coinsurance_in_network         REAL NOT NULL,
    coinsurance_out_of_network     REAL,
    copay_primary_care             REAL NOT NULL,
    copay_specialist               REAL NOT NULL,
    allowed_percent_in_network     REAL NOT NULL,
    allowed_percent_out_of_network REAL
);

-- Category rules match cpt_codes.category with SQL LIKE. The longest matching pattern wins.
-- A flat copay (when set) replaces deductible and coinsurance for that service.
CREATE TABLE plan_category_rules (
    plan_id             TEXT NOT NULL REFERENCES plans(plan_id),
    category_pattern    TEXT NOT NULL,
    covered             INTEGER NOT NULL,
    requires_prior_auth INTEGER NOT NULL DEFAULT 0,
    copay               REAL,
    coinsurance         REAL,
    deductible_applies  INTEGER NOT NULL DEFAULT 1,
    frequency_limit     TEXT,
    bundled             INTEGER NOT NULL DEFAULT 0,
    notes               TEXT,
    PRIMARY KEY (plan_id, category_pattern)
);

-- Exact-code rules override category rules.
-- bundled = 1 marks a non-covered service as included in another payment: the clinic writes it off and
-- cannot bill the patient for it.
CREATE TABLE plan_code_rules (
    plan_id             TEXT NOT NULL REFERENCES plans(plan_id),
    cpt_code            TEXT NOT NULL REFERENCES cpt_codes(code),
    covered             INTEGER NOT NULL,
    requires_prior_auth INTEGER NOT NULL DEFAULT 0,
    copay               REAL,
    coinsurance         REAL,
    deductible_applies  INTEGER NOT NULL DEFAULT 1,
    frequency_limit     TEXT,
    bundled             INTEGER NOT NULL DEFAULT 0,
    notes               TEXT,
    PRIMARY KEY (plan_id, cpt_code)
);

-- A CPT code with rules here is medically necessary only if a linked ICD-10 code starts with one of the
-- comma-separated prefixes. CPT codes without rules have no diagnosis restriction.
CREATE TABLE medical_necessity_rules (
    rule_id        INTEGER PRIMARY KEY,
    cpt_code       TEXT NOT NULL REFERENCES cpt_codes(code),
    icd10_prefixes TEXT NOT NULL,
    policy_name    TEXT NOT NULL
);

CREATE TABLE providers (
    npi           TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    provider_type TEXT NOT NULL CHECK (provider_type IN ('organization', 'individual')),
    taxonomy      TEXT NOT NULL,
    tax_id        TEXT,
    address       TEXT,
    phone         TEXT
);

CREATE TABLE provider_networks (
    npi        TEXT NOT NULL REFERENCES providers(npi),
    plan_id    TEXT NOT NULL REFERENCES plans(plan_id),
    in_network INTEGER NOT NULL,
    PRIMARY KEY (npi, plan_id)
);

CREATE TABLE patients (
    patient_id   TEXT PRIMARY KEY,
    mrn          TEXT NOT NULL UNIQUE,
    first_name   TEXT NOT NULL,
    last_name    TEXT NOT NULL,
    dob          TEXT NOT NULL,
    sex          TEXT NOT NULL CHECK (sex IN ('F', 'M', 'X')),
    address_line TEXT,
    city         TEXT,
    state        TEXT,
    zip          TEXT,
    phone        TEXT,
    email        TEXT
);

CREATE TABLE coverages (
    coverage_id               TEXT PRIMARY KEY,
    patient_id                TEXT NOT NULL REFERENCES patients(patient_id),
    plan_id                   TEXT NOT NULL REFERENCES plans(plan_id),
    member_id                 TEXT NOT NULL UNIQUE,
    group_number              TEXT NOT NULL,
    relationship_to_subscriber TEXT NOT NULL CHECK (relationship_to_subscriber IN ('self', 'spouse', 'child')),
    subscriber_first_name     TEXT NOT NULL,
    subscriber_last_name      TEXT NOT NULL,
    subscriber_dob            TEXT NOT NULL,
    subscriber_sex            TEXT NOT NULL CHECK (subscriber_sex IN ('F', 'M', 'X')),
    effective_date            TEXT NOT NULL,
    termination_date          TEXT,
    status                    TEXT NOT NULL CHECK (status IN ('active', 'terminated', 'suspended')),
    priority                  TEXT NOT NULL CHECK (priority IN ('primary', 'secondary')),
    pcp_npi                   TEXT REFERENCES providers(npi)
);

CREATE TABLE accumulators (
    coverage_id        TEXT PRIMARY KEY REFERENCES coverages(coverage_id),
    plan_year_start    TEXT NOT NULL,
    deductible_met     REAL NOT NULL DEFAULT 0,
    oop_met            REAL NOT NULL DEFAULT 0,
    oon_deductible_met REAL NOT NULL DEFAULT 0,
    oon_oop_met        REAL NOT NULL DEFAULT 0
);

-- An authorization covers either one CPT code or every code whose category matches category_pattern.
CREATE TABLE prior_authorizations (
    auth_id          TEXT PRIMARY KEY,
    coverage_id      TEXT NOT NULL REFERENCES coverages(coverage_id),
    cpt_code         TEXT REFERENCES cpt_codes(code),
    category_pattern TEXT,
    status           TEXT NOT NULL CHECK (status IN ('approved', 'pending', 'denied')),
    auth_number      TEXT NOT NULL,
    valid_from       TEXT NOT NULL,
    valid_to         TEXT NOT NULL,
    notes            TEXT,
    CHECK (cpt_code IS NOT NULL OR category_pattern IS NOT NULL)
);
