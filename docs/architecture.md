# HaRD architecture

HaRD organises research evidence around the scientific question rather than around the format of the data. A respiratory waveform, an eye fixation, a reaction-time trial and a result reported in a paper describe different kinds of evidence. They share a scientific context: who or what was measured, what conditions were compared, how the outcomes were defined, and where the evidence came from.

The purpose of a shared archive core is to make that context genuinely reusable without flattening the original observations or committing every dataset to a single statistical method.

## Design philosophy

Scientific evidence should outlive the particular software used to analyse it. A paper records an interpretation at a particular point in time; an archive allows the underlying observations, experimental design and results to be revisited as new questions and methods emerge.

Statistical software has traditionally made methods accessible by packaging them into reusable functions. AI-assisted research changes the cost of implementing and combining methods: researchers can increasingly generate analytical code for a particular question, or reconstruct a method from its mathematical specification. Established statistical packages remain valuable as independently exercised implementations, numerical reference points and sources of validation. The availability of new code does not itself establish that an analysis is correct.

HaRD therefore provides a stable evidence contract rather than another statistical ecosystem. Existing and newly developed statistical software can read the same scientific evidence and write results back in a common representation. The original observations, published estimates, independent reproductions, alternative analyses and subsequent syntheses retain their identities and relationships. A result can support a manuscript, a figure or further inference without manual re-extraction or unnecessary recalculation. A small individual experiment should use the same contract as a large archive, with an interface proportionate to the complexity of the analysis.

Reuse established standards and open-source implementations directly where they solve the problem well. Preserve their field names, meanings and conventions rather than creating parallel ones; introduce shared extensions only when the evidence requires concepts that existing standards cannot express. For statistical results, relevant precedents include [broom](https://broom.tidymodels.org/reference/tidy.htest.html), [ScienceVerse/Metacheck](https://www.scienceverse.org/metacheck_book/chapters/mod-reproducibility-check.html), [Cooperation Databank](https://cooperationdatabank.org/codebook-2/) and [FHIR Evidence](https://hl7.org/fhir/R5/evidence.html). Their scope differs, so adopting useful representations does not mean imposing any one of them on every domain.

The stable layer is the scientific evidence and its meaning, not the choice of analytical software. See [the shared results and reporting specification](summary-evidence-specification.md#8-analysis-results-as-a-shared-input-and-output-standard) for how recorded and computed results, GenMA and Quarto connect.

## One archive, two complementary views of evidence

```mermaid
flowchart TB
    subgraph Original["Original source resources"]
      RAW["Raw datasets: trials, signals, eye movements"]
      PAPER["Papers, tables, supplements, author analyses"]
    end
    A["Source adapter / extraction / calculation<br/>Separate activities, not a storage schema"]
    RAW --> A
    PAPER --> A
    subgraph Archive["HaRD archive"]
      direction TB
      CONTEXT["Shared scientific context<br/>Study • experiment • sample • participant<br/>Measurement • factors • conditions • assignments"]
      NATIVE["Observation layer<br/>Native specialist Parquet tables<br/>Trials • fixations • waveforms • breaths"]
      SUMMARY["Summary evidence layer<br/>Contrasts • results • statistics<br/>Cell moments • covariance • result relationships"]
      PROV["Shared source and provenance<br/>Pinned sources • evidence claims<br/>Transforms • derivations • corrections"]
      CONTEXT --- NATIVE
      CONTEXT --- SUMMARY
      PROV --- NATIVE
      PROV --- SUMMARY
    end
    A --> CONTEXT
    A --> NATIVE
    A --> SUMMARY
    Archive --> DB["DuckDB: select, join and aggregate"]
    DB --> Q["Discovery and scientific reanalysis"]
    DB --> M["Evidence synthesis and modelling<br/>Conventional, generative, multivariate"]
    DB --> R["Manuscript and figure values"]
    M --> NEW["New versioned results and lineage"]
    NEW --> SUMMARY
```

HaRD schema 0.3.0 contains both shared context and summary evidence. The [summary evidence specification](summary-evidence-specification.md) explains how reported and calculated results are represented; the [analysis and reporting guide](shared-analysis-results.md) shows how to write and query them. Individual statistical integrations differ in the observations and models they support.

### Observations

An archive retains observations at the grain at which they have scientific meaning. HERA's fixation and word-reading tables have different rows from HARP's waveforms and detected breath cycles. A new choice-reaction-time archive might use one row per trial. All three attach observations to actual study and acquisition context using common identities.

The same principle applies to derived data. An original trial and its deterministic unit conversion can remain columns in one table. A participant's mean response time belongs to a different observation grain from a single response. A detected breath belongs to a different grain from the waveform samples that define it. Separate those observations without duplicating their study and participant metadata.

### Summary evidence

An investigator may publish a condition difference with an SE, several condition means and a covariance, or simply a t-test. The summary layer preserves these as results of described scientific contrasts or measurements. Different forms of statistical evidence can coexist.

For example, a 30 ms reaction-time cost in a within-participant design and a 30 ms cost in an independent-groups design have different standard errors even with the same sample size per condition. The shared mean difference alone is not enough to reconstruct the experiment; the archive also retains the design, actual sample counts and covariance where known. If a source reports a standardised effect, its reference scale and definition are part of that result, not a silently imposed common metric. A conventional effect-and-SE view can be queried from the evidence when those quantities are available. The GenMA HaRD interface uses this contract for compatible summary-only evidence: it reads the HaRD study, sample, design, contrast and statistical evidence relations directly and builds the likelihood appropriate to those observations internally. The archive does not produce or maintain a separate GenMA input dataset.

### Source and provenance

A raw reading event, an author-calculated mean printed in a table, a harmonised time unit, a corrected source entry and an archive-derived estimate each have identifiable origins. The existing shared [provenance model](provenance.md) associates data with original source artefacts, evidence claims and actual derivations. Common transformations can be recorded once at the field and source scope; specific corrections or calculations can point to exact records and source evidence.

This provenance follows values across both views of evidence. A recalculated result from a stored trial table does not overwrite a reported result from a paper. Both records can be queried, and their relationship identifies analysis of the same underlying observations rather than independent experiments.

## The researcher's journey

**Discover a literature.** Query the catalogue for a population, outcome measurement, experimental factor or design. Find associated papers, data and protocols. These searches do not require every source to contain the same raw observation types.

**Interrogate an experiment.** Open the specialist observation tables and reconstruct the comparisons of interest. The actual source record, condition and measurement definition remain accessible. A researcher can apply a different analytical model without rebuilding the underlying archive.

**Use summary evidence where necessary.** Join relevant results, test statistics, condition moments and the available covariance. A study does not need participant-level rows to contribute a source-reported effect or test. Missing observations remain missing, and uncertainty about unreported quantities belongs in the downstream statistical model. GenMA's model-specific quantities, numerical arrays and likelihood are constructed from the shared relations at fit time, not stored in a second scientific evidence schema.

**Select scientifically comparable evidence.** Resolve the measurement and estimand definition, contrast direction, population and design. Identify alternate analyses or overlap through result and sample relationships. The archive preserves these decisions' inputs; it does not make two measurements identical merely because their labels match.

Consider a paired orthographic-learning experiment in HERA, where each reader encounters unfamiliar words under massed and spaced conditions. The archive can preserve the original item responses, a reader-weighted paired contrast and its uncertainty. An investigator could combine that raw-derived result with published-only studies that genuinely estimate the same comparison. HARP provides a complementary example of large specialist observation tables, where a derived respiratory-rate summary can describe a recorded experimental condition without copying waveform samples into summary relations.

## Getting around the archive

Use the smallest relation that represents the actual scientific entity. This compact map also serves as an orientation for automated research agents.

| Question | Grain and relation | Main join |
|---|---|---|
| Which scientific studies and source papers are represented? | One study; pinned evidence artefacts in studies, study_sources, sources, publications | study_sources.study_id → studies.study_id; study_sources.source_id → sources.source_id; sources.publication_id → publications.publication_id |
| Who was measured? | One actual sample or identified person; samples, sample_members, participants | sample_members.sample_id → samples.sample_id; participant key is (dataset_id, participant_id) |
| What happened during the task? | One condition, assignment, acquisition context, event, or specialist observation | assignments.condition_id → conditions.condition_id; observation_unit_id → observation_units.observation_unit_id |
| What was measured? | One acquired variable or analysis definition; measurements | measurement_sources.measurement_id → measurements.measurement_id; native fields through source mapping |
| How was a column defined and obtained? | One field definition or source/derivation at field scope | field_definitions plus shared assertions/derivations and their typed target keys |
| What effect or test is available? | One result under a sample/measurement/target; numerical supporting statistics | results.sample_id → samples; .measurement_id → measurements; .contrast_id → contrasts; result_statistics.result_id → results |
| What cell summaries support it? | Joint descriptive result with ordered condition_moments and documented covariance pairs | result_links uses_moments → descriptive result; condition_covariances endpoints → condition_moments |
| Are several results independent? | Evidence-bearing sample links, result links and estimator covariance | sample_links uses sample IDs; result_links uses result IDs; result_covariances uses estimate statistic IDs |

Three distinctions particularly matter. A recording ID is not necessarily a person ID. A sample of 40 people measured under two conditions is not 80 people. A published estimate and our reanalysis of the same sample are not two independent experiments. These are scientific relationships that the model must preserve.

## Why this architecture?

A separate universal ontology for every research domain would inhibit adoption and would not make measures comparable. A single wide table of effects would discard much of the evidence that experimental designs and incomplete reporting contain. HaRD instead reuses common context, preserves native observations at their true grain and provides a compact representation for scientific summaries and their provenance.

Established standards are used for their actual semantics: BIDS [participant and session](https://bids-specification.readthedocs.io/en/v1.11.2/modality-agnostic-files/data-summary-files.html) and [event](https://bids-specification.readthedocs.io/en/v1.11.2/modality-agnostic-files/events.html) conventions (Gorgolewski et al., 2016), HED for event annotation (Robbins et al., 2021) and its separate [paper-task model](https://github.com/hed-standard/hed-task/blob/491a98115e3df65f1cdb12733fc75d819957eefe/data/schemas/paper_task_model.schema.json) for source evidence, [ISA-JSON factor and factor value](https://isa-specs.readthedocs.io/en/latest/isajson.html#factor-value-schema-json) representations (Rocca-Serra et al., 2010), and [BIDS Stats Models contrast](https://bids-standard.github.io/stats-models/_autosummary/bsmschema.models.Contrast.html) definitions. [IDEAL's metadata schema](https://ideal-consortium.github.io/Schema_Index.html) and [Cochrane RevMan's arm- and contrast-level representation](https://documentation.cochrane.org/revman-kb/arm-vs-contrast-level-data-312606799.html) inform the summary model's measurement, arm/cell, effect and uncertainty distinctions. Native conformance is retained where supplied; minimal shared extensions are needed for repeated measures, arbitrary contrasts, censored tests and overlapping estimates. The [summary evidence specification](summary-evidence-specification.md#5-interoperability-choices) gives precise mappings and reasons.

Arrow defines portable column types; Parquet stores compressed typed tables without requiring a central server; DuckDB queries them directly and Python supplies the adapter and analysis tools. The storage choice is compatible with ordinary local or larger remote analytical workloads. It is not a requirement that researchers run a particular statistical software package.

## Documentation map

| Start here | Role |
|---|---|
| [README](../README.md) | What HaRD is, applications and getting started |
| This architecture overview | Scientific concepts, observation grain, evidence relationships and navigation |
| [First adapter](writing-your-first-adapter.md) | Practical worked example from source data to a query |
| [Adapter toolkit](adapter-toolkit.md) | Reusable source readers and canonical builders |
| [Installed canonical table contract](../src/hard_data/data/contract.json) | Exact current machine-readable fields, types and keys. Authoritative for installed schema. |
| [Summary evidence specification](summary-evidence-specification.md) | Scientific meanings of result relations, examples, dependence and query semantics |
| [Analysis and reporting](shared-analysis-results.md) | Write and select stored scientific results for a manuscript |

The [generated data dictionary](data-dictionary.md) describes the installed table definitions. The executable contract is authoritative for the schema.

## References and source standards

The linked specifications above supply the actual field meanings; the foundational articles explain their scientific purpose.

- Gorgolewski, K. J., et al. (2016). The brain imaging data structure, a format for organizing and describing outputs of neuroimaging experiments. *Scientific Data, 3*, 160044. [DOI: 10.1038/sdata.2016.44](https://doi.org/10.1038/sdata.2016.44). Normative implementation: [BIDS 1.11.2, data summary files](https://bids-specification.readthedocs.io/en/v1.11.2/modality-agnostic-files/data-summary-files.html) and [events](https://bids-specification.readthedocs.io/en/v1.11.2/modality-agnostic-files/events.html).
- Robbins, K., Truong, D., Appelhoff, S., Delorme, A., & Makeig, S. (2021). Capturing the nature of events and event context using hierarchical event descriptors (HED). *NeuroImage, 245*, 118766. [DOI: 10.1016/j.neuroimage.2021.118766](https://doi.org/10.1016/j.neuroimage.2021.118766). For paper-specific evidence, see the separately maintained [HED paper-task model, pinned schema revision](https://github.com/hed-standard/hed-task/blob/491a98115e3df65f1cdb12733fc75d819957eefe/data/schemas/paper_task_model.schema.json).
- Rocca-Serra, P., et al. (2010). ISA software suite: supporting standards-compliant experimental annotation and enabling curation at the community level. *Bioinformatics, 26*(18), 2354–2356. [DOI: 10.1093/bioinformatics/btq415](https://doi.org/10.1093/bioinformatics/btq415). Normative model: [ISA-JSON factor value schema](https://isa-specs.readthedocs.io/en/latest/isajson.html#factor-value-schema-json).
- BIDS Community. [BIDS Stats Models: Contrast object reference](https://bids-standard.github.io/stats-models/_autosummary/bsmschema.models.Contrast.html). Defines weights and tests on fitted model parameters.
- IDEAL Consortium. [IDEAL metadata schema](https://ideal-consortium.github.io/Schema_Index.html), especially sections 5 (sampling), 7 (outcomes) and 8 (estimates).
- Cochrane. [RevMan Knowledge Base: arm level vs contrast level data](https://documentation.cochrane.org/revman-kb/arm-vs-contrast-level-data-312606799.html). See also Li, T., Higgins, J. P. T., & Deeks, J. J. (2024), [Chapter 5: Collecting data, *Cochrane Handbook*, version 6.5](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-05), sections 5.2.1 and 5.3.6.


### Empty relations

A bundle always exposes the complete canonical schema. Its manifest records every relation and its row count, irrespective of coverage state. An omitted empty relation has `rows: 0`, `path: null` and `sha256: null`; no Parquet file is needed. HaRD supplies an empty relation with the canonical Arrow types when reading or querying the bundle. Coverage is independent of storage: a present relation may have no rows, or the empty relation may be withheld, unavailable, not collected or known to contain none. A declared physical file (including one with zero rows from an older bundle) must exist and match its receipt. Native specialist relations retain their declared files and schemas.
