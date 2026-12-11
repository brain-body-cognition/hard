# From analysis to an auditable manuscript

Record a scientific result once; use it in a manuscript, a figure or subsequent synthesis. HaRD stores typed estimates, uncertainty and study context rather than introducing a second statistical model language.

## Run a paired experiment

The example starts from six synthetic participants' scores in conditions A and B. It uses SciPy's paired t-test and writes the calculated evidence to HaRD.

From a repository checkout:

```sh
python -m pip install '.[test]'
python examples/shared_results.py ./shared-results
hard-data validate ./shared-results/archive
```

Use a new output directory each time. The synthetic six-person paired comparison has means 11.50 and 13.83 points, SDs 1.87 and 2.32, and a paired difference of 2.33 points, SE 0.42, t(5) = 5.53, p = .003, 95% CI [1.25, 3.42]. One joint condition_summary result holds both moments and the participant-cell covariance; the signed t result links to it via uses_moments. The actual paired count matters. For real data, align observations and handle missingness before supplying these moments.

The archive contains the calculated results and their scientific context. The generated `_variables.yml` is a presentation view; `selection.json` records how the results were selected. To render a standalone example, if [Quarto](https://quarto.org/) is installed:

```sh
cp examples/shared_results.qmd shared-results/manuscript.qmd
cd shared-results
quarto render manuscript.qmd
```

A Quarto document can declare `metadata-files: [_variables.yml]` and use the ordinary meta shortcode, such as `{{< meta paired.estimate >}}`. Rendering does not fit the model again.

## Save an analysis

Define study, actual sample, outcome, contrast and a pinned source or derivation once. Reuse those identifiers to call ResultWriter.result for a signed test or estimate, and ResultWriter.save_cells for the joint descriptive summary. The latter accepts explicitly identified cells (n, mean, SD, units) and covariance entries (cell identifiers, covariance type, statistic, paired count, units); it works for published summaries as well as calculated moments. See the example for minimal context construction. The numerical analysis remains the responsibility of established statistical software. Use the machine term paired_t for paired t-tests, and pooled_t for independent equal-variance t-tests.

Result IDs derive from available source/derivation provenance (pin revisions and hashes where available; an unknown version remains unknown) plus measurement, sample, condition/timepoint, contrast, estimation target and optional semantic result_key. Adding statistics or changing a display alias does not rename an existing result. Statistic IDs are keyed by semantic qualifiers, not list position. Independent runs may reuse an alias; the exporter refuses ambiguous matches. Pin the selected result ID or scope the alias by run_id. Save a new derivation for different processing or input versions and link paired reports/reproductions explicitly.

For R, examples/broom_paired.R calls broom::tidy(fit) and adds the native fit's confidence level, null and paired count. hard_data.broom_ttest accepts the resulting single row and its explicit scientific units. A generic model's statistic or parameter need not be t or df. Group-specific estimate1/estimate2 values must first be mapped to actual conditions rather than guessed. See save_cells for this purpose.

## Select grouped manuscript metadata

```python
selection = {
    "paired": {"result_id": paired_id, "fields": ["estimate","se","t","df","p","ci"], "decimals": 2},
}
hard_data.export_variables(tables, selection, "_variables.yml")
```

The recipe is not a second evidence store. It produces nested JSON (valid YAML) and a receipt of selected statistic and result IDs and hashes of their exact rows, release IDs, recipe identity, package and schema fingerprint, and the output checksum. Group fields provide conventional names and reject inconsistent units or censored values in composite exact-estimate displays; explicit leaf requests can select a different field or statistic ID. Exact values remain numeric when no rounding is requested. Display p values retain reported inequalities; tiny exact p values use a display threshold rather than rounding to zero. Interval rendering preserves level and type. No unlabelled multipliers; use the original units or record an explicitly derived transformation. For plotting, query the raw typed relation, including operator, interval fields and unit.

```sql
SELECT r.result_alias, r.run_id, s.statistic_type, s.value, s.operator
FROM results r JOIN result_statistics s USING (result_id);
SELECT e.result_alias,m.cell_label,m.n,m.mean,m.sd,c.value AS covariance
FROM results e JOIN result_links l ON e.result_id=l.from_result_id
JOIN condition_moments m ON m.result_id=l.to_result_id
LEFT JOIN condition_covariances c ON m.moment_id=c.moment_id_a OR m.moment_id=c.moment_id_b
WHERE l.relation='uses_moments';
```

The example runs the numerical analysis in SciPy, stores the results in canonical Parquet tables and generates selected manuscript metadata. Quarto and broom are optional external rendering/extraction dependencies, not HaRD requirements. The example does not validate a statistical method merely by storing its output.
