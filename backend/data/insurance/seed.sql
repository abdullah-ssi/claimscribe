-- Mock data for the insurance verification agent. All people, payers, and identifiers are fictional.
-- cpt_codes is loaded from data/reference/cpt_codes.json by insurance_db.py before this file runs.
-- Dates are relative to the build date, so coverage stays active whenever the database is rebuilt.

-- Clinic charges (billed amounts) for every reference CPT code ------------------------------------
INSERT INTO clinic_charges (cpt_code, charge) VALUES
    ('99202', 120), ('99203', 185), ('99204', 275), ('99205', 360),
    ('99211', 45), ('99212', 95), ('99213', 150), ('99214', 220), ('99215', 300),
    ('99385', 250), ('99386', 275), ('99387', 300), ('99395', 225), ('99396', 250), ('99397', 275),
    ('36415', 15), ('36416', 12),
    ('82947', 25), ('82948', 15), ('82962', 18), ('83036', 45),
    ('80048', 40), ('80053', 55), ('80061', 60), ('84443', 65), ('84439', 50),
    ('85025', 35), ('85027', 30),
    ('81000', 20), ('81001', 18), ('81002', 14), ('81003', 12), ('81025', 25),
    ('82270', 25), ('82272', 22),
    ('87070', 45), ('87086', 40), ('87880', 35), ('87804', 40), ('87389', 70),
    ('93000', 80), ('94010', 95), ('94640', 45), ('94760', 15),
    ('96372', 40), ('90471', 30),
    ('69200', 150), ('69209', 75), ('69210', 95), ('92551', 40), ('92567', 45),
    ('99173', 20), ('92002', 150), ('92004', 220), ('92012', 120), ('92014', 180),
    ('10060', 250), ('11200', 200), ('12001', 275), ('17110', 180), ('20610', 220),
    ('71046', 120), ('73030', 110), ('73562', 120),
    ('96127', 25), ('99406', 35);

-- Payers --------------------------------------------------------------------------------------------
INSERT INTO payers (payer_id, name, payer_type, phone, claims_address) VALUES
    ('BHH', 'Blue Horizon Health',     'commercial', '1-800-555-0141', 'PO Box 4100, Columbus, OH 43216'),
    ('SCI', 'Summit Care Insurance',   'commercial', '1-800-555-0177', 'PO Box 9020, Denver, CO 80209'),
    ('EVM', 'Evergreen Mutual Health', 'commercial', '1-800-555-0123', 'PO Box 3300, Portland, OR 97208'),
    ('PHP', 'Pinnacle Health Plans',   'commercial', '1-800-555-0190', 'PO Box 7700, Atlanta, GA 30357');

-- Plans ---------------------------------------------------------------------------------------------
INSERT INTO plans (
    plan_id, payer_id, plan_name, plan_type, network_name, requires_referral, out_of_network_covered,
    deductible_individual, deductible_family, oon_deductible_individual,
    oop_max_individual, oop_max_family, oon_oop_max_individual,
    coinsurance_in_network, coinsurance_out_of_network, copay_primary_care, copay_specialist,
    allowed_percent_in_network, allowed_percent_out_of_network
) VALUES
    ('BHH-PPO-GOLD', 'BHH', 'Blue Horizon PPO Gold',          'PPO', 'Horizon National PPO', 0, 1, 1500, 3000, 3000, 6000, 12000, 12000, 0.20, 0.40, 25, 50, 0.60, 0.50),
    ('BHH-PPO-SIL',  'BHH', 'Blue Horizon PPO Silver',        'PPO', 'Horizon National PPO', 0, 1, 3000, 6000, 6000, 8000, 16000, 16000, 0.30, 0.50, 35, 70, 0.58, 0.48),
    ('SCI-PPO-STD',  'SCI', 'Summit Care PPO Standard',       'PPO', 'Summit Preferred',     0, 1, 2500, 5000, 5000, 7000, 14000, 14000, 0.25, 0.45, 30, 60, 0.62, 0.50),
    ('SCI-PPO-OPEN', 'SCI', 'Summit Care Open Access PPO',    'PPO', 'Summit Open Access',   0, 1, 2000, 4000, 4000, 6500, 13000, 10000, 0.20, 0.50, 30, 55, 0.60, 0.50),
    ('EVM-PPO-MC',   'EVM', 'Evergreen Managed Choice PPO',   'PPO', 'Evergreen Select',     0, 1, 2000, 4000, 4000, 7500, 15000, 15000, 0.20, 0.40, 20, 45, 0.57, 0.45),
    ('PHP-PPO-ESS',  'PHP', 'Pinnacle Essential PPO',         'PPO', 'Pinnacle Core',        0, 1, 3500, 7000, 7000, 9000, 18000, 18000, 0.30, 0.50, 40, 80, 0.55, 0.45),
    ('PHP-EPO-CON',  'PHP', 'Pinnacle Connect EPO',           'EPO', 'Pinnacle Connect',     0, 0, 1000, 2000, NULL, 5000, 10000, NULL,  0.15, NULL, 20, 40, 0.60, NULL);

-- Coverage rules shared by every plan ---------------------------------------------------------------
INSERT INTO plan_category_rules (plan_id, category_pattern, covered, requires_prior_auth, copay, coinsurance, deductible_applies, frequency_limit, notes)
SELECT plan_id, 'Office visit%', 1, 0, copay_primary_care, NULL, 0, NULL, 'Primary care office visit: flat copay, deductible waived'
FROM plans;

INSERT INTO plan_category_rules (plan_id, category_pattern, covered, requires_prior_auth, copay, coinsurance, deductible_applies, frequency_limit, notes)
SELECT plan_id, 'Preventive visit%', 1, 0, 0, NULL, 0, '1 per calendar year', 'Preventive care covered in full in network'
FROM plans;

INSERT INTO plan_category_rules (plan_id, category_pattern, covered, requires_prior_auth, copay, coinsurance, deductible_applies, frequency_limit, notes)
SELECT plan_id, 'Laboratory%', 1, 0, NULL, NULL, 1, NULL, 'Diagnostic laboratory testing: deductible, then coinsurance'
FROM plans;

INSERT INTO plan_category_rules (plan_id, category_pattern, covered, requires_prior_auth, copay, coinsurance, deductible_applies, frequency_limit, notes)
SELECT plan_id, 'Specimen collection', 1, 0, NULL, NULL, 1, NULL, 'Specimen collection: deductible, then coinsurance'
FROM plans;

-- Scenario: prior authorization (Evergreen Managed Choice PPO, patients P003 and P004) ---------------
UPDATE plan_category_rules
SET requires_prior_auth = 1,
    notes = 'Prior authorization required for all in-office laboratory testing'
WHERE plan_id = 'EVM-PPO-MC' AND category_pattern = 'Laboratory%';

-- Scenario: not covered, point-of-care testing excluded (Pinnacle Essential PPO, patient P005) -------
INSERT INTO plan_code_rules (plan_id, cpt_code, covered, requires_prior_auth, copay, coinsurance, deductible_applies, frequency_limit, notes) VALUES
    ('PHP-PPO-ESS', '82962', 0, 0, NULL, NULL, 1, NULL, 'Point-of-care testing excluded; send specimen to a network reference lab'),
    ('PHP-PPO-ESS', '82948', 0, 0, NULL, NULL, 1, NULL, 'Point-of-care testing excluded; send specimen to a network reference lab'),
    ('PHP-PPO-ESS', '81002', 0, 0, NULL, NULL, 1, NULL, 'Point-of-care testing excluded; send specimen to a network reference lab'),
    ('PHP-PPO-ESS', '81025', 0, 0, NULL, NULL, 1, NULL, 'Point-of-care testing excluded; send specimen to a network reference lab'),
    ('PHP-PPO-ESS', '87880', 0, 0, NULL, NULL, 1, NULL, 'Point-of-care testing excluded; send specimen to a network reference lab'),
    ('PHP-PPO-ESS', '87804', 0, 0, NULL, NULL, 1, NULL, 'Point-of-care testing excluded; send specimen to a network reference lab');

-- Scenario: not covered, specimen collection bundled (Blue Horizon PPO Silver, patient P006) ---------
INSERT INTO plan_code_rules (plan_id, cpt_code, covered, requires_prior_auth, copay, coinsurance, deductible_applies, frequency_limit, bundled, notes) VALUES
    ('BHH-PPO-SIL', '36415', 0, 0, NULL, NULL, 1, NULL, 1, 'Bundled into the lab test and office visit; not separately payable'),
    ('BHH-PPO-SIL', '36416', 0, 0, NULL, NULL, 1, NULL, 1, 'Bundled into the lab test and office visit; not separately payable');

-- Medical necessity policies (apply to all plans) ---------------------------------------------------
INSERT INTO medical_necessity_rules (cpt_code, icd10_prefixes, policy_name)
SELECT code, 'R63.1,R63.2,R63.4,R63.5,R35,R73,E08,E09,E10,E11,E13,O24,Z83.3,Z13.1,Z79.4', 'Blood glucose and HbA1c testing'
FROM cpt_codes WHERE code IN ('82947', '82948', '82962', '83036');

INSERT INTO medical_necessity_rules (cpt_code, icd10_prefixes, policy_name)
SELECT code, 'N,R30,R31,R35,R39,R10,R50,R63.1,R82,E08,E09,E10,E11,E13,O', 'Urinalysis'
FROM cpt_codes WHERE code IN ('81000', '81001', '81002', '81003');

INSERT INTO medical_necessity_rules (cpt_code, icd10_prefixes, policy_name)
SELECT code, 'D5,D6,R53,R50,R58,R23,R63.0,R63.4,K92,Z79.1,Z86', 'Complete blood count'
FROM cpt_codes WHERE code IN ('85025', '85027');

INSERT INTO medical_necessity_rules (cpt_code, icd10_prefixes, policy_name)
SELECT code, 'E0,R53,R63.4,R63.5,R00,R61,L65,F32,F41', 'Thyroid testing'
FROM cpt_codes WHERE code IN ('84443', '84439');

INSERT INTO medical_necessity_rules (cpt_code, icd10_prefixes, policy_name) VALUES
    ('87070', 'H60,H61,H62,H65,H66,H92,J02,J03,L0', 'Bacterial culture, non-urine'),
    ('87880', 'J02,J03,R07.0,R50', 'Rapid strep testing');

-- Clinic (billing and rendering providers) ----------------------------------------------------------
INSERT INTO providers (npi, name, provider_type, taxonomy, tax_id, address, phone) VALUES
    ('1720394851', 'Riverside Family Medicine', 'organization', '261QP2300X', '84-3920175', '410 Riverside Ave, Suite 200, Springfield, IL 62701', '217-555-0150'),
    ('1093847568', 'Morgan Ellis, MD',          'individual',   '207Q00000X', NULL,          '410 Riverside Ave, Suite 200, Springfield, IL 62701', '217-555-0150');

INSERT INTO provider_networks (npi, plan_id, in_network)
SELECT p.npi, pl.plan_id, CASE WHEN pl.plan_id IN ('SCI-PPO-OPEN', 'PHP-EPO-CON') THEN 0 ELSE 1 END
FROM providers p CROSS JOIN plans pl;

-- Patients ------------------------------------------------------------------------------------------
INSERT INTO patients (patient_id, mrn, first_name, last_name, dob, sex, address_line, city, state, zip, phone, email) VALUES
    ('P001', 'MRN-100231', 'Maria',  'Delgado',   '1984-03-12', 'F', '28 Maple Ct',          'Springfield', 'IL', '62704', '217-555-0101', 'maria.delgado@example.com'),
    ('P002', 'MRN-100587', 'James',  'Whitfield', '1971-08-25', 'M', '1170 Oak Ridge Dr',    'Springfield', 'IL', '62711', '217-555-0102', 'james.whitfield@example.com'),
    ('P003', 'MRN-101044', 'Aisha',  'Rahman',    '1990-11-02', 'F', '503 Lincoln Blvd',     'Chatham',     'IL', '62629', '217-555-0103', 'aisha.rahman@example.com'),
    ('P004', 'MRN-101362', 'Daniel', 'Okafor',    '1966-05-19', 'M', '77 Cedar Ln',          'Springfield', 'IL', '62702', '217-555-0104', 'daniel.okafor@example.com'),
    ('P005', 'MRN-101779', 'Sofia',  'Marchetti', '2001-01-30', 'F', '9 Willow Way',         'Sherman',     'IL', '62684', '217-555-0105', 'sofia.marchetti@example.com'),
    ('P006', 'MRN-102015', 'Kevin',  'Tran',      '1979-09-14', 'M', '3420 Prairie View Rd', 'Springfield', 'IL', '62707', '217-555-0106', 'kevin.tran@example.com'),
    ('P007', 'MRN-102480', 'Rachel', 'Goldberg',  '1988-06-07', 'F', '615 Elm St, Apt 4B',   'Rochester',   'IL', '62563', '217-555-0107', 'rachel.goldberg@example.com'),
    ('P008', 'MRN-102933', 'Marcus', 'Bell',      '1993-12-21', 'M', '42 Birchwood Ave',     'Springfield', 'IL', '62703', '217-555-0108', 'marcus.bell@example.com');

-- Coverages -----------------------------------------------------------------------------------------
INSERT INTO coverages (
    coverage_id, patient_id, plan_id, member_id, group_number, relationship_to_subscriber,
    subscriber_first_name, subscriber_last_name, subscriber_dob, subscriber_sex, effective_date, termination_date, status, priority, pcp_npi
) VALUES
    -- Active PPO, deductible met
    ('C001', 'P001', 'BHH-PPO-GOLD', 'BHH482910374', 'GRP-77120', 'self',   'Maria',  'Delgado',   '1984-03-12', 'F', date('now', 'localtime', '-3 years', 'start of year'), NULL, 'active', 'primary',   '1093847568'),
    -- Active PPO, deductible partly met, with secondary coverage through spouse
    ('C002', 'P002', 'SCI-PPO-STD',  'SCI730055218', 'GRP-40318', 'self',   'James',  'Whitfield', '1971-08-25', 'M', date('now', 'localtime', '-2 years', 'start of year'), NULL, 'active', 'primary',   '1093847568'),
    ('C002S','P002', 'BHH-PPO-GOLD', 'BHH482377561', 'GRP-91544', 'spouse', 'Linda',  'Whitfield', '1973-02-02', 'F', date('now', 'localtime', '-1 years', 'start of year'), NULL, 'active', 'secondary', '1093847568'),
    -- Prior authorization plan, auth on file
    ('C003', 'P003', 'EVM-PPO-MC',   'EVM118403992', 'GRP-23007', 'self',   'Aisha',  'Rahman',    '1990-11-02', 'F', date('now', 'localtime', '-1 years', 'start of year'), NULL, 'active', 'primary',   '1093847568'),
    -- Prior authorization plan, no auth on file
    ('C004', 'P004', 'EVM-PPO-MC',   'EVM118976305', 'GRP-23007', 'self',   'Daniel', 'Okafor',    '1966-05-19', 'M', date('now', 'localtime', '-4 years', 'start of year'), NULL, 'active', 'primary',   '1093847568'),
    -- Point-of-care testing excluded (dependent on parent's plan)
    ('C005', 'P005', 'PHP-PPO-ESS',  'PHP655201847', 'GRP-58210', 'child',  'Paolo',  'Marchetti', '1965-04-11', 'M', date('now', 'localtime', '-5 years', 'start of year'), NULL, 'active', 'primary',   '1093847568'),
    -- Specimen collection bundled
    ('C006', 'P006', 'BHH-PPO-SIL',  'BHH903114628', 'GRP-66473', 'self',   'Kevin',  'Tran',      '1979-09-14', 'M', date('now', 'localtime', '-2 years', 'start of year'), NULL, 'active', 'primary',   '1093847568'),
    -- Clinic out of network, plan has out-of-network benefits
    ('C007', 'P007', 'SCI-PPO-OPEN', 'SCI741820063', 'GRP-12995', 'self',   'Rachel', 'Goldberg',  '1988-06-07', 'F', date('now', 'localtime', '-1 years', 'start of year'), NULL, 'active', 'primary',   NULL),
    -- Clinic out of network, plan has no out-of-network benefits
    ('C008', 'P008', 'PHP-EPO-CON',  'PHP659934120', 'GRP-30862', 'self',   'Marcus', 'Bell',      '1993-12-21', 'M', date('now', 'localtime', '-1 years', 'start of year'), NULL, 'active', 'primary',   NULL);

-- Year-to-date accumulators -------------------------------------------------------------------------
INSERT INTO accumulators (coverage_id, plan_year_start, deductible_met, oop_met, oon_deductible_met, oon_oop_met) VALUES
    ('C001',  date('now', 'localtime', 'start of year'), 1500, 1840, 0, 0),
    ('C002',  date('now', 'localtime', 'start of year'),  800,  800, 0, 0),
    ('C002S', date('now', 'localtime', 'start of year'),  300,  300, 0, 0),
    ('C003',  date('now', 'localtime', 'start of year'),  450,  450, 0, 0),
    ('C004',  date('now', 'localtime', 'start of year'), 1200, 1260, 0, 0),
    ('C005',  date('now', 'localtime', 'start of year'),  600,  600, 0, 0),
    ('C006',  date('now', 'localtime', 'start of year'), 3000, 3400, 0, 0),
    ('C007',  date('now', 'localtime', 'start of year'),  500,  500, 0, 0),
    ('C008',  date('now', 'localtime', 'start of year'),  250,  250, 0, 0);

-- Prior authorizations ------------------------------------------------------------------------------
INSERT INTO prior_authorizations (auth_id, coverage_id, cpt_code, category_pattern, status, auth_number, valid_from, valid_to, notes) VALUES
    ('A001', 'C003', NULL, 'Laboratory%', 'approved', 'EVM-PA-004812',
     date('now', 'localtime', '-10 days'), date('now', 'localtime', '+80 days'),
     'Approved: in-office diagnostic laboratory testing for the current episode of care');
