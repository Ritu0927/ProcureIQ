"""Build self-contained Databricks SOURCE imports with a widget cell in each notebook."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
source = root/"notebooks"
output = root/"import"
output.mkdir(exist_ok=True)
shared = (source/"00_common.py").read_text().strip()
for notebook in sorted(source.glob("*.py")):
    if notebook.name=="00_common.py":
        continue
    code=notebook.read_text()
    shared_marker="# Databricks notebook source\n# MAGIC %run ./00_common"
    if not code.startswith(shared_marker):
        raise ValueError(f"Missing shared notebook marker in {notebook.name}")
    path=output/notebook.name
    path.write_text(code.replace(shared_marker,shared,1))
    compile(path.read_text(),str(path),"exec")

(root.parent/"data/databricks").mkdir(parents=True,exist_ok=True)
with ZipFile(root.parent/"data/databricks/procureiq-notebooks.zip","w",ZIP_DEFLATED) as archive:
    for path in sorted(output.glob("*.py")):
        archive.write(path,path.name)
