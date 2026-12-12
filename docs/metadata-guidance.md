# How much metadata should I provide?

HaRD is intended for research at different scales, from a single experiment to an archive covering an entire literature. The amount of metadata worth recording depends on what the data are for. Begin with the information needed to understand the observations and results, and add richer descriptions as they become useful for further research.

## A single experiment

Suppose you run a simple experiment comparing response times in congruent and incongruent conditions. Record the study and its data source, what the observations represent, the units of measurement, and the sample and experimental conditions. If you calculate a paired difference, preserve the means, standard deviations, sample size, estimated difference and its uncertainty. Link the result to the observations and analysis that produced it.

For many experiments, this is enough to make the data understandable and the analysis reproducible. A detailed description of every procedural step or an extensive set of source annotations is unlikely to be necessary.

## A dataset intended for reuse

If the same experiment will be used to investigate other questions, capture more of the design. For example, distinguish whether factors vary within or between participants, identify the tasks and stimuli, describe how outcomes were calculated, and retain relationships between samples and analyses. Record the available covariance information when it matters for estimating contrasts.

This level of description makes it easier for another researcher, or an agent, to understand what was actually measured and choose suitable analyses without reconstructing the experiment from the paper and code.

## A research archive

When combining many studies, richer metadata becomes particularly valuable. HERA brings together reading experiments conducted in different languages and with different text materials and eye-tracking procedures. HARP brings together physiological recordings from different instruments, protocols and experimental tasks. Detailed measurement and task descriptions help researchers establish which observations can be compared, when apparent differences reflect the measurement or design, and when the evidence addresses a different scientific question.

A research archive may also preserve the locations of reported statistics, distinguish original claims from later interpretations, and connect reanalyses to the particular evidence they use. The value of this work increases when the archive will be used repeatedly by different researchers for different questions.

## Start with what you know

These examples describe a progression in the richness of the metadata, rather than three different HaRD formats. A dataset can be enriched over time without changing its basic representation. Record information that is available and scientifically meaningful. Leave unknown information unknown, and distinguish details that are inferred from those explicitly documented in the original research.

## Choosing what to acquire

Consider what a future researcher should be able to do with the dataset. To estimate a flanker effect, they might need each participant’s response times, accuracy and trial conditions. To compare that effect across laboratories, they may also need to know how far the flankers were from the target, when they appeared and which responses counted as correct.

### Dimensions of evidence coverage

These dimensions can be combined independently. A review can preserve published comparisons from studies whose original observations are unavailable. An archive can preserve every observation from a study whose published analyses have yet to be reproduced.

| Dimension | What it lets a researcher do | Sources and work involved |
|---|---|---|
| Source recovery | Identify the exact material available for reuse | Locate files and documentation. Record versions, checksums, citations, access and reuse terms. |
| Harmonised observations | Reconstruct individual measurements and link them to their context | Map source identifiers, observations, units and conditions. Check the joins against the original records. |
| Experimental context | Judge whether tasks and measurements are comparable | Consult methods, protocols or task code for stimuli, instructions, timing, allocation and scoring. |
| Scientific context | Understand which claim a comparison addresses | Read the rationale and predictions. Link the authors’ questions to their intended comparisons and distinguish later interpretations. |
| Published evidence | Recover the reported estimate and assess its uncertainty | Locate the relevant text, tables and supplements. Record the sample, contrast, analysis, statistics, dependencies and source locations. |
| Reproduction | Establish whether the reported result can be recovered | Reconstruct the analysis from the data, methods and any available code. Link the result to the original report and document discrepancies. |

### Example acquisition profiles

- **Reusable experimental archive.** Combine source recovery, harmonised observations and experimental context. Another researcher should be able to reconstruct the task and calculate a specified comparison.
- **Literature synthesis.** Combine source recovery with scientific context and [published evidence](summary-evidence-specification.md). Keep studies with incomplete reporting identifiable and record which quantities remain unknown.
- **Reproduction study.** Select a result, recover the observations and analysis decisions it depends on, and compare the reproduced estimate with the published one. Record any alternative analysis separately.

These profiles are planning aids. They introduce no new schema requirements. To enrich an existing archive, reuse the identifiers for the same sources, experiments and samples. For example, a later extraction can link a published flanker effect to the sample whose trials are already archived. The published and recalculated estimates then describe two analyses of the same evidence.

### Scoping and costing the work

When commissioning an extraction, specify the sources, the question the archive should support and where to stop. For example, an agent could be asked to harmonise a study’s flanker trials, document the stimulus timing and scoring rules, and demonstrate that the correct-trial response times can be retrieved by participant and condition. Extracting the paper’s numerical results can wait until a synthesis needs them.

To estimate the cost of richer coverage, try several scopes on the same studies. Check access to data, full text and analysis materials separately. Record time spent finding sources, interpreting and mapping them, and checking the result. For agent-assisted work, record token use where available. Separate one-off setup from repeat runs and include unsuccessful searches when estimating the effort needed to build a collection.
