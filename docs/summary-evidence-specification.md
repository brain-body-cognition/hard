# Summary evidence specification

HaRD schema 0.3.0 includes the eight result relations described here. The [installed machine-readable contract](../src/hard_data/data/contract.json) is authoritative for fields, types and constraints; this guide explains their scientific meaning. For writing results and selecting values for manuscripts, see [Analysis and reporting](shared-analysis-results.md).

## The scientific problem

Imagine searching the literature on whether spacing exposures improves word learning. One experiment shares trial-level responses. A second publishes paired condition means and a correlation. Another reports a signed *t* test, with neither a correlation nor a standard deviation. A fourth reports only “p < .05”. These are different observations of a scientific effect, not four different kinds of study that require four archive formats.

The archive should preserve the evidence actually supplied. A researcher can then ask which studies share a target comparison, which estimates have comparable units, what statistical information is available, and which observations are dependent. A model may combine incomplete information with defensible assumptions, but those assumptions must not become facts in the archive.

This is why the basic summary record is a **result**, linked to a study, analysis sample, measurement and, when known, the target contrast. Its statistics preserve reported or calculated quantities in the units and uncertainty forms actually used. A condition summary additionally records the means, dispersions, counts and covariance of the cells from which effects may be estimated. No mandatory standardised effect size is imposed.

An archive can contain only raw observations, only summaries from papers, or both. When raw data are available, a recalculated result is linked to its input observations and to the corresponding reported result; the two are not independent replications. The distinction is between representations of evidence, not between archives.

## 1. What belongs where

```mermaid
erDiagram
    STUDIES ||--o{ EXPERIMENTS : contains
    STUDIES ||--o{ SAMPLES : defines
    STUDIES ||--o{ CONTRASTS : investigates
    EXPERIMENTS ||--o{ CONDITIONS : defines
    CONDITIONS ||--o{ CONDITION_LEVELS : has
    FACTOR_LEVELS ||--o{ CONDITION_LEVELS : associates
    FACTORS ||--o{ FACTOR_LEVELS : defines
    CONTRASTS ||--o{ CONTRAST_TERMS : weights
    CONDITIONS o|--o{ CONTRAST_TERMS : identifies
    MEASUREMENTS ||--o{ CONTRASTS : targets
    MEASUREMENTS ||--o{ RESULTS : measures
    SAMPLES ||--o{ RESULTS : analysed
    CONTRASTS o|--o{ RESULTS : targets
    RESULTS ||--o{ RESULT_STATISTICS : contains
    RESULTS ||--o{ CONDITION_MOMENTS : summarises
    CONDITIONS o|--o{ CONDITION_MOMENTS : identifies
    SAMPLES ||--o{ CONDITION_MOMENTS : contributes
    CONDITION_MOMENTS ||--o{ CONDITION_COVARIANCES : endpoint_a
    CONDITION_MOMENTS ||--o{ CONDITION_COVARIANCES : endpoint_b
    RESULTS ||--o{ RESULT_LINKS : source
    RESULTS ||--o{ RESULT_LINKS : target
    RESULT_STATISTICS ||--o{ RESULT_COVARIANCES : endpoint_a
    RESULT_STATISTICS ||--o{ RESULT_COVARIANCES : endpoint_b
```

**Context is shared, not duplicated.** The existing HaRD studies, samples, sources, experiments, measurements, conditions, factors, factor levels, sample links, observation contexts and provenance relations apply directly. A sample is the actual population subset used in a result, not a publication, arm, trial count or dataset version. Source records identify the paper and precise artefact. An experiment is optional for a descriptive survey result. A sample can exist with a documented count but without identified participants.

**A target is distinct from a numerical estimate.** A contrast specifies the measurement, the scientific difference or association and its orientation. A result is one estimate or statistical analysis of that target in one actual sample, under an identified analysis and measurement scale. Variants such as adjusted and unadjusted estimates or raw-scale and standardised estimates are separate results. They share a contrast when the scientific target is indeed the same, and are linked when they use the same underlying evidence. Multiple statistics supporting the same result belong to that result. An omnibus test is a result without an invented signed effect.

**Descriptive cell summaries deserve their own identity.** Four cell means and their covariance can support more than one contrast. Store the ordered cells once under a descriptive result with result_type = condition_summary; link the effects that use those cells to that result. Do not copy the same cell summaries onto every main effect and interaction. A result may have no cells when only an effect or test is reported. For an ordinary one-group mean with no condition, the scalar mean and dispersion may simply be result statistics. A model-adjusted coefficient is not assumed to be the difference of marginal cell means.

## 2. Worked examples

The first four are constructed illustrations, followed by a real summary-literature example and a synthetic result-writing demonstration.

### A. Same scientific comparison, two experimental designs

Suppose an arithmetic task compares response time in easy and difficult conditions. Let the effect be difficult minus easy, in milliseconds.

| Quantity | Between-participant experiment | Within-participant experiment |
|---|---:|---:|
| Easy mean / SD | 520 / 80 ms | 520 / 80 ms |
| Difficult mean / SD | 550 / 80 ms | 550 / 80 ms |
| Independent participants | 40 + 40 | 40 in both cells |
| Within-person correlation | Not applicable | .80 |
| Mean difference | 30 ms | 30 ms |
| SE of difference | 17.89 ms | 8.00 ms |
| Outcome-SD standardised difference | .375 | .375 |
| Paired difference-SD standardised difference | Not applicable | .593 |

The conditions, weights (+1 difficult, −1 easy) and measurement definition capture the question. The sample and assignment structure captures how it was tested. The within-participant covariance belongs to the cell summary, not to an invented correlation for the independent groups. In the paired design SD of differences is approximately 50.60 ms, so the paired standardised difference based on that SD is approximately .593. That is a different metric from the outcome-SD standardised estimate .375; both may be recorded if reported, but never pooled as if identical. The precision difference follows from the design, not from a larger phenomenon. These examples assume equal condition variances, independent people, and no change in the scientific effect due to design. The same units alone cannot establish those assumptions. [Morris & DeShon (2002)](https://doi.org/10.1037/1082-989X.7.1.105) give the conditions for combining independent-groups and repeated-measures results: a common metric, the same target effect and design-appropriate sampling variances.

### B. A 2 × 2 interaction

Consider target names A1B1, A1B2, A2B1, A2B2, ordered explicitly, with response-time cell means 500, 540, 520, 590 ms. The contrast terms +1, −1, −1, +1 produce a difference of differences of 30 ms. Factors A and B have their own documented within/between roles, and condition_levels links each cell to its two levels. In a fully repeated design the four cells of one complete participant sample have six distinct off-diagonal covariances plus four variances. Their covariance matrix determines precision of the contrast, not a single correlation asserted for the whole design. In a mixed design, the cells map to the actual group samples; groups documented as disjoint have no shared-participant covariance.

The same condition summary can also support the main effects (weights −.5, −.5, +.5, +.5 for A), without duplicating cells. Preserve the paper's actual model parameterisation if it instead reports a regression coefficient or F-test. A two-df omnibus F provides a test of more than one direction; it does not identify the signed 30 ms interaction.

### C. A paper with incomplete statistical information

Suppose one paper reports only “t(23) = 2.1” from a paired test and says the difficult condition was slower. Archive the signed t, denominator df, direction, test method, exact source location and existing paired-design metadata. If the reported analysed sample is 24, store that separately as an actual participant count. If the sample count is not reported, leave it unknown rather than silently calculate N from df. A model may infer the likely connection under explicitly stated test assumptions. The outcome SD and within-person correlation are absent, not zero. A paired d_z could be derived if the necessary inputs and assumptions are established, whereas d_av is not exactly identified without the relevant scale information.

A second report says “p < .05” and does not give a direction, df or test method. Store the p threshold and operator lt, the original text and the source. A third report says only “n.s.”. Preserve that text and its censoring status; do not pretend it means p = .05 or p > .05 if the threshold was not stated. A confidence bound is not a p-value bound. The downstream model decides whether compatible information is sufficient for an interval likelihood or whether the original report cannot identify a signed effect.

### D. A source-reported estimate and our recalculation

Suppose the paper reports a mean difference of 30 ms (SE 8 ms). A reanalysis of the original trials yields 28 ms (SE 8.5 ms) after using a different exclusion rule. Record two results with source versus derivation provenance, the same contrast, actual analytic sample/selection, and a directional recalculation or alternative_analysis relationship. The source value remains intact. The new result does not revise the paper retrospectively and must not be counted as a second independent study. The same principle applies when a single study is described in several publications; see [Cochrane Handbook, chapter 5, §5.2.1](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-05). If later a source erratum replaces a value, preserve both versions and a correction relationship supported by that source. Corrections to extraction (a misread table) are likewise traceable to the original assertion.

### E. A real mixed-design summary literature

The [GenMA MetaLab example](https://github.com/brain-body-cognition/GenMA/blob/main/examples/metalab_tutorial/studies.csv) contains an independent-group comparison from Cooper & Aslin (1994), signed t = .57, df = 18, effective n = 5, and a paired comparison from Droucker et al. (2013), signed t = 1.44, df = 21, n = 22 and a reconstructed sample sensitivity ratio .94. These are values in the existing extraction, not independently re-extracted primary statistics. HaRD can keep the original study's design, reported test and documented cell statistics where available. When an effective sample size or sensitivity ratio is actually reported, HaRD can preserve it as a documented quantity. GenMA normally computes model-specific sensitivity information from the relevant HaRD records internally; such intermediate calculations need not be stored merely to satisfy a software input format. The extraction table itself is a pinned source artefact, not a substitute for eventual paper/table provenance. If a ratio is supplied without the condition moments needed to reconstruct it, retain the quantity with its documented definition and source, not invented moments. GenMA's existing extraction CSV illustrates the evidence that must survive, not a second target schema. The intended interface is one canonical HaRD evidence contract: GenMA reads these relations directly and constructs its likelihood from available tests, design, moments and covariance. Conventional analyses can query the same records.

### F. A calculated result

The [paired example](shared-analysis-results.md) calculates a score difference of 2.33 points (SE 0.42) for six participants observed in two conditions. Both conditions share the same six-person analysis sample. The condition summaries retain the means, SDs and covariance; the paired contrast retains its direction, estimate, SE, test and confidence interval. The derivation identifies the input CSV and calculation rather than replacing the observations. These data are invented for teaching.

## 3. Representation contract

The [installed machine-readable contract](../src/hard_data/data/contract.json) provides the exact field names, Arrow types, keys and foreign-key relationships. The [generated data dictionary](data-dictionary.md) describes each installed relation. The scientific conditions below explain the meaning of these structures.

The physical types are unchanged from the existing HaRD specification: S = Arrow string; L = large_string for canonical JSON or substantial text; I = int64; F = float64; B = bool; T = UTC microsecond timestamp. PK columns and fields marked ! are non-null; unmarked fields nullable. FKs are validated by archive construction, not by Parquet itself. Numeric missingness is null. Use the executable contract for exact installed fields; the following describes their scientific roles.

### 3.1 Reuse shared context

The existing study, experiment, sample and measurement relations retain their documented identities. Use tasks, factors, factor_levels, conditions, condition_levels and assignments exactly as defined by the [installed HaRD contract](../src/hard_data/data/contract.json). The scientific measurement (e.g. correct-item participant mean) and its unit, aggregation grain, transformation and source mapping must be documented in measurements. Use sample_links and sample_members for overlap where supported by evidence. Never create synthetic participant rows to make a summary-only study resemble a raw-data study.

### 3.2 Contrast, result and statistics

| Relation and grain | Columns and types |
|---|---|
| contrasts — one signed target comparison or documented association/omnibus target | contrast_id S PK; study_id S FK!; experiment_id S FK; measurement_id S FK!; contrast_name S!; estimand L; orientation L; reference_scale S; contrast_type S!; model_description L; model_source_id S FK |
| contrast_terms — one ordered term of one contrast | contrast_id S FK; term_order I; term_label S!; coefficient F; condition_id S FK; model_term S; PK(contrast_id,term_order) |
| results — one source or derived analysis/result at a specified sample, target, measurement and result scale | result_id S PK; measurement_id S FK!; sample_id S FK!; contrast_id S FK; condition_id S FK; timepoint L; result_type S!; estimation_parameter S; estimate_scale S; standardization L; model_description L; test_method S; observed_direction I; result_source_id S FK; source_locator L; locator_unavailable_reason S; derivation_id S FK; notes L |
| result_statistics — one reported or computed statistical quantity supporting a result | statistic_id S PK; result_id S FK!; statistic_type S!; value F; unit S; lower F; upper F; interval_level F; interval_type S; operator S; sidedness S; df_num F; df_den F; original_report L; count_unit S; assertion_id S FK; derivation_id S FK |

**Interpretation.** contrast_type is cell_mean, model_term, association, omnibus, descriptive, other or unknown. Terms retain signs, order and exact condition identity; a term may reference a condition or a documented model parameter, not silently conflate the two. Coefficients allowed null if unreported. A single-row term vector represents a scalar linear contrast. An omnibus multidimensional matrix remains in a referenced native model artefact, not forced into a scalar term list. A fractional weight represented exactly in the native BIDS model remains preserved there. The contrast's reference_scale describes the intended scientific target; result estimation_parameter and estimate_scale describe the actual statistic's metric (e.g. mean difference, standardized mean difference, odds ratio, log odds ratio, correlation, slope or descriptive). standardization gives the precise reference and correction convention where relevant. For mixed standardisations, create different results, not different columns pretending all standardized numbers are the same. A contrast can be absent for a pure descriptive mean when no comparative target exists.

result_type is effect, association, descriptive, condition_summary, test_only, or other. Source-backed entries require a pinned result_source_id and locator or explicitly recorded locator-unavailable reason. Archive-computed entries require derivation_id. A result can use a reported estimate and a calculated SE at the **statistic** level, each with its own lineage. Source-derived (author-calculated) is still source-reported for the archive's analytic lineage, marked as such in field provenance. observed_direction records the source-evidenced or derived sign in the contrast's defined orientation (+1, 0, −1 or null); it is distinct from sidedness and does not follow from a p-value. A known test_method (e.g. paired t, Welch t, pooled t, regression Wald test) is essential when a statistic is used to reconstruct another. Do not infer it solely from the statistic's name.

statistic_type uses a bounded vocabulary of quantities in ordinary statistical discourse: estimate, mean, median, sd, variance, se, n, effective_n, event_count, exposure_time, sum, sum_of_squares, t, f, z, chi_square, p, r, confidence_interval, credible_interval, prediction_interval, iqr, range, bayes_factor, likelihood_ratio, other. Extend when an actual new evidence type requires it; retain original_report for exact source expression. An n or event count must be a nonnegative integral value when counting real units. effective_n is not an observed participant count. count_unit identifies participants, clusters, trials, items or documented unit; an unlabelled count remains unclassified rather than assumed to represent independent people. Units describe the statistic itself; a raw difference and a standardized difference in the same comparison have different units/standardization. For interval summaries, lower/upper and interval_level/interval_type give the actual interval semantics; one-sided bounds are permitted. Operator eq, lt, le, gt, ge denotes the relationship to the recorded value. Use eq for a reported/calculated numerical point (which may be rounded), not a probability interval; unknown threshold remains null. p and r have their usual domains. Degrees of freedom apply to the stated test and can be fractional. If a result contains alternative inferential test specifications or estimates, use different result rows to avoid ambiguous pairings. Rounding and inequality in the original report survive extraction even if a numerical value is parsed.

### 3.3 Coherent cell summaries and dependence

| Relation and grain | Columns and types |
|---|---|
| condition_moments — one actual sample/cell/measurement inside a joint descriptive result | moment_id S PK; result_id S FK!; sample_id S FK!; condition_id S FK; cell_order I!; cell_label S; n I; count_unit S; mean F; sd F; unit S; event_count I; exposure_time F; exposure_unit S; UNIQUE(result_id,cell_order) |
| condition_covariances — one specific kind of covariance/correlation between a pair of moments in a joint cell summary | covariance_id S PK; moment_id_a S FK!; moment_id_b S FK!; covariance_type S!; statistic_type S!; value F; unit S; n_pair I; count_unit S; assertion_id S FK; derivation_id S FK; UNIQUE(moment_id_a,moment_id_b,covariance_type,statistic_type) |
| result_links — evidence that two result representations or analyses are related | from_result_id S FK; to_result_id S FK; relation S; PK(from_result_id,to_result_id,relation) |
| result_covariances — covariance/correlation between two identified estimate statistics | result_covariance_id S PK; statistic_id_a S FK!; statistic_id_b S FK!; statistic_type S!; value F; unit S; assertion_id S FK; derivation_id S FK; UNIQUE(statistic_id_a,statistic_id_b,statistic_type) |

condition_moments attaches to the **descriptive condition-summary result**, not every contrast. All rows in that result share the parent measurement and aggregation definition, known sampling scope and analytic timepoint. Cell-specific sample records specify the relevant analytic groups and can be the same sample for paired cells. The parent result identifies the union analysis sample; it is not a new independent sample per cell. n counts the documented units that contribute to the cell and can differ from the overall analysis sample. SD describes individual-unit outcomes on that grain, never automatically the SE of a mean. event_count/exposure_time are optional supports for binary and incidence outcomes; all remain null for irrelevant outcome types. The archive can represent observed summaries that are not sufficient for a proposed model. If other dispersion quantities are reported, they may be preserved as a descriptive result for the tagged cell. Do not relabel SE as SD. If a new summary requires multiple distinct estimands and dispersion types for the same cell, refine the model on that actual example rather than duplicate values or add a second universal format.

condition_covariances distinguishes participant_cell covariance (individual outcomes on the same observation grain) from estimated_mean covariance (sampling covariance between estimators). The statistic_type is covariance or correlation, with units squared/products for covariance (correlation dimensionless). Pair endpoints refer to the same joint summary and canonical pair ordering prevents duplicate symmetric edges. n_pair counts the units contributing to that pair; it matters under partial overlap/missingness. A full covariance matrix can be reconstructed from pairwise entries and cell variances when these reflect the same complete sample. A correlation matrix assembled from differing pair-specific samples may not be positive semidefinite; flag that interpretation rather than silently repair or drop the source values. Unknown pairs remain missing; they are not zero. Explicitly documented disjoint samples can justify a model's zero covariance or independence assumption; if it is calculated, record the derivation.

Result relationships include same_underlying_data, recalculation, alternative_analysis, alternative_representation, correction, uses_moments, overlap and synthesizes. An alternative_representation links genuinely different scales or forms of the same underlying result; a synthesizes link identifies the results included in a synthesis, rather than another independent study. A uses_moments link indicates the original source/analysis actually used those summaries, or that the relationship was established from evidence; it is not the same as an analyst's hypothetical recomputation. Same-underlying-data and overlap are symmetric in meaning, recalculation/correction are directed (new to prior) and require their provenance. A result_covariance links exact estimates, not loosely named outcomes, so adjusted estimates or log-scale quantities are not confused with raw-scale values. This is needed for multiple correlated main effects, contrasts with a shared control, and meta-analysis of multivariate outcomes; it is distinct from correlation between participant outcomes. For a known covariance matrix of effects, numeric validation applies to documented common estimator/sample sets only. Absence of a result-covariance record indicates no available value, not independence.

### 3.4 Design rationale

The common result relations include result_covariances for correlated experimental effects. Cell moments are stored once under a descriptive result and linked to the contrasts that use them, avoiding double counting and conflicting copies. Explicit estimation parameter, scale, standardisation, actual test and count unit are added because a numeric estimate/test/n is otherwise scientifically ambiguous. Pair-specific sample sizes distinguish missing covariance from unequal numbers of matched observations. Event counts and exposure time allow simple binary/rate summaries without pretending all scientific evidence consists of continuous outcomes.

Do not add a separate layer for publication-only records, derivation-only records, or a statistical package. Source and derivation provenance is orthogonal to scientific grain. GenMA's HaRD interface consumes compatible summary-only evidence from the canonical relations defined here; there is no separately maintained or persisted GenMA-format evidence table.

## 4. Evidence lineage

The existing sources, source_links, evidence_documents, evidence_sources, assertions, derivations, derivation_inputs and derived_fields supply one mechanism across raw and summary evidence. Retain exact original source files where access/licence permits and cite the pinned paper/supplement/table or native source. Store evidence fragments from the [pinned HED paper-task model](https://github.com/hed-standard/hed-task/blob/491a98115e3df65f1cdb12733fc75d819957eefe/data/schemas/paper_task_model.schema.json) with their original source/where/quote semantics as specified by HaRD. This schema for evidence from study documentation is distinct from the general [HED event annotation framework](https://doi.org/10.1016/j.neuroimage.2021.118766). A statistic extracted from a paper is a source claim (assertions.method source_reported or source_derived); a value calculated from those numbers by the archive is an archive derivation. A mere conversion of units is harmonised; an erroneous source or extraction value is corrected only with evidence of the original and corrected value. Original values remain accessible to authorised users.

The shared provenance model distinguishes source_recorded, source_reported, source_derived and source_unspecified claims from harmonised, derived and corrected archive activities. Reuse that declaration and the scoped selectors developed in the common convention, not new summary-specific lineage fields. A table or field-wide rule can be registered once; an exceptional value can reference the exact statistic or moment row. An RCT's published SE and an archive-computed SE must be distinguishable even if numerically equal. Dataset-level extraction provenance does not erase per-result source location. Unknown covariance can be modelled or imputed in an analysis derivative; never mark it as source evidence. Unavailable/withheld original data are represented in release coverage, not mistaken for absence of evidence.

## 5. Interoperability choices

HaRD extends demonstrated standards rather than adopting a separate naming dialect. The [architecture references](architecture.md#references-and-source-standards) identify the foundational papers and the relevant normative documents, while the table below specifies the direct mappings.

| Standard | Direct reuse / alignment | Why an extension is necessary |
|---|---|---|
| [IDEAL metadata schema, sections 7–8](https://ideal-consortium.github.io/Schema_Index.html) | Actual distinctions among paper/study, measurement, arm/round/sample, numerical estimation parameter, unit, precision type/value, subgroup and analytic method. Keep exact source-field semantics for imported IDEAL records; map its effect measure names into documented HaRD estimation_parameter vocabulary, preserving original labels. | IDEAL is an evidence collection framework for RCTs in international development. Repeated/factorial/correlational designs, incomplete tests and linked analyses of the same data require additional scientific structure. A standardized estimate is optional, not canonical. |
| [RevMan arm vs contrast level data](https://documentation.cochrane.org/revman-kb/arm-vs-contrast-level-data-312606799.html) | Both arm summaries (mean, SD, n or events and n) and exact contrast estimate/SE data. Effect measure and reference define scientific orientation; covariance between contrasts is explicitly represented. | Pairwise arms are a particular condition structure. Repeated-participant and multivariate designs require covariance of individual outcomes as well as estimates, and arbitrary contrast weights. |
| [BIDS Stats Models Contrast](https://bids-standard.github.io/stats-models/_autosummary/bsmschema.models.Contrast.html) | Retain the supplied Name, ConditionList, Weights, Test and Model.X/Node exactly as native objects; project ordered scalar weights and model terms when represented. | BIDS weights are on fitted parameter estimates, not automatically raw-cell means; preserve a matrix F contrast rather than inventing a single signed estimate. |
| [ISA-JSON factor and factor value](https://isa-specs.readthedocs.io/en/latest/isajson.html#factor-value-schema-json) | Factor names/types, original FactorValue and unit/annotation; bind to actual condition or specimen/sample scope. | Within/between participant design role and psychological condition-cell structure are not universal ISA sample descriptions. |
| [HED pinned paper task schema](https://github.com/hed-standard/hed-task/blob/491a98115e3df65f1cdb12733fc75d819957eefe/data/schemas/paper_task_model.schema.json) | Preserve exact evidence/answer and statement fragments, native model, source IDs and stated/inferred/assumed status. | Statistical quantities, dependence and derivation semantics are not a task ontology. Keep evidence separate from computation. |

The external field names and native structures remain preserved when supplied. HaRD's SQL names serve relational keys and scientific semantics consistently across all archives, not claim formal conformance to IDEAL/RevMan or replacement of the BIDS/ISA/HED standard. For interoperability, export an ordinary analysis view in those formats when the evidence satisfies their requirements; there is no reason to force investigators to choose a particular analysis method merely to deposit their results.

## 6. What researchers can query

The archive's canonical data are long tables; convenient wide analytical views are ordinary SQL projections, not a second maintained representation. GenMA reads the canonical relations directly, assembling any arrays, transformations and likelihood terms required for fitting at analysis time. Those are the statistical model's internal computations, not a new archive schema.

For example, select directly reported mean differences and SEs measured on the same unit and explicitly chosen scientific contrast. The result set must be assessed for overlap before fitting an independent-effects model. The example assumes one estimate and SE per result, no subtype ambiguity and a list of reviewed result IDs; in production selection of these IDs is part of scientific analysis, not archive ingestion.

```sql
SELECT r.result_id, s.study_id, r.sample_id,
       c.contrast_name, r.estimation_parameter,
       r.estimate_scale, est.unit,
       est.value AS estimate, se.value AS se
FROM results r
JOIN samples s USING (sample_id)
JOIN contrasts c ON c.contrast_id = r.contrast_id
JOIN result_statistics est ON est.result_id = r.result_id
 AND est.statistic_type = 'estimate' AND est.operator = 'eq'
JOIN result_statistics se ON se.result_id = r.result_id
 AND se.statistic_type = 'se' AND se.operator = 'eq'
WHERE r.result_type = 'effect'
  AND r.estimation_parameter = 'mean_difference'
  AND r.estimate_scale = 'linear'
  AND est.unit = 'ms' AND se.unit = 'ms'
  AND r.result_id IN ('reviewed_result_1','reviewed_result_2');
```

The same selected scientific comparison can expose original tests even when no estimate/SE is available:

```sql
SELECT s.study_id, r.result_id, r.sample_id,
       s.unit_of_analysis, e.design, c.orientation,
       r.test_method, r.observed_direction, q.statistic_type, q.value, q.operator,
       q.df_num, q.df_den, q.sidedness, q.original_report
FROM results r JOIN samples s USING (sample_id)
LEFT JOIN experiments e ON s.experiment_id = e.experiment_id
LEFT JOIN contrasts c ON r.contrast_id = c.contrast_id
JOIN result_statistics q USING (result_id)
WHERE q.statistic_type IN ('t','f','p','n','effective_n');
```

A model can recover a compatible observation likelihood from these records and join documented cell statistics and covariance. The archive itself does not map p-values to tests, choose a standardization or fill missing covariance. Query result_links to find alternative representations and same-data links; query sample_links and result_covariances to identify known dependence. If an alternative analysis is preferred, the researcher deliberately selects it rather than maximising the number of result rows.

A third query finds estimates for a contrast whose cell-summary conditions are available and lists documented moments. The uses_moments relation is stored from effect result to descriptive result:

```sql
SELECT r.result_id, r.contrast_id, m.cell_order,
       m.condition_id, m.sample_id, m.n, m.mean, m.sd, m.unit
FROM results r
JOIN result_links l ON l.from_result_id = r.result_id
 AND l.relation = 'uses_moments'
JOIN condition_moments m ON m.result_id = l.to_result_id
ORDER BY r.result_id, m.cell_order;
```

For a reproducibility question, join a requested result or statistic to its actual derivation and source inputs. Use the shared provenance view to inspect original/author-derived/harmonised/calculated/corrected status at field and scoped-record level. It should be just as easy to trace the HERA spacing estimate back to reader-level input as to trace a paper-only t statistic back to a precise source passage.

## 7. Initial scope and scientific acceptance

Implement the relations above as typed optional tables with the same physical contract, shared source/context IDs and release coverage – no separate namespaces for HERA, HARP and literature-only evidence. Preserve all known numbers, their original expression and scientific scope. Require only the facts needed to truthfully identify an available result. Do not require all factors, correlations, model terms, dates or analytic sample members merely to import a published test.

The first demonstration should make one small mixed raw/reported literature queryable, including the real HERA spacing result, a genuinely published summary-only experiment and a multiple-contrast factorial case. The same archive should support a common mean-difference/SE view, a signed-test view and documented cell-moment/covariance recovery without conflating observations with independent experiments. Show a duplicate recalculation excluded from independent synthesis. Validate exact identities, units, directions, provenance and numerical agreement with the available input. This is a scientific demonstration of preserving and re-interrogating evidence; it is not a requirement that every literature or every unreported quantity be complete.

Later domain-specific sufficient statistics can be preserved as pinned native artefacts with exact model definitions (e.g. regression cross-products, time-to-event risk sets, covariance matrices on specific scale, posterior draws). Promote the common quantities when a real use case shows reusable semantics. Do not pre-emptively create a universal representation for all statistical software. The result relations cover means, differences, correlations, effect/SE or interval, signed and censored tests, condition moments, ordinary binary/rate counts and known dependence, while retaining source links for richer information.

**Representation is independent of generation and inference.** Extracting a reported result, estimating it from raw data, calculating a conventional effect size, or fitting a generative model are distinct activities. HaRD defines the canonical evidence they consume or produce. GenMA does not require a second persistent evidence format: its current summary-only interface uses these relations directly for compatible tests and computes its own likelihood and model-specific quantities internally. The contract preserves evidence; each statistical method remains responsible for its inferential choices. The specification describes the representation, not which tool or agent should extract, validate or calculate it.

## 8. Analysis results as a shared input and output standard

HaRD is a specification and lightweight infrastructure for scientific evidence, not a replacement for R, Python, Stan or their statistical ecosystems. A single experiment can create its own self-contained HaRD dataset and later contribute it to an archive such as HERA or HARP without bespoke re-harmonisation. Larger archives and standalone projects use the same contract; the latter must not require manual population of dozens of tables.

### One result, several consumers

A script analyses an identified data selection and writes the relevant statistical outputs into the canonical `results` and `result_statistics` relations, using the design, sample, measurement and provenance already defined by HaRD. A source extractor writes published quantities using those same relations. A reanalysis creates a new, linked result rather than replacing the published value. GenMA consumes canonical HaRD evidence directly and can write its own synthesis outputs back as HaRD-compatible evidence (with an explicit synthesis scope, input result identifiers and dependence/lineage; do not count the synthesis and its inputs as independent evidence). Native model objects, posterior draws, diagnostics and large intermediate files can remain separately versioned artefacts.

Reuse established statistical extraction interfaces. For R, [broom's tidy methods](https://broom.tidymodels.org/reference/tidy.htest.html) produce a table with `estimate`, `statistic`, `p.value`, `parameter`, `conf.low`, `conf.high` and method information for a t-test. A small reusable writer maps these directly into the existing canonical statistic types, retaining exact meaning and source column names where useful. The generic broom field `statistic` is not automatically a t statistic: its meaning comes from the method. Likewise `parameter` is not always degrees of freedom. Explicit scientific context and actual analysis sample are required; the extractor cannot infer the estimand, pairing or population from arbitrary coefficients. Reuse Python model output tables where available. No adapter for every statistical function and no second persisted broom-like or GenMA-specific schema: a minimal generic writer accepts supported typed quantities, and special cases can be added when real scientific needs justify them.

In a paired t-test the accessible view may have a single result row with estimate, t, df, p and confidence limits; its normalized canonical storage uses the existing result and statistic tables. A project-level configuration supplies study, sample and analysis context once; individual scripts select the outcome and contrast and write only the known results. Source or script URI/path, commit/version, input release or hashes, analysis selection, parameters and software version identify the derivation. Keep full precision in storage and apply display precision only on export.

### Manuscript rendering

Use the existing [Quarto variables mechanism](https://quarto.org/docs/authoring/variables.html), not a new publication tool. A manuscript-specific selection maps a small number of stable result identifiers to names relevant to the text. A reusable HaRD exporter joins the selected results and emits a generated `_variables.yml` (or the project's existing equivalent). Semantic result aliases are scoped by experiment, analysis variant, contrast and measurement as needed; statistic keys and formatting conventions are shared across projects. No manual copying of estimates, no hand-maintained project-specific statistical-YAML conversion script. The selection is a small human-readable recipe, not a duplicate evidence store. Fail on ambiguous/unresolved references; do not silently choose the most recent or a different sample. Allow readable labels and explicit display units/rounding, preserving the canonical numeric values.

For example, the paired experiment in §2F exports the following selected values (shown here in YAML notation):

```yaml
paired:
  estimate: "2.33"
  se: "0.42"
  n: 6
```

The exact stored estimate remains numeric in HaRD. A Quarto document with this file under `metadata-files` can reference `{{< meta paired.estimate >}}` points. Tables and figures can query the same results directly. A result's optional run_id is a source/derivation provenance identity; result_key discriminates genuinely different semantic targets with otherwise identical context. result_alias is never identity. Statistic identity derives from statistic type and qualifiers (unit, operator, sidedness, interval type, level and method, count unit, null value and lineage), not list order. interval_method and null_value are optional when known. Grouped selections produce conventional metadata fields and a provenance receipt; exact numeric values stay in canonical tables. A manuscript build can pin the exact HaRD release and analysis selection; rendering can proceed without fitting the model again, and a future reanalysis generates a new result and an intentionally updated export, leaving the prior citable version intact.

### Working with the evidence

The [analysis and reporting guide](shared-analysis-results.md) demonstrates the writer and manuscript exporter using a synthetic paired experiment. The GenMA bridge can fit compatible summary-only evidence and return its synthesis results to the same format. Each integration must preserve sample membership and selection, measurement and contrast definitions, result lineage and the original source information. Comparability and independence remain scientific judgements.

## Methodological references

- Morris, S. B., & DeShon, R. P. (2002). Combining effect size estimates in meta-analysis with repeated measures and independent-groups designs. *Psychological Methods, 7*(1), 105–125. [DOI: 10.1037/1082-989X.7.1.105](https://doi.org/10.1037/1082-989X.7.1.105).
- Li, T., Higgins, J. P. T., & Deeks, J. J. (2024). [Chapter 5: Collecting data, *Cochrane Handbook for Systematic Reviews of Interventions*, version 6.5](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-05). The chapter was last updated October 2019; see sections 5.2.1, 5.3.6 and 5.5.4.
- [HaRD architecture references and source standards](architecture.md#references-and-source-standards) provide the linked normative BIDS, HED paper-task, ISA-JSON, BIDS Stats Models, IDEAL and RevMan sources.

