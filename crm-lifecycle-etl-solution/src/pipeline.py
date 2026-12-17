"""Reproducible CRM lifecycle ETL. Run: python -m src.pipeline --as-of 2026-11-16"""
from __future__ import annotations
import argparse, csv, json, logging, re, sqlite3
from pathlib import Path
from datetime import date, datetime
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
AS_OF_DEFAULT = "2026-11-16"
TEAMS = ["Inside Sales", "Enterprise Sales", "Customer Success (Onboarding)", "Service",
         "Renewals", "Win-back", "Account Management", "Marketing Nurture", "Reactivation"]
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d-%B-%Y")

def clean_text(v):
    return str(v).strip() if v is not None else ""

def parse_date(v):
    s = clean_text(v)
    if not s: return None
    for fmt in DATE_FORMATS:
        try: return datetime.strptime(s, fmt).date()
        except ValueError: pass
    return None

def parse_amount(v):
    s = clean_text(v)
    if not s: return None
    s = s.replace("$", "").replace(",", "").replace(" ", "")
    try: return round(float(s), 2)
    except ValueError: return None

def norm_email(v):
    return clean_text(v).lower()

def norm_country(v):
    s = clean_text(v).lower()
    return {"us":"United States","usa":"United States","united states":"United States",
            "in":"India","india":"India","uk":"United Kingdom","united kingdom":"United Kingdom",
            "de":"Germany","germany":"Germany","uae":"United Arab Emirates"}.get(s, clean_text(v).title() or None)

def read_csv(name):
    return pd.read_csv(ROOT / "data/raw" / f"{name}.csv", dtype=str, keep_default_na=False)

def reject(rejects, entity, row_id, reason, raw):
    rejects.append({"entity":entity,"record_id":row_id,"reason":reason,
                    "raw_record":json.dumps(raw, ensure_ascii=False, sort_keys=True)})

def run(as_of=AS_OF_DEFAULT):
    as_of_date = date.fromisoformat(as_of)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    rejects=[]
    raw={n:read_csv(n) for n in ["leads","activities","opportunities","orders","tickets"]}
    logging.info("extract %s", {k:len(v) for k,v in raw.items()})

    # Normalize leads and quarantine records that cannot be reliably identified.
    leads=[]; email_owner={}; id_map={}; dup_count=0
    for r in raw["leads"].to_dict("records"):
        lid=clean_text(r["lead_id"]); email=norm_email(r["email"])
        created=parse_date(r["created_date"])
        if not lid: reject(rejects,"lead",lid,"missing_lead_id",r); continue
        if not email or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",email):
            reject(rejects,"lead",lid,"missing_or_invalid_email",r); continue
        if not created: reject(rejects,"lead",lid,"invalid_created_date",r); continue
        try: size=int(clean_text(r["company_size"])) if clean_text(r["company_size"]) else None
        except ValueError: size=None
        phone_digits=re.sub(r"\D","",clean_text(r["phone"]))
        phone=clean_text(r["phone"]) if len(phone_digits)>=10 else None
        status=clean_text(r["lead_status"]).lower().replace(" ","_")
        if status not in {"new","working","qualified","converted","lost","disqualified"}: status="new"
        rec={"lead_id":lid,"first_name":clean_text(r["first_name"]).title(),"last_name":clean_text(r["last_name"]).title(),
             "email":email,"phone":phone,"company":clean_text(r["company"]).title() or None,
             "company_size":size,"industry":clean_text(r["industry"]).title() or None,
             "country":norm_country(r["country"]),"source":clean_text(r["source"]).title() or "Unknown",
             "lead_status":status,"created_date":created.isoformat(),"owner":clean_text(r["owner"]) or None}
        # First record by source order is canonical; duplicate email maps to it.
        if email in email_owner:
            id_map[lid]=email_owner[email]; dup_count+=1
            reject(rejects,"lead",lid,"duplicate_email_merged_to_"+email_owner[email],r)
        else:
            email_owner[email]=lid; id_map[lid]=lid; leads.append(rec)
    lead_ids={x["lead_id"] for x in leads}
    logging.info("leads raw=%d clean=%d duplicate_merged=%d",len(raw["leads"]),len(leads),dup_count)

    # Child transforms: normalize foreign keys through dedup map; reject invalid/orphan rows.
    child_rows={}
    for name, idcol, datecol in [("activities","lead_id","activity_date"),("opportunities","lead_id","close_date"),
                                  ("orders","lead_id","order_date"),("tickets","lead_id","opened_date")]:
        clean=[]; seen=set()
        for r in raw[name].to_dict("records"):
            rid=next((r[k] for k in r if k.endswith("_id") and k!="lead_id"),"")
            key=clean_text(rid)
            if not key: reject(rejects,name,key,"missing_record_id",r); continue
            if key in seen: reject(rejects,name,key,"duplicate_record_id",r); continue
            seen.add(key)
            old=clean_text(r[idcol]); lid=id_map.get(old,old)
            if lid not in lead_ids: reject(rejects,name,key,"orphan_or_unusable_lead_reference",r); continue
            d=parse_date(r[datecol])
            if not d: reject(rejects,name,key,"invalid_"+datecol,r); continue
            if name=="activities":
                typ=clean_text(r["activity_type"]).lower()
                if typ not in {"web_visit","email_open","form_submit","call","meeting","demo_request"}:
                    reject(rejects,name,key,"unknown_activity_type",r); continue
                if d>as_of_date: reject(rejects,name,key,"future_activity_date",r); continue
                clean.append({"activity_id":key,"lead_id":lid,"activity_type":typ,"activity_date":d.isoformat()})
            elif name=="opportunities":
                stage=clean_text(r["stage"]).lower()
                stage_map={"qualification":"Qualification","proposal":"Proposal","negotiation":"Negotiation",
                           "closed won":"Closed Won","closed lost":"Closed Lost"}
                amount=parse_amount(r["amount"])
                if stage not in stage_map: reject(rejects,name,key,"unknown_opportunity_stage",r); continue
                if amount is None: reject(rejects,name,key,"invalid_opportunity_amount",r); continue
                clean.append({"opp_id":key,"lead_id":lid,"stage":stage_map[stage],"amount":amount,"close_date":d.isoformat()})
            elif name=="orders":
                end=parse_date(r["contract_end_date"]); amount=parse_amount(r["amount"])
                if not end: reject(rejects,name,key,"invalid_contract_end_date",r); continue
                if amount is None: reject(rejects,name,key,"invalid_order_amount",r); continue
                clean.append({"order_id":key,"lead_id":lid,"order_date":d.isoformat(),"amount":amount,"contract_end_date":end.isoformat()})
            else:
                status=clean_text(r["status"]).title(); severity=clean_text(r["severity"]).title()
                if status not in {"Open","Pending","Escalated","Closed"} or severity not in {"Low","Medium","High"}:
                    reject(rejects,name,key,"invalid_ticket_status_or_severity",r); continue
                clean.append({"ticket_id":key,"lead_id":lid,"opened_date":d.isoformat(),"status":status,"severity":severity})
        child_rows[name]=clean
        logging.info("%s raw=%d clean=%d rejected=%d",name,len(raw[name]),len(clean),len(raw[name])-len(clean))

    # Activity score: recency-weighted event value, capped to prevent event-volume domination.
    acts=pd.DataFrame(child_rows["activities"])
    scores={}
    if not acts.empty:
        weights={"web_visit":1,"email_open":2,"form_submit":10,"call":8,"meeting":15,"demo_request":20}
        for lid,g in acts.groupby("lead_id"):
            score=0
            for a in g.to_dict("records"):
                age=(as_of_date-date.fromisoformat(a["activity_date"])).days
                score += weights[a["activity_type"]] * (1.0 if age<=30 else 0.5 if age<=90 else 0.2)
            scores[lid]=min(100,round(score))
    opps=pd.DataFrame(child_rows["opportunities"]); orders=pd.DataFrame(child_rows["orders"]); tickets=pd.DataFrame(child_rows["tickets"])
    # Aggregate facts per lead before routing.
    result=[]
    for l in leads:
        lid=l["lead_id"]; score=scores.get(lid,0)
        lo=opps[opps.lead_id==lid] if not opps.empty else pd.DataFrame()
        od=orders[orders.lead_id==lid] if not orders.empty else pd.DataFrame()
        ti=tickets[(tickets.lead_id==lid)&(tickets.status.isin(["Open","Pending","Escalated"]))] if not tickets.empty else pd.DataFrame()
        open_opp=not lo.empty and lo.stage.isin(["Qualification","Proposal","Negotiation"]).any()
        closed_lost=not lo.empty and lo.stage.eq("Closed Lost").any()
        customer=not od.empty
        latest_order=date.fromisoformat(od.order_date.max()) if customer else None
        next_end=min([date.fromisoformat(x) for x in od.contract_end_date]) if customer else None
        days_to_renewal=(next_end-as_of_date).days if next_end else None
        high_ticket=not ti.empty and ((ti.severity=="High").any())
        any_open_ticket=not ti.empty
        # Explicit precedence: active service risk > new customer onboarding > renewal > existing customer.
        if customer and high_ticket:
            stage,team,priority,reason="Customer - At Risk","Service","P1","Open high-severity support ticket takes precedence over commercial work."
        elif customer and latest_order and (as_of_date-latest_order).days<=30:
            stage,team,priority,reason="Customer - Onboarding","Customer Success (Onboarding)","P2","Order placed within the last 30 days; prioritize activation."
        elif customer and days_to_renewal is not None and 0<=days_to_renewal<=90:
            stage,team,priority,reason="Customer - Renewal Due","Renewals","P1" if days_to_renewal<=30 else "P2",f"Contract ends in {days_to_renewal} days."
        elif customer and days_to_renewal is not None and days_to_renewal<0:
            stage,team,priority,reason="Customer - Lapsed","Win-back","P2",f"Contract ended {abs(days_to_renewal)} days ago."
        elif customer:
            stage,team,priority,reason="Customer - Active","Account Management","P3","Active customer outside the onboarding and 90-day renewal windows."
        elif open_opp:
            enterprise=(l["company_size"] or 0)>=500
            stage,team,priority,reason="Opportunity","Enterprise Sales" if enterprise else "Inside Sales","P1" if score>=60 else "P2","Open opportunity exists; routed by company size."
        elif closed_lost or l["lead_status"]=="lost":
            stage,team,priority,reason="Lost","Win-back","P3","Previously lost lead or closed-lost opportunity; eligible for win-back."
        elif l["lead_status"]=="disqualified":
            stage,team,priority,reason="Disqualified","Marketing Nurture","P3","Disqualified in source CRM; retain for low-frequency nurture, not active sales."
        elif l["lead_status"]=="qualified" or score>=60:
            enterprise=(l["company_size"] or 0)>=500
            stage,team,priority,reason="SQL","Enterprise Sales" if enterprise else "Inside Sales","P1","CRM-qualified or activity score reached the SQL threshold (60)."
        elif score>=30:
            stage,team,priority,reason="MQL","Marketing Nurture","P2","Engagement score reached the MQL threshold (30)."
        else:
            last_activity=max([date.fromisoformat(x) for x in acts[acts.lead_id==lid].activity_date],default=None) if not acts.empty else None
            dormant=(as_of_date-last_activity).days>60 if last_activity else (as_of_date-date.fromisoformat(l["created_date"])).days>90
            if dormant:
                stage,team,priority,reason="Dormant","Reactivation","P3","No qualifying engagement in 60 days (or no activity and lead older than 90 days)."
            else:
                stage,team,priority,reason="Subscriber","Marketing Nurture","P3","Known non-customer without SQL/MQL intent signals."
        result.append({**l,"lead_score":score,"lifecycle_stage":stage,"team":team,"priority":priority,
                       "routing_reason":reason,"has_open_ticket":int(any_open_ticket),"has_high_severity_open_ticket":int(high_ticket),
                       "customer_value":round(float(od.amount.sum()),2) if customer else 0.0,
                       "renewal_date":next_end.isoformat() if next_end else None,"days_to_renewal":days_to_renewal})
    final=pd.DataFrame(result)
    assert final.lead_id.is_unique and final.team.notna().all() and final.lifecycle_stage.notna().all()

    # Idempotent warehouse: rebuild transactionally from the current full extracts.
    db=ROOT/"warehouse/crm_warehouse.sqlite"; db.parent.mkdir(exist_ok=True)
    with sqlite3.connect(db) as con:
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript("""
        DROP TABLE IF EXISTS lead_lifecycle;
        DROP TABLE IF EXISTS activities; DROP TABLE IF EXISTS opportunities; DROP TABLE IF EXISTS orders; DROP TABLE IF EXISTS tickets;
        DROP TABLE IF EXISTS leads;
        CREATE TABLE leads(lead_id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,first_name TEXT,last_name TEXT,phone TEXT,company TEXT,company_size INTEGER,industry TEXT,country TEXT,source TEXT,lead_status TEXT,created_date TEXT,owner TEXT);
        CREATE TABLE activities(activity_id TEXT PRIMARY KEY,lead_id TEXT NOT NULL REFERENCES leads(lead_id),activity_type TEXT,activity_date TEXT);
        CREATE TABLE opportunities(opp_id TEXT PRIMARY KEY,lead_id TEXT NOT NULL REFERENCES leads(lead_id),stage TEXT,amount REAL,close_date TEXT);
        CREATE TABLE orders(order_id TEXT PRIMARY KEY,lead_id TEXT NOT NULL REFERENCES leads(lead_id),order_date TEXT,amount REAL,contract_end_date TEXT);
        CREATE TABLE tickets(ticket_id TEXT PRIMARY KEY,lead_id TEXT NOT NULL REFERENCES leads(lead_id),opened_date TEXT,status TEXT,severity TEXT);
        CREATE TABLE lead_lifecycle(lead_id TEXT PRIMARY KEY REFERENCES leads(lead_id),lead_score INTEGER,lifecycle_stage TEXT,team TEXT,priority TEXT,routing_reason TEXT,has_open_ticket INTEGER,has_high_severity_open_ticket INTEGER,customer_value REAL,renewal_date TEXT,days_to_renewal INTEGER,as_of_date TEXT,rule_version TEXT);
        """)
        for table, rows in [("leads",leads),("activities",child_rows["activities"]),("opportunities",child_rows["opportunities"]),("orders",child_rows["orders"]),("tickets",child_rows["tickets"])]:
            if rows: pd.DataFrame(rows).to_sql(table,con,if_exists="append",index=False)
        lf=final[["lead_id","lead_score","lifecycle_stage","team","priority","routing_reason","has_open_ticket","has_high_severity_open_ticket","customer_value","renewal_date","days_to_renewal"]].copy()
        lf["as_of_date"]=as_of; lf["rule_version"]="1.0"
        lf.to_sql("lead_lifecycle",con,if_exists="append",index=False)
        con.executescript("""
        CREATE INDEX idx_lifecycle_team_priority ON lead_lifecycle(team,priority);
        CREATE INDEX idx_orders_contract_end ON orders(contract_end_date);
        CREATE INDEX idx_tickets_status_severity ON tickets(status,severity);
        """)
    # Work queues are complete, including empty team files.
    (ROOT/"output/queues").mkdir(parents=True, exist_ok=True)
    (ROOT/"warehouse").mkdir(parents=True, exist_ok=True)
    queue_cols=["lead_id","first_name","last_name","email","company","company_size","country","source","lead_score","lifecycle_stage","priority","routing_reason","owner","renewal_date","days_to_renewal"]
    for team in TEAMS:
        q=final[final.team==team].sort_values(["priority","lead_score"],ascending=[True,False])[queue_cols]
        q.to_csv(ROOT/"output/queues"/(re.sub(r"[^a-z0-9]+","_",team.lower()).strip("_")+".csv"),index=False)
    final.to_csv(ROOT/"output/lead_lifecycle.csv",index=False)
    pd.DataFrame(rejects,columns=["entity","record_id","reason","raw_record"]).to_csv(ROOT/"output/rejects.csv",index=False)
    counts={"as_of_date":as_of,"raw_counts":{k:len(v) for k,v in raw.items()},
            "clean_counts":{"leads":len(leads),**{k:len(v) for k,v in child_rows.items()}},
            "lifecycle_leads":len(final),"rejected_records":len(rejects),"duplicate_leads_merged":dup_count}
    (ROOT/"output/run_summary.json").write_text(json.dumps(counts,indent=2))
    logging.info("load lifecycle=%d rejects=%d database=%s",len(final),len(rejects),db)
    return final, rejects

if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--as-of",default=AS_OF_DEFAULT)
    args=ap.parse_args(); run(args.as_of)
