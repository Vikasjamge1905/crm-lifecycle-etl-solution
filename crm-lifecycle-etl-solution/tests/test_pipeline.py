import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sqlite3
import pandas as pd

from src import pipeline

class CleaningTests(unittest.TestCase):
    def test_date_formats(self):
        self.assertEqual(str(pipeline.parse_date("2026-11-16")), "2026-11-16")
        self.assertEqual(str(pipeline.parse_date("16/11/2026")), "2026-11-16")
        self.assertEqual(str(pipeline.parse_date("16-Nov-2026")), "2026-11-16")
        self.assertIsNone(pipeline.parse_date("not-a-date"))

    def test_amount_and_country(self):
        self.assertEqual(pipeline.parse_amount("$60,000"), 60000.0)
        self.assertIsNone(pipeline.parse_amount("n/a"))
        self.assertEqual(pipeline.norm_country("us"), "United States")

class PipelineIntegrationTests(unittest.TestCase):
    def test_routing_integrity_and_idempotence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            shutil.copytree(pipeline.ROOT/"data",root/"data")
            with patch.object(pipeline,"ROOT",root):
                first,_=pipeline.run("2026-11-16")
                db=root/"warehouse/crm_warehouse.sqlite"
                with sqlite3.connect(db) as con:
                    before=con.execute("select count(*) from lead_lifecycle").fetchone()[0]
                    self.assertEqual(before,len(first))
                    self.assertEqual(con.execute("select count(*) from leads").fetchone()[0],before)
                    self.assertEqual(con.execute("select count(*) from lead_lifecycle where team is null or lifecycle_stage is null").fetchone()[0],0)
                    # All clean child foreign keys resolve.
                    for table in ["activities","opportunities","orders","tickets"]:
                        self.assertEqual(con.execute(f"select count(*) from {table} c left join leads l using(lead_id) where l.lead_id is null").fetchone()[0],0)
                second,_=pipeline.run("2026-11-16")
                with sqlite3.connect(db) as con:
                    after=con.execute("select count(*) from lead_lifecycle").fetchone()[0]
                self.assertEqual(before,after)
                self.assertTrue((root/"output/rejects.csv").exists())
                self.assertEqual(len(list((root/"output/queues").glob("*.csv"))),len(pipeline.TEAMS))
                self.assertEqual(set(first.team),set(second.team))

if __name__=="__main__":
    unittest.main()
