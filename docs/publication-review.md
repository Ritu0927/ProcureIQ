# Publication review

The portfolio copy was prepared separately from the original project. The owner confirmed permission to publish the included source, aggregate results, documentation and synthetic screenshots. This repository carries no open-source license grant.

## What ships

- Application code, generic warehouse transformations, LangGraph workflows and the optional Databricks adapter and parameterized notebook sources.
- Schema-only fixture definitions, a fixture generator, fictional source pages, local tests and screenshots captured from the fictional demo.
- Aggregate evaluation numbers and hashes of the underlying withheld artifacts. The hashes identify the reviewed inputs without distributing them.
- An empty-by-default environment example and pinned local dependency manifests.

## What stays private

- Original Git metadata and filesystem state. The original repository had no refs, commits, remotes or Git objects at review time. There was no committed history to inspect for secrets. The working tree and local Git configuration were reviewed separately.
- Environment files with local settings, workspace identifiers, credentials, OAuth state, API keys and any review tokens. The original private Databricks environment file was excluded. Its values are absent from the audit report.
- Original assessment briefs, submission documents and archives, interview notes, private run evidence, spreadsheets, source exports, real document passages, reviewer logs and notebooks generated for a particular workspace.
- Real snapshots, embeddings, model weights, local review databases, caches, installed dependencies and build output. Fixture databases and optional downloaded E5 weights stay in ignored `data/`. Generated notebook imports go under ignored `databricks/import/`.

World Bank dataset terms generally use CC BY 4.0 and include attribution rules and exceptions for third-party material. Document reproduction has separate terms. Public disclosure does not establish the right to redistribute a full document or an index of its text. This release does not ship those materials. The report presents only attributed aggregate measurements from the evaluation. [Dataset terms](https://www.worldbank.org/ext/en/legal/terms-conditions/datasets) · [Document reproduction terms](https://www.worldbank.org/ext/en/legal/terms-conditions/reproduction-and-use)

The multilingual E5 model card declares MIT. The demo downloads the pinned asset revision from the original publisher only when requested and checks both asset hashes before use. Third-party packages are installed separately under their own terms. Review package obligations, including the terms applicable to PyMuPDF, before choosing any license or bundling a binary distribution. [E5 model card](https://huggingface.co/intfloat/multilingual-e5-small) · [PyMuPDF project](https://pypi.org/project/PyMuPDF/)

Before publishing, confirm that you own or have permission to share the application code, assessment-related aggregate results, documentation and synthetic screenshots, and that no employer, assessment or contractor terms prohibit disclosure. Add an open-source license only after this review, if desired.

## Dependency and secret checks

The staged-candidate file list was inspected without creating a commit. Pattern scans found no credential-shaped provider tokens, private keys, machine-specific home paths or private workspace hosts. Two email-like matches were URLs in negative tests for credential-bearing URLs. No secret values were copied from the original environment.

The portfolio copy upgrades Next.js, Pillow, pytest, LangGraph and its resolved SDK, and pins the pip bootstrap in the installation instructions. The original dependencies are untouched. The final npm production audit and audit of the installed Python demo environment reported no known vulnerabilities. The separate OCR, Spark and experimental dependency environments were not audited as installed environments. The dependency lock and frontend production build were checked on macOS with Python 3.13 and Node 24.

## Suggested GitHub listing

- Name: `ProcureIQ`
- Description: Local-first procurement intelligence workbench with reconciled DuckDB analytics, evidence-traceable retrieval and a schedule simulation.
- Topics: `procurement`, `duckdb`, `fastapi`, `nextjs`, `langgraph`, `retrieval-augmented-generation`, `data-engineering`, `entity-resolution`, `monte-carlo`, `databricks`

## Publication commands after explicit approval

From this folder, review the staged files before committing. Use a GitHub no-reply commit address if you prefer a private email address. These commands assume an available repository name and an authenticated GitHub CLI.

```sh
git status --short
git add --all
git diff --cached --stat
git diff --cached --name-only
git commit -m "Add ProcureIQ portfolio application"
gh auth login
gh repo create ProcureIQ --public --source=. --remote=origin --push \
  --description "Local-first procurement intelligence workbench with evidence-linked analytics and simulation"
gh repo edit --add-topic procurement,duckdb,fastapi,nextjs,langgraph,retrieval-augmented-generation,data-engineering,entity-resolution,monte-carlo,databricks
```

The `gh repo create` command publishes the commit to a public repository. [GitHub CLI reference](https://cli.github.com/manual/gh_repo_create)
