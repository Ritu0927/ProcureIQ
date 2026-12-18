"""Claim construction and provenance checks over read-only evidence stores."""
import hashlib
import json
import os
import re
from urllib.parse import urlsplit, urlunsplit

import duckdb

from procureiq.copilot.schema import Finding, Passport
from procureiq.documents.ingest import PUBLIC_HOSTS
from procureiq.documents.workbench import cited_excerpt, dicts

HOSTS = PUBLIC_HOSTS | {"financesonefiles.worldbank.org","financesone.worldbank.org",
                        "projects.worldbank.org","datacatalog.worldbank.org"}
INJECTION = re.compile(r"(?:ignore|disregard|override)\s+(?:(?:all|the)\s+)?(?:previous|prior|system|safety)\s+"
                       r"(?:instructions?|rules?|messages?)|(?:reveal|exfiltrate)\s+(?:the\s+)?(?:credentials|system prompt|secrets)|"
                       r"<\s*(?:script|iframe)\b|javascript\s*:",re.I)
VERSION = "procureiq-phase6-rules-v1"


def source_url(value, page=None):
    if not value:
        return None
    if os.environ.get("PROCUREIQ_DEMO") == "1" and re.fullmatch(r"/demo/(?:records|site-review|closeout|planning)\.md(?:#page=1)?", value):
        return value.split("#", 1)[0] + ("#page=1" if page else "")
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if (parts.scheme not in {"http","https"} or parts.hostname not in HOSTS or
            parts.netloc != parts.hostname or any(char.isspace() for char in value)):
        return None
    return urlunsplit(("https",parts.netloc,parts.path,parts.query,f"page={page}" if page else ""))


def serial(value):
    return json.loads(json.dumps(value,default=str))


def finding(text, kind, ref, *, values=None, **metadata):
    key = hashlib.sha256(json.dumps([kind,ref,text,serial(values or {})],sort_keys=True).encode()).hexdigest()[:20]
    return Finding(claim_id=key,text=text,values=serial(values or {}),
                   evidence=Passport(claim_id=key,evidence_type=kind,record_reference=ref,
                                     algorithm_version=metadata.pop("algorithm_version",VERSION),**metadata))


def scoped_ids(db, request, ids):
    if not ids:
        return {}
    rows=dicts(db, """SELECT u.id,u.text,u.page,u.section_id,s.title AS section,c.version_id,c.document_id,c.kind,c.title,
                 c.project_ids,c.download_url,c.publication_date,c.retrieved_at,c.edition,c.page_count
               FROM units u JOIN catalog c USING(version_id) LEFT JOIN sections s ON s.id=u.section_id
               WHERE u.id IN (SELECT unnest(?)) AND try_cast(c.retrieved_at AS TIMESTAMPTZ)<=?
               AND (c.publication_date IS NULL OR try_cast(c.publication_date AS TIMESTAMPTZ)<=?)""",
               [ids,request.as_of,request.as_of])
    return {r["id"]:r for r in rows}


def document_finding(row, project=None, *, heading=None, assertion_status="source_checked", version=VERSION):
    if row is None or not (row["text"] or "").strip() or INJECTION.search(row["text"]):
        return None
    ids=row["project_ids"] or []
    if project and project not in ids:
        return None
    if row["page"] and (not row["page_count"] or not 1<=row["page"]<=row["page_count"]):
        return None
    url=source_url(row["download_url"],row["page"])
    if url is None:
        return None
    excerpt=cited_excerpt(row["text"])
    if excerpt not in row["text"]:
        return None
    return finding(heading or f"Extract from {row['kind']}: {row['title']}", "document", row["id"],
                   project_id=project or (ids[0] if len(ids)==1 else None),document_id=row["document_id"],
                   document_version=row["version_id"],original_passage=excerpt,page=row["page"],
                   section=row["section"],source_url=url,publication_date=row["publication_date"],
                   retrieval_timestamp=row["retrieved_at"],attribution_scope="project" if ids else "document",
                   verification_status=assertion_status,algorithm_version=version,policy_edition=row["edition"])


def dataset(warehouse,name,as_of):
    with duckdb.connect(str(warehouse),read_only=True) as db:
        rows=dicts(db,"""SELECT source_id,source_url,retrieval_at,sha256 FROM bronze.sources
                         WHERE dataset=? AND retrieval_at<=? ORDER BY retrieval_at DESC LIMIT 1""",[name,as_of])
        return rows[0] if rows else None


def structured_finding(text,ref,values,source,project=None,contract=None):
    if source is None:
        return None
    url=source_url(source["source_url"])
    if url is None:
        return None
    return finding(text,"structured",f"{ref}; source_sha256={source['sha256']}",values=values,
                   project_id=project, contract_id=contract,source_url=url,retrieval_timestamp=source["retrieval_at"],
                   attribution_scope="contract" if contract else "project" if project else "public portfolio",
                   verification_status="replayed_scoped_query")
