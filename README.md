<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hard/main/docs/assets/logos/hard-lockup-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hard/main/docs/assets/logos/hard-lockup-light.svg">
  <img alt="HaRD" src="https://raw.githubusercontent.com/brain-body-cognition/hard/main/docs/assets/logos/hard-lockup-light.svg" width="220">
</picture>

**A common data format for cumulative scientific research.**

To reproduce an analysis, test a different explanation or combine findings across studies, researchers often have to reconstruct the evidence from papers, repositories and analysis scripts. Even when original data are available, the measurements, experimental designs and statistical results may be described in quite different ways.

HaRD (Harmonised Research Data) is a research data specification and toolkit designed to make this work cumulative. It brings original observations, experimental design, study and sample information, published statistics and calculated results into a common set of linked tables. Researchers can use the same format for a single experiment or a collection of studies, and bring those datasets together later while retaining the scientific context needed to assess comparability.

Consider a question about learning unfamiliar words. One study shares every response from its experiment; another reports means and standard deviations; a third reports only a signed *t* statistic. HaRD retains the evidence each study provides and links it to the comparison it addresses. An original reported result, an attempt to reproduce it, and a result from a different analysis of the same experiment can live alongside one another. This makes the history of scientific evidence accessible to researchers and analysis tools.

## What HaRD is for

- **Create research datasets.** Store the observations and design of an individual experiment in a format that can be reused and extended.
- **Build research archives.** Harmonise datasets from different laboratories while retaining the original measurements, contexts and sources. Use detailed observations where available and published summaries where they are not.
- **Run and report analyses.** Store statistical results produced in R, Python or other software, then use the same results in figures, tables and manuscripts. Analysis code is referenced through provenance rather than stored in the archive.
- **Synthesise a literature.** Combine compatible evidence from many studies, preserving experimental designs, statistical uncertainty and relationships between analyses.

## Using HaRD

HaRD uses compressed, typed Parquet files that can be read directly from Python, R or Julia and queried with DuckDB. All datasets share the same study, source and result conventions, with specialist tables for the measurements particular to each field. The toolkit handles source registration, ingestion, validation, local and remote querying, verified downloads and citations, so an archive developer can concentrate on the scientific data and its interpretation.

Install HaRD with Python 3.10 or later:

```sh
python -m pip install https://github.com/brain-body-cognition/hard/releases/download/v0.3.0/harmonised_research_data-0.3.0-py3-none-any.whl
```

Clone the repository to run a small example:

```sh
git clone https://github.com/brain-body-cognition/hard.git
cd hard
python examples/behavioural_archive.py --dataset choice --source-dir examples/data --output choice-archive
```

The example contains synthetic response times in congruent and incongruent conditions. Query the difference in response times and retrieve its source citation:

```python
import hard_data
from pathlib import Path

with hard_data.connect("choice-archive") as db:
    print(db.execute(Path("examples/behaviour_congruency.sql").read_text()).fetchall())
    print(hard_data.citations(db, "demo-behaviour"))
```

The example also saves the calculated contrast as a statistical result for later analysis and reporting. [Writing your first adapter](docs/writing-your-first-adapter.md) walks through the complete process. [From analysis to manuscript](docs/shared-analysis-results.md) shows how to reuse saved results in Quarto, and [Querying and downloading hosted data](docs/remote-access.md) explains how to analyse hosted data directly or obtain a verified local copy.

To export a local table for use in a spreadsheet or other software:

```sh
hard-data export choice-archive --table behaviour_trials --output trials.csv
```

CSV contains headers but does not preserve Parquet data types or reliably distinguish missing values from empty strings. The [adapter toolkit](docs/adapter-toolkit.md#export-to-csv) also covers standalone Parquet files and SQL queries.

## Companion projects

HERA and HARP illustrate the extensibility of HaRD: a fixation and a breath are different observations, but their study, participant, measurement and source information follow the same conventions. GenMA uses this evidence for statistical synthesis.

| Project | Purpose |
| --- | --- |
| <a href="https://github.com/brain-body-cognition/hera"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hera/main/docs/assets/logos/hera-lockup-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hera/main/docs/assets/logos/hera-lockup-light.svg"><img src="https://raw.githubusercontent.com/brain-body-cognition/hera/main/docs/assets/logos/hera-lockup-light.svg" width="116" alt="HERA"></picture></a> | Harmonises reading and eye-tracking research across languages. Links words, texts, fixations and other eye movements to readers, experimental conditions and learning outcomes. |
| <a href="https://github.com/brain-body-cognition/harp"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/harp/main/docs/assets/logos/harp-lockup-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/harp/main/docs/assets/logos/harp-lockup-light.svg"><img src="https://raw.githubusercontent.com/brain-body-cognition/harp/main/docs/assets/logos/harp-lockup-light.svg" width="116" alt="HARP"></picture></a> | Harmonises respiratory physiology across instruments and studies. Preserves continuous signals at their native sampling rates and links them to breath cycles and experimental events. |
| <a href="https://github.com/brain-body-cognition/GenMA"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/GenMA/main/docs/assets/logos/genma-lockup-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/GenMA/main/docs/assets/logos/genma-lockup-light.svg"><img src="https://raw.githubusercontent.com/brain-body-cognition/GenMA/main/docs/assets/logos/genma-lockup-light.svg" width="116" alt="GenMA"></picture></a> | Uses HaRD as an input and output format for generative meta-analysis. Fits compatible summary results, including incomplete statistical reports, and saves synthesis estimates for further analyses. |

## Design and documentation

HaRD adopts existing standards where possible, including BIDS conventions for participants, sessions and events, HED event descriptions, ISA experimental factors and CSL JSON for bibliographic records. Arrow defines the physical data types, Parquet stores the tables, and DuckDB queries them without a database server. HaRD records both the source of a measurement and any transformations or corrections, so original observations remain distinguishable from derived results.

- [Architecture](docs/architecture.md)
- [Writing your first adapter](docs/writing-your-first-adapter.md)
- [How much metadata should I provide?](docs/metadata-guidance.md)
- [Analysis and reporting](docs/shared-analysis-results.md)
- [Summary evidence](docs/summary-evidence-specification.md)
- [Data dictionary](docs/data-dictionary.md)
- [Adapter toolkit](docs/adapter-toolkit.md)
- [Remote data access](docs/remote-access.md)
- [Provenance](docs/provenance.md)

## Citation and licence

Cite HaRD using [CITATION.cff](CITATION.cff), together with the original studies and archive versions used in your research. The HaRD software and specification are [MIT licensed](LICENSE). Source datasets, publications and third-party materials retain their own licences and attribution requirements.
