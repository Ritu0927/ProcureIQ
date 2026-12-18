-- Schema-only fixture definitions. No publisher rows or frozen values.
CREATE SCHEMA IF NOT EXISTS "audit";

CREATE SCHEMA IF NOT EXISTS "bronze";

CREATE SCHEMA IF NOT EXISTS "gold";

CREATE SCHEMA IF NOT EXISTS "graph";

CREATE SCHEMA IF NOT EXISTS "quality";

CREATE SCHEMA IF NOT EXISTS "resolution";

CREATE SCHEMA IF NOT EXISTS "silver";

CREATE TABLE "audit"."link_config" (
  "algorithm_version" VARCHAR,
  "max_prior_days" INTEGER,
  "post_signing_review_days" INTEGER,
  "max_project_token_frequency" INTEGER,
  "tokens_per_contract" INTEGER,
  "candidates_per_contract" INTEGER,
  "high_threshold" DOUBLE,
  "ambiguous_threshold" DOUBLE,
  "min_score_margin" DOUBLE,
  "weight_reference" DOUBLE,
  "weight_exact_title" DOUBLE,
  "weight_token" DOUBLE,
  "weight_time" DOUBLE,
  "weight_category" DOUBLE,
  "weight_method" DOUBLE,
  "weight_notice_type" DOUBLE,
  "review_per_stratum" INTEGER
);

CREATE TABLE "audit"."quality_config" (
  "stale_days" INTEGER,
  "allocation_tolerance_usd" DOUBLE,
  "weight_completeness" DOUBLE,
  "weight_consistency" DOUBLE,
  "weight_linkage" DOUBLE,
  "weight_freshness" DOUBLE
);

CREATE TABLE "bronze"."sources" (
  "source_id" VARCHAR,
  "dataset" VARCHAR,
  "source_url" VARCHAR,
  "landing_url" VARCHAR,
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "sha256" VARCHAR,
  "bytes" BIGINT,
  "source_file" VARCHAR
);

CREATE TABLE "bronze"."table_manifest" (
  "table_name" VARCHAR,
  "source_id" VARCHAR,
  "sheet" VARCHAR,
  "publisher_banner" VARCHAR,
  "schema_version" VARCHAR,
  "bronze_ingestion_run_id" VARCHAR,
  "row_count" BIGINT,
  "parquet_path" VARCHAR
);

CREATE TABLE "gold"."contract_award_benchmarks" (
  "signing_year" BIGINT,
  "reported_fiscal_year" INTEGER,
  "region" VARCHAR,
  "country_key" VARCHAR,
  "category" VARCHAR,
  "method" VARCHAR,
  "currency" VARCHAR,
  "all_years" BIGINT,
  "all_regions" BIGINT,
  "all_countries" BIGINT,
  "all_categories" BIGINT,
  "all_methods" BIGINT,
  "signed_contract_count" BIGINT,
  "eligible_amount_count" BIGINT,
  "first_signature" DATE,
  "last_signature" DATE,
  "eligible_reported_amount_usd" DECIMAL(38,6),
  "p25_usd" DECIMAL(38,6),
  "median_usd" DECIMAL(38,6),
  "p75_usd" DECIMAL(38,6),
  "mean_information_reliability" DOUBLE
);

CREATE TABLE "gold"."current_contracts" (
  "contract_id" VARCHAR,
  "project_id" VARCHAR,
  "country_key" VARCHAR,
  "region" VARCHAR,
  "category" VARCHAR,
  "method" VARCHAR,
  "signing_date" DATE,
  "signing_year" BIGINT,
  "reported_fiscal_year" INTEGER,
  "currency" VARCHAR,
  "snapshot_date" DATE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "eligible_reported_amount_usd" DECIMAL(38,6),
  "allocation_status" VARCHAR,
  "source_allocations" BIGINT,
  "completeness" DOUBLE,
  "consistency" DOUBLE,
  "entity_linkage_reliability" DOUBLE,
  "overall_information_reliability" DOUBLE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE "gold"."data_quality_monitoring" (
  "entity_type" VARCHAR,
  "entities" BIGINT,
  "mean_completeness" DOUBLE,
  "mean_consistency" DOUBLE,
  "linkage_scored_entities" BIGINT,
  "mean_linkage_reliability" DOUBLE,
  "freshness_scored_entities" BIGINT,
  "mean_source_freshness" DOUBLE,
  "mean_information_reliability" DOUBLE
);

CREATE TABLE "gold"."entity_resolution_coverage" (
  "entity_type" VARCHAR,
  "match_status" VARCHAR,
  "entity_count" BIGINT,
  "generated_pair_count" HUGEINT,
  "retained_pair_count" HUGEINT,
  "verified_pair_count" HUGEINT
);

CREATE TABLE "gold"."legacy_signing_trends" (
  "signing_year" BIGINT,
  "reported_fiscal_year" INTEGER,
  "currency" VARCHAR,
  "legacy_award_rows" BIGINT,
  "numeric_reported_rows" BIGINT,
  "first_signature" DATE,
  "last_signature" DATE,
  "publisher_reported_amount_usd" DECIMAL(38,6),
  "mean_information_reliability" DOUBLE
);

CREATE TABLE "gold"."notice_trends" (
  "publication_month" DATE,
  "notice_type" VARCHAR,
  "region" VARCHAR,
  "country_key" VARCHAR,
  "category" VARCHAR,
  "method" VARCHAR,
  "notice_count" BIGINT,
  "same_day_deadline_count" BIGINT,
  "inverted_deadline_count" BIGINT,
  "mean_completeness" DOUBLE,
  "mean_information_reliability" DOUBLE
);

CREATE TABLE "gold"."project_procurement_profiles" (
  "project_id" VARCHAR,
  "project_name" VARCHAR,
  "current_snapshot_project_status" VARCHAR,
  "project_attributes_observed_at" TIMESTAMP WITH TIME ZONE,
  "eligible_reported_amount_usd" DECIMAL(38,6),
  "first_signature" DATE,
  "last_signature" DATE,
  "signed_contract_count" BIGINT,
  "eligible_amount_count" BIGINT,
  "notice_count" BIGINT,
  "legacy_award_count" BIGINT,
  "overall_information_reliability" DOUBLE
);

CREATE TABLE "gold"."supplier_allocation_shares" (
  "signing_year" BIGINT,
  "currency" VARCHAR,
  "supplier_id" VARCHAR,
  "allocation_rows" BIGINT,
  "distinct_contracts" BIGINT,
  "reported_share_usd" DECIMAL(38,6),
  "annual_denominator_usd" DECIMAL(38,6),
  "annual_share" DOUBLE
);

CREATE TABLE "graph"."edges" (
  "edge_id" VARCHAR,
  "from_type" VARCHAR,
  "from_id" VARCHAR,
  "predicate" VARCHAR,
  "to_type" VARCHAR,
  "to_id" VARCHAR,
  "event_date" DATE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT,
  "evidence_type" VARCHAR,
  "reviewer_evidence" VARCHAR,
  "evidence_confidence" VARCHAR
);

CREATE TABLE "graph"."node_types" (
  "node_type" VARCHAR
);

CREATE TABLE "graph"."nodes" (
  "node_type" VARCHAR,
  "entity_id" VARCHAR,
  "display_label" VARCHAR
);

CREATE TABLE "quality"."information_reliability" (
  "entity_type" VARCHAR,
  "entity_id" VARCHAR,
  "completeness" DOUBLE,
  "consistency" DOUBLE,
  "entity_linkage_reliability" DOUBLE,
  "source_freshness" DOUBLE,
  "issue_count" BIGINT,
  "overall_information_reliability" DOUBLE
);

CREATE TABLE "quality"."issues" (
  "entity_type" VARCHAR,
  "entity_id" VARCHAR,
  "rule_id" VARCHAR,
  "source_id" VARCHAR,
  "source_row" BIGINT,
  "dimension" VARCHAR,
  "recommendation" VARCHAR
);

CREATE TABLE "quality"."risk_input_availability" (
  "input" VARCHAR,
  "availability_state" VARCHAR,
  "follow_up" VARCHAR
);

CREATE TABLE "quality"."rules" (
  "rule_id" VARCHAR,
  "dimension" VARCHAR,
  "recommendation" VARCHAR
);

CREATE TABLE "resolution"."candidates" (
  "contract_id" VARCHAR,
  "notice_id" VARCHAR,
  "matching_method" VARCHAR,
  "source_publication_date" DATE,
  "signing_date" DATE,
  "notice_phase" VARCHAR,
  "lag_days" BIGINT,
  "reference_score" INTEGER,
  "exact_title_score" INTEGER,
  "token_score" DOUBLE,
  "temporal_score" DOUBLE,
  "category_score" INTEGER,
  "method_score" INTEGER,
  "notice_type_score" DECIMAL(3,2),
  "shared_references" VARCHAR[],
  "category_conflict" BOOLEAN,
  "method_conflict" BOOLEAN,
  "unsuitable_notice_type" BOOLEAN,
  "incompatible_date" BOOLEAN,
  "disqualifier" BOOLEAN,
  "combined_score" DOUBLE,
  "candidate_rank" BIGINT,
  "generated_candidate_count" BIGINT,
  "next_eligible_score" DOUBLE,
  "algorithm_status" VARCHAR,
  "decision_evidence" VARCHAR
);

CREATE TABLE "resolution"."contract_coverage" (
  "contract_id" VARCHAR,
  "retained_candidates" BIGINT,
  "generated_candidates" BIGINT,
  "verified_matches" BIGINT,
  "match_status" VARCHAR
);

CREATE TABLE "resolution"."entity_links" (
  "contract_id" VARCHAR,
  "notice_id" VARCHAR,
  "matching_method" VARCHAR,
  "reference_score" INTEGER,
  "exact_title_score" INTEGER,
  "token_score" DOUBLE,
  "temporal_score" DOUBLE,
  "category_score" INTEGER,
  "method_score" INTEGER,
  "notice_type_score" DECIMAL(12,2),
  "combined_score" DOUBLE,
  "shared_references" VARCHAR[],
  "lag_days" BIGINT,
  "notice_phase" VARCHAR,
  "category_conflict" INTEGER,
  "method_conflict" INTEGER,
  "decision_evidence" VARCHAR,
  "candidate_rank" BIGINT,
  "generated_candidate_count" BIGINT,
  "match_status" VARCHAR,
  "verification_status" VARCHAR,
  "reviewer" VARCHAR,
  "evidence_reference" VARCHAR,
  "reviewed_at" TIMESTAMP WITH TIME ZONE,
  "algorithm_version" VARCHAR,
  "processed_at" TIMESTAMP WITH TIME ZONE,
  "contract_source_id" VARCHAR,
  "contract_source_row" BIGINT,
  "notice_source_id" VARCHAR,
  "notice_source_row" BIGINT
);

CREATE TABLE "resolution"."notice_coverage" (
  "notice_id" VARCHAR,
  "retained_candidates" BIGINT,
  "verified_matches" BIGINT,
  "candidate_contracts" BIGINT,
  "match_status" VARCHAR
);

CREATE TABLE "resolution"."reviews" (
  "contract_id" VARCHAR,
  "notice_id" VARCHAR,
  "decision" VARCHAR,
  "reviewer" VARCHAR,
  "evidence_reference" VARCHAR,
  "reviewed_at" TIMESTAMP WITH TIME ZONE
);

CREATE TABLE "silver"."contract_suppliers" (
  "contract_id" VARCHAR,
  "supplier_id" VARCHAR,
  "supplier_id_raw" VARCHAR,
  "supplier_name_raw" VARCHAR,
  "supplier_name" VARCHAR,
  "supplier_country_raw" VARCHAR,
  "supplier_country_code_raw" VARCHAR,
  "supplier_country_key" VARCHAR,
  "amount_raw" VARCHAR,
  "amount_usd" DECIMAL(30,6),
  "amount_state" VARCHAR,
  "currency" VARCHAR,
  "event_date" DATE,
  "snapshot_date" DATE,
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE "silver"."contracts" (
  "contract_id" VARCHAR,
  "contract_number_raw" VARCHAR,
  "project_id" VARCHAR,
  "project_id_raw" VARCHAR,
  "reference_raw" VARCHAR,
  "reference" VARCHAR,
  "description_raw" VARCHAR,
  "title" VARCHAR,
  "category_raw" VARCHAR,
  "category" VARCHAR,
  "method_raw" VARCHAR,
  "method" VARCHAR,
  "country_raw" VARCHAR,
  "country_code_raw" VARCHAR,
  "country_key" VARCHAR,
  "region_raw" VARCHAR,
  "region" VARCHAR,
  "signing_date_raw" VARCHAR,
  "signing_date" DATE,
  "event_date" DATE,
  "snapshot_date_raw" VARCHAR,
  "snapshot_date" DATE,
  "reported_fiscal_year" INTEGER,
  "currency" VARCHAR,
  "source_allocations" BIGINT,
  "contract_versions" BIGINT,
  "classification_versions" BIGINT,
  "project_count" BIGINT,
  "allocation_rows" BIGINT,
  "numeric_allocations" BIGINT,
  "published_allocation_sum_usd" DECIMAL(38,6),
  "share_spread_usd" DECIMAL(31,6),
  "negative_allocations" BIGINT,
  "allocation_status" VARCHAR,
  "eligible_reported_amount_usd" DECIMAL(38,6),
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE "silver"."countries" (
  "country_key" VARCHAR,
  "wbg_code" VARCHAR,
  "reported_names" VARCHAR[],
  "observation_count" BIGINT
);

CREATE TABLE "silver"."legacy_contract_awards" (
  "legacy_award_id" VARCHAR,
  "contract_number_raw" VARCHAR,
  "project_id_raw" VARCHAR,
  "project_id" VARCHAR,
  "reference_raw" VARCHAR,
  "description_raw" VARCHAR,
  "supplier_name_raw" VARCHAR,
  "supplier_name" VARCHAR,
  "supplier_country_raw" VARCHAR,
  "category_raw" VARCHAR,
  "category" VARCHAR,
  "method_raw" VARCHAR,
  "method" VARCHAR,
  "country_raw" VARCHAR,
  "country_key" VARCHAR,
  "region_raw" VARCHAR,
  "region" VARCHAR,
  "signing_date_raw" VARCHAR,
  "signing_date" DATE,
  "event_date" DATE,
  "snapshot_date_raw" VARCHAR,
  "snapshot_date" DATE,
  "reported_fiscal_year" INTEGER,
  "amount_raw" VARCHAR,
  "reported_amount_usd" DECIMAL(30,6),
  "amount_state" VARCHAR,
  "currency" VARCHAR,
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE "silver"."notices" (
  "notice_id" VARCHAR,
  "notice_id_raw" VARCHAR,
  "notice_url" VARCHAR,
  "notice_type_raw" VARCHAR,
  "notice_type" VARCHAR,
  "project_id_raw" VARCHAR,
  "project_id" VARCHAR,
  "description_raw" VARCHAR,
  "title" VARCHAR,
  "category_raw" VARCHAR,
  "category" VARCHAR,
  "method_raw" VARCHAR,
  "method" VARCHAR,
  "country_code_raw" VARCHAR,
  "country_raw" VARCHAR,
  "country_key" VARCHAR,
  "region_raw" VARCHAR,
  "region" VARCHAR,
  "publication_date_raw" VARCHAR,
  "source_publication_date" DATE,
  "deadline_raw" VARCHAR,
  "deadline" DATE,
  "event_date" DATE,
  "publication_fiscal_year" INTEGER,
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE "silver"."procurement_categories" (
  "category" VARCHAR,
  "reported_labels" VARCHAR[]
);

CREATE TABLE "silver"."procurement_methods" (
  "method" VARCHAR,
  "reported_labels" VARCHAR[]
);

CREATE TABLE "silver"."projects" (
  "project_id" VARCHAR,
  "project_id_raw" VARCHAR,
  "project_name" VARCHAR,
  "status" VARCHAR,
  "country_raw" VARCHAR,
  "country_key" VARCHAR,
  "region_raw" VARCHAR,
  "region" VARCHAR,
  "board_date_raw" VARCHAR,
  "event_date" DATE,
  "publication_date_raw" VARCHAR,
  "source_publication_date" DATE,
  "effective_date_raw" VARCHAR,
  "effective_date" DATE,
  "closing_date_raw" VARCHAR,
  "reported_closing_date" DATE,
  "update_date_raw" VARCHAR,
  "record_update_date" DATE,
  "snapshot_date" DATE,
  "board_date_state" VARCHAR,
  "record_update_state" VARCHAR,
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE "silver"."quarantine" (
  "table_name" VARCHAR,
  "source_id" VARCHAR,
  "source_row" BIGINT,
  "entity_id" VARCHAR,
  "reason" VARCHAR
);

CREATE TABLE "silver"."source_provenance" (
  "source_id" VARCHAR,
  "dataset" VARCHAR,
  "source_url" VARCHAR,
  "landing_url" VARCHAR,
  "retrieval_at" TIMESTAMP WITH TIME ZONE,
  "sha256" VARCHAR,
  "bytes" BIGINT,
  "source_file" VARCHAR,
  "table_name" VARCHAR,
  "sheet" VARCHAR,
  "publisher_banner" VARCHAR,
  "schema_version" VARCHAR,
  "bronze_ingestion_run_id" VARCHAR,
  "row_count" BIGINT
);

CREATE TABLE "silver"."suppliers" (
  "supplier_id" VARCHAR,
  "normalized_name_example" VARCHAR,
  "observed_name_count" BIGINT,
  "observed_country_count" BIGINT,
  "allocation_rows" BIGINT,
  "known_at" TIMESTAMP WITH TIME ZONE
);

CREATE TABLE "silver"."temporal_metadata" (
  "entity_type" VARCHAR,
  "entity_id" VARCHAR,
  "event_date" DATE,
  "event_type" VARCHAR,
  "source_publication_date" DATE,
  "source_retrieval_at" TIMESTAMP WITH TIME ZONE,
  "record_update_date" DATE,
  "effective_date" DATE,
  "snapshot_date" DATE,
  "known_at" TIMESTAMP WITH TIME ZONE,
  "source_id" VARCHAR,
  "source_row" BIGINT
);

CREATE TABLE silver.project_sectors (project_id VARCHAR, sector VARCHAR, source_id VARCHAR, major_sector_raw VARCHAR, sector_raw VARCHAR);
