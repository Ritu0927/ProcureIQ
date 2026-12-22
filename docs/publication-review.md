# Publication review

The recommended setup rebuilds the public snapshot from [projected data and publisher downloads](../public_snapshot/README.md). A separate fictional demo supports testing. Screenshots in [the walkthrough](../README.md#04-product-walkthrough) show the latter, including a hypothetical planning input and a synthetic local review. The older screenshots in `docs/screenshots` depict an earlier synthetic interface.

## Scope of the review

The integration starts from the existing public repository. Its outgoing changes contain selected source, tests, reference classifications, aggregate results, documentation and nine application captures. The original research history, local review database and generated reports are outside the publication boundary. Original-source links identify evidence without bundling the source documents. Technical checks do not grant licenses or establish institutional endorsement.

## Distribution boundaries

- Include the projected Parquet files, source, generic notebook templates, fictional demo, test suite and aggregate evidence described in [evaluation notes](evaluation.md). Public-source identifiers in tests refer to evaluation cases.
- Keep local configuration, credentials, review records, source exports, full passages, models, generated databases and private verification files outside Git. The distributed document question and reviewed-passage files are empty placeholders. Geographic and sector normalization references identify their public sources in [geography_reference.json](../procureiq/geography_reference.json) and [sector_reference.json](../procureiq/sector_reference.json).
- Confirm rights to code, screenshots and aggregate results before approving an update. Review dataset and document terms separately. Check dependency licenses before bundling packages or selecting a license.

[Dataset terms](https://www.worldbank.org/ext/en/legal/terms-conditions/datasets) · [Document terms](https://www.worldbank.org/ext/en/legal/terms-conditions/reproduction-and-use) · [E5 model card](https://huggingface.co/intfloat/multilingual-e5-small) · [PyMuPDF](https://pypi.org/project/PyMuPDF/)
