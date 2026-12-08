"""Local release and connector boundary checks, with no workspace access."""
import json
import os
from pathlib import Path
import unittest
import runpy
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from procureiq.copilot.lakehouse import DatabricksAnalytics
from procureiq.lakehouse_verify import run


class NotebookPackageTests(unittest.TestCase):
    def test_job_order_and_import_format(self):
        root=Path.cwd()
        job=json.loads((root/"databricks/jobs/phase6b.json").read_text())
        self.assertNotIn("schedule",job)
        self.assertEqual(job["max_concurrent_runs"],1)
        self.assertEqual([task["task_key"] for task in job["tasks"]],
                         ["bronze","silver","gold","quality","evidence","validation"])
        for previous,task in zip(job["tasks"],job["tasks"][1:]):
            self.assertEqual(task["depends_on"],[{"task_key":previous["task_key"]}])
        with TemporaryDirectory() as temp:
            copy = Path(temp) / "databricks"
            shutil.copytree(root / "databricks", copy)
            runpy.run_path(str(copy / "build_notebooks.py"))
            notebooks = list((copy / "import").glob("*.py"))
            self.assertEqual(len(notebooks), 8)
            for p in notebooks:
                body = p.read_text()
                self.assertTrue(body.startswith("# Databricks notebook source\n"))
                self.assertNotIn("# MAGIC %run", body)
                compile(body, str(p), "exec")

    def test_connector_keeps_bound_filters_and_rejects_writes(self):
        class Client:
            def execute(self,query,params):
                self.query,self.params=query,params
        client=Client()
        cursor=DatabricksAnalytics.Cursor(client,{"gold":"`main`.`piq_gold`"})
        params=["' OR 1=1 --"]
        cursor.execute("SELECT signing_year::VARCHAR FROM gold.current_contracts WHERE region=?",params)
        self.assertEqual(client.params,params)
        self.assertIn("`main`.`piq_gold`.current_contracts",client.query)
        self.assertNotIn(params[0],client.query)
        with self.assertRaises(ValueError):
            cursor.execute("DELETE FROM gold.current_contracts",[])


@unittest.skipUnless(os.getenv("PROCUREIQ_LAKEHOUSE_TEST"),"requires package export")
class FrozenMigrationTests(unittest.TestCase):
    def test_frozen_pilot_checks(self):
        root=Path.cwd()
        result=run(root)
        self.assertEqual(result["failures"],[])
        self.assertEqual(result["metrics"]["held_contracts"],"1822")
        self.assertEqual(result["metrics"]["high_confidence_candidates"],"18503")
        self.assertEqual(result["metrics"]["blocking_misses"],"1993")
        self.assertEqual(result["metrics"]["notice_inversions"],"991")
        self.assertEqual(result["metrics"]["verified_links"],"0")
        with ZipFile(root/"data/databricks/procureiq-notebooks.zip") as archive:
            self.assertEqual(len(archive.namelist()),8)
            self.assertIsNone(archive.testzip())
