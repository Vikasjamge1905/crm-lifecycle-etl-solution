# Lifecycle design

**As-of date:** 2026-11-16. Classification is a mutually exclusive operational view, not a claim that the CRM's native status is always correct.

## Stages, entry criteria and ownership

| Stage | Entry condition from extracts | Owner |
|---|---|---|
| Customer - At Risk | At least one order and an unresolved High-severity ticket | Service |
| Customer - Onboarding | Customer whose latest order is no more than 30 days old, unless high-severity support risk applies | Customer Success (Onboarding) |
| Customer - Renewal Due | Customer with a contract end date 0–90 days away, unless higher-precedence support/onboarding condition applies | Renewals |
| Customer - Lapsed | Customer contract end date is before the as-of date | Win-back |
| Customer - Active | At least one order, none of the customer sub-stage rules above | Account Management |
| Opportunity | Non-customer with an open Qualification, Proposal or Negotiation opportunity | Inside Sales or Enterprise Sales |
| Lost | CRM status Lost or at least one Closed Lost opportunity, absent a higher-precedence customer state | Win-back |
| Disqualified | CRM status Disqualified, absent a higher-precedence state | Marketing Nurture |
| SQL | CRM status Qualified or activity score >= 60, absent higher-precedence state | Inside Sales or Enterprise Sales |
| MQL | Activity score 30–59 | Marketing Nurture |
| Dormant | Not otherwise qualified and no activity in >60 days; if there are no activities, lead is >90 days old | Reactivation |
| Subscriber | Remaining valid non-customer leads | Marketing Nurture |

Enterprise Sales is selected for non-customer SQLs/open opportunities with `company_size >= 500`; smaller or unknown accounts go to Inside Sales. This is a transparent proxy for enterprise fit, not a permanent account segmentation.

## Priority and precedence

Exactly one stage and team are emitted for each clean lead. Precedence is: (1) unresolved high-severity ticket for customers (Service/P1), (2) recent customer onboarding, (3) renewal due, (4) lapsed customer, (5) active customer, (6) open opportunity, (7) lost, (8) disqualified, (9) SQL, (10) MQL, (11) dormant, (12) subscriber. This keeps a support incident from being obscured by a sales or renewal motion. P1 is urgent/high commercial intent, P2 is active follow-up, and P3 is nurture/maintenance. Within each queue, P1 sorts before P2/P3 and higher scores sort first.

## Lead score

The score uses valid activities on or before the as-of date. Base weights: web visit 1, email open 2, form submit 10, call 8, meeting 15, demo request 20. Events aged 0–30 days receive 100% weight, 31–90 days 50%, and older events 20%; total is rounded and capped at 100. MQL threshold is 30 and SQL threshold is 60. The score is an explainable prioritization heuristic, not a trained propensity model.

## Business assumptions to confirm

1. **Email as person key:** normalized email is used for deduplication; first source-order record is canonical. Ask: should CRM contact ID or account+email be authoritative, and how should shared inboxes be handled?
2. **Renewal window:** 90 days before contract end is the renewal window; lapsed contracts route to Win-back. Ask: is the target 60/90/120 days, and is there a grace period?
3. **Support precedence:** any unresolved High ticket takes precedence for a customer. Ask: should Escalated/Pending count as unresolved, and should a named CSM retain ownership?
4. **Enterprise threshold:** 500 employees separates Enterprise Sales from Inside Sales. Ask: should ARR, geography, or named-account lists override headcount?
5. **Activity score:** weights, decay and thresholds are initial operating assumptions. Ask: what conversion history and SLA capacity should calibrate the score?
6. **Customer value:** sum of order amounts is used as an order-value proxy, not true multi-year CLV. Ask: should value use ARR, gross margin, renewals, or lifetime recognized revenue?
