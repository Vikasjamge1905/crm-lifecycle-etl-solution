-- CRM Lifecycle ETL analytics (as-of date: 2026-11-16; rule_version 1.0)
-- Run with: sqlite3 warehouse/crm_warehouse.sqlite < sql/analytics.sql

-- 1. Leads by lifecycle stage
SELECT lifecycle_stage, COUNT(*) AS lead_count
FROM lead_lifecycle GROUP BY lifecycle_stage ORDER BY lifecycle_stage;
-- Result: Customer - Active 12; Customer - At Risk 7; Customer - Lapsed 19;
-- Customer - Onboarding 15; Customer - Renewal Due 9; Disqualified 2;
-- Dormant 10; Lost 16; MQL 14; Opportunity 23; SQL 26; Subscriber 87.

-- 2. Workload by team and priority
SELECT team, priority, COUNT(*) AS lead_count
FROM lead_lifecycle GROUP BY team, priority ORDER BY team, priority;
-- Results:
-- Account Management P3=12; Customer Success (Onboarding) P2=15;
-- Enterprise Sales P1=8, P2=3; Inside Sales P1=19, P2=19;
-- Marketing Nurture P2=14, P3=89; Reactivation P3=10;
-- Renewals P1=5, P2=4; Service P1=7; Win-back P2=19, P3=16.

-- 3. Contract value in the 90-day renewal window (inclusive of 2026-11-16
-- and 2027-02-14). Amount is summed at order grain; customers are distinct.
SELECT COUNT(DISTINCT lead_id) AS customers_in_window,
       ROUND(SUM(amount), 2) AS contract_value_in_window
FROM orders
WHERE contract_end_date BETWEEN '2026-11-16' AND '2027-02-14';
-- Result: 12 customers; $423,000.00 contract value.

-- 4. Best source by share of SQL-or-better leads.
-- SQL-or-better means SQL, an open Opportunity, or any Customer stage.
WITH source_funnel AS (
  SELECT l.source, COUNT(*) AS total_leads,
         SUM(CASE WHEN x.lifecycle_stage IN
           ('SQL','Opportunity','Customer - Active','Customer - At Risk',
            'Customer - Onboarding','Customer - Renewal Due','Customer - Lapsed')
           THEN 1 ELSE 0 END) AS sql_or_better
  FROM leads l JOIN lead_lifecycle x USING (lead_id)
  GROUP BY l.source
)
SELECT source, total_leads, sql_or_better,
       ROUND(1.0 * sql_or_better / total_leads, 3) AS share
FROM source_funnel ORDER BY share DESC, total_leads DESC;
-- Result: Paid Search 19/34=0.559 (best); Trade Show 16/30=0.533;
-- Referral 17/34=0.500; Website 19/40=0.475; Webinar 15/34=0.441;
-- Outbound 12/32=0.375; Partner 13/36=0.361.

-- 5. Customers with a high-severity unresolved ticket, ranked by order value.
SELECT l.lead_id, l.company, l.email, x.customer_value,
       t.ticket_id, t.severity, t.status
FROM tickets t
JOIN leads l USING (lead_id)
JOIN lead_lifecycle x USING (lead_id)
WHERE t.severity='High' AND t.status IN ('Open','Pending','Escalated')
ORDER BY x.customer_value DESC, l.lead_id;
-- Results in this extract: L0118 $120,000; L0139 $60,000; L0175 $60,000;
-- L0228 $24,000; L0133 $12,000; L0037 $5,000; L0123 $5,000.
