# Reading comprehension in Portuguese vs English: an exploratory replication on Belebele

> **Current methodological assessment: exploratory.**
> When this study ran, 4 analysis(es) were recorded as confirmatory (historical classification). Under the rule in force today that label holds for none of them. A model answer was returned in this study before the current plan was approved, and the protocol changed materially before that approval.
> Both are kept, in separate fields. See [Historical classification and current methodological assessment](#historical-classification-and-current-methodological-assessment).

## Research Question

On new Belebele reading-comprehension passages, with the same English instructions and answer labels in both conditions, does each model (gpt-6-luna and gpt-6.2-sol) answer the Portuguese version of a question about as accurately as the English version, within a margin of 5 percentage points? And how many more input tokens does the Portuguese request use than the English one, counting the whole request?

Only the passage, the question and the answer options change language. The instructions and the answer letters stay in English in both conditions, so this is not a test of fully Portuguese prompts.

## Key Findings

All results below are exploratory (see "Experimental Design" for why). They cover these models, this benchmark, this prompt and Portuguese only.

- Input tokens: Portuguese requests used on average 223.9 input tokens, against 194.2 for English requests, on 200 paired questions. For gpt-6-luna that is 15.3% more input tokens than the English mean (interval 14.2% to 16.4%). Each request was sent to both models word for word, and each call recorded its own input-token count. Computed from its own records, gpt-6.2-sol used 15.3% more (interval 14.2% to 16.4%). In this run, for every request, gpt-6.2-sol reported the count that gpt-6-luna reported. These are input tokens only, not output tokens and not total cost.
- gpt-6.2-sol accuracy: 97.5% in English (195 of 200) and 96.5% in Portuguese (193 of 200), a difference of -1 percentage points (Portuguese minus English). Both intervals of that difference include zero, so we did not detect a difference in this sample. Both intervals also lay inside the plan's margin of 5 percentage points either side of zero, so the plan's margin rule was met on this set of items. The analysis is exploratory, so we report this as an observed result on these questions and nothing stronger.
- gpt-6-luna accuracy: 96.5% in English (193 of 200) and 93% in Portuguese (186 of 200), a difference of -3.5 percentage points. Equivalence was not demonstrated within the margin of 5 percentage points. A drop was not established either: the per-question interval includes zero, the passage-level interval does not, and the exact test did not reject after the Holm adjustment.

## Hypothesis

The approved plan stated, for each model, that accuracy in Portuguese would be equivalent to accuracy in English within the margin of 5 percentage points fixed in the plan, on this set of questions and under these conditions. It also stated that Portuguese requests would use more input tokens than English requests, with a relative increase above a threshold fixed in the plan (one-sided).

Because the plan was approved after a model had already answered in this study, and the protocol changed between plan versions, these hypotheses are reported here as exploratory, not as confirmed or rejected.

## Dataset & License

- Dataset: facebook/belebele ([Hugging Face](https://huggingface.co/datasets/facebook/belebele))
- Version: datasets-server rows, configs eng_Latn and por_Latn, split test (fallback: config default, split per language)
- License: CC-BY-SA-4.0; license statement in the [official repository](https://github.com/facebookresearch/belebele), terms as applied to this folder in [data/LICENSE.md](data/LICENSE.md)
- Attribution: "facebook/belebele" ([Hugging Face](https://huggingface.co/datasets/facebook/belebele)), licensed under CC BY-SA 4.0 (terms in [data/LICENSE.md](data/LICENSE.md)). Changes: derived per-item results; no dataset text.

Belebele is a parallel reading-comprehension benchmark: the same multiple-choice questions exist in 122 language variants, with 900 questions per variant. A benchmark is a fixed set of test questions used to compare models.

The version above is the one declared in the plan. The run manifest did not record the version that was actually downloaded, so it cannot be checked.

This folder does not contain the dataset. `results/observations.csv` holds derived per-item results (labels and token counts, no dataset text), shared under CC BY-SA 4.0 as described in [data/LICENSE.md](data/LICENSE.md). Publishing that per-item file was a disclosure decision made after the plan was approved; see [data/README.md](data/README.md). To rerun the collection, the data has to be downloaded from its source: see [data/ACQUIRE.md](data/ACQUIRE.md). The dataset authors state that Belebele is intended only as a test set; it is used here only to evaluate models.

## Experimental Design

This study is not pre-registered in the strict sense: the plan in `experiment-plan.json` was approved after an earlier collection attempt in this study had already returned a model answer, and material parts of the protocol (model settings, decision criterion, answer parser, research question and `run.py`) changed between plan versions, so every analysis is reported as exploratory. When the study ran, the plan labelled its analyses confirmatory; that historical label is kept in `preregistration.json`, and the current assessment in the same file classifies them as exploratory.

Historical files keep the wording of the time. `run.py`, `results/analysis.json`, `results/claims.json` and `results/limitations.json` still use terms such as "pre-registered" and "confirmatory", for example in the docstring of `run.py` and in the `label` field of the analysis. Those terms are a historical record of how the study was labelled when it ran. They are not the current classification: under the current methodological assessment every analysis in this study is exploratory, and that is how this README reports them.

This is a replication of an earlier round of the same test on new passages. Every passage used in the first round was removed before sampling, and the run manifest records no overlap.

- Items: 200 Belebele questions drawn at random (seed in the plan) from questions that appear in both the English and the Portuguese configs with the same correct option.
- Conditions: English (reference) and Portuguese. Each question is asked in both, so every comparison is paired: the same item under both conditions.
- Models: gpt-6-luna with temperature set to zero and reasoning effort "none"; gpt-6.2-sol with API defaults, because it rejected the planned settings. Temperature controls how random a model's output is; with API defaults it is not fixed.
- Prompt: a single template (`run.py:build_message`) with English instructions; the model is asked to reply with a single letter A, B, C or D.
- Scoring: an answer is valid only if the reply contains a single distinct standalone letter among A, B, C and D. Invalid answers count as wrong; calls with a technical error would exclude the pair. No call had a technical error or an invalid answer.
- Repetitions: a single call per question, model and language.
- Questions that share a passage form a group; the passage-level bootstrap resamples whole groups.

## Evaluation Metrics

- Accuracy: share of the 200 questions answered correctly, per model and language, against the answer key of the dataset (the same correct option in both languages).
- Accuracy difference: Portuguese accuracy minus English accuracy, in percentage points (the plain difference between two percentages).
- Paired counts: questions answered correctly only in English and only in Portuguese. These disagreements drive the test and the intervals.
- Input tokens: tokens of the whole request as reported by the API, per request. A token is a small piece of text that the model reads and that providers bill. Reported as the mean per language and as the relative increase of the Portuguese mean over the English mean. Output tokens are not part of this metric, and input and output tokens are never summed.

## Results

| Analysis | Label recorded then (historical) | Assessment today | Model | Pairs | Reference | Treatment | Difference (97.5% CI) | p-value |
|---|---|---|---|---|---|---|---|---|
| accuracy.gpt-6-luna | confirmatory | exploratory | gpt-6-luna | 200 | en: 96.5% (193/200) | pt: 93.0% (186/200) | -3.5 pp [-8.0, 0.2] | 0.039 |
| accuracy.gpt-6.2-sol | confirmatory | exploratory | gpt-6.2-sol | 200 | en: 97.5% (195/200) | pt: 96.5% (193/200) | -1.0 pp [-4.6, 2.2] | 0.625 |
| input_tokens.gpt-6-luna | confirmatory | exploratory | gpt-6-luna | 200 | en: mean 194.2 tokens | pt: mean 223.9 tokens | +29.7 tokens [27.2, 32.3] | n/a |
| input_tokens.gpt-6.2-sol | confirmatory | exploratory | gpt-6.2-sol | 200 | en: mean 194.2 tokens | pt: mean 223.9 tokens | +29.7 tokens [27.2, 32.3] | n/a |

Paired counts. gpt-6-luna answered 8 questions correctly only in English and 1 only in Portuguese. gpt-6.2-sol answered 3 correctly only in English and 1 only in Portuguese.

Accuracy difference, Portuguese minus English:

- gpt-6.2-sol: -1 percentage points. Per-question (Newcombe) interval -4.57 to 2.17; passage-level bootstrap interval -3.48 to 1.03 percentage points. Exact McNemar p-value 0.625 (unadjusted).
- gpt-6-luna: -3.5 percentage points. Per-question (Newcombe) interval -7.96 to 0.17; passage-level bootstrap interval -7.04 to -0.49 percentage points. Exact McNemar p-value 0.039 (unadjusted).

Input tokens per request: 194.2 in English and 223.9 in Portuguese (means over 200 requests per language). Relative increase of the Portuguese mean over the English mean: 15.3% for gpt-6-luna (interval 14.2% to 16.4%) and 15.3% for gpt-6.2-sol (interval 14.2% to 16.4%).

A post hoc observation, not planned and not tested: every question that gpt-6.2-sol answered correctly only in English was also among the questions that gpt-6-luna answered correctly only in English (item ids in `results/analysis.json`). This design cannot say why; a harder translation is one possibility, not a finding.

## Statistical Analysis

- Paired design: each question is answered in both languages by the same model, so the analysis compares the same item across conditions.
- Accuracy difference: the exact McNemar test (two-sided) uses only the questions answered correctly in one language and not the other. Two intervals are computed around the difference: the Newcombe hybrid score interval for paired proportions (Newcombe, see References), which treats questions as independent, and a paired percentile bootstrap that resamples whole passages, because some passages carry more than one question. Interval levels are the ones fixed in the plan, which sets them as a Bonferroni correction over the planned tests.
- Accuracy rule from the plan: accuracy counts as equivalent only if both intervals lie entirely inside the margin of plus or minus 5 percentage points fixed in the plan, on this set of questions and under these conditions, and the bootstrap interval has nonzero width. For gpt-6.2-sol both intervals met the rule, on this set of questions, with these models and under these conditions. For gpt-6-luna neither did, so equivalence was not demonstrated within the margin; this does not by itself mean that the languages differ.
- Difference for gpt-6-luna: the per-question interval includes zero and the passage-level interval does not. The exact test gave an unadjusted p-value of 0.039. The plan pre-specified the Holm method for multiple comparisons; after that adjustment the test did not reject, both with the tests that have a p-value and with the larger family declared in the plan (a sensitivity check). A drop in Portuguese for gpt-6-luna is therefore not established, and we did not detect a difference with the per-question method.
- Difference for gpt-6.2-sol: both intervals include zero and the test did not reject (p-value 0.625, unadjusted). We did not detect a difference in this sample.
- Input tokens: the relative increase of the Portuguese mean over the English mean, with a paired percentile bootstrap interval that resamples passages.
- The plan states that intervals decide and Holm p-values do not. The engine's checks found no exclusions: every planned pair was analysed.

## Historical classification and current methodological assessment

### Historical classification

The labels below are the ones recorded in [results/analysis.json](results/analysis.json), from the list of pre-registered analyses used when the study ran ([results/preregistered.json](results/preregistered.json)). They are a historical fact and are not rewritten. Rule in force when the study ran: every analysis that the approved plan declared confirmatory was passed to the engine as pre-registered (results/preregistered.json) and labelled confirmatory. That rule did not examine model answers returned by earlier collection attempts, nor changes to the collection code between plan approvals.

| Analysis | Label recorded then |
|---|---|
| accuracy.gpt-6-luna | confirmatory |
| accuracy.gpt-6.2-sol | confirmatory |
| input_tokens.gpt-6-luna | confirmatory |
| input_tokens.gpt-6.2-sol | confirmatory |

### Current methodological assessment

Assessed on 2026-12-22. Overall: **exploratory**. Rule in force today: an analysis is confirmatory only if the plan was approved before any model answered in this study, or if nothing material in the protocol (plan, spec, collection code) changed after a model answered, or if the owner recorded a justification at the plan approval. Otherwise it is exploratory.

| Analysis | Assessment today | Reason |
|---|---|---|
| accuracy.gpt-6-luna | exploratory | material_change_after_model_answers |
| accuracy.gpt-6.2-sol | exploratory | material_change_after_model_answers |
| input_tokens.gpt-6-luna | exploratory | material_change_after_model_answers |
| input_tokens.gpt-6.2-sol | exploratory | material_change_after_model_answers |

Model answer before the current plan was approved: yes.

Collection attempts before the current plan was approved:

| Started (UTC) | Status | Model calls | Model calls answered | Dataset downloads | Model output tokens | A model answered |
|---|---|---|---|---|---|---|
| 2026-12-04T18:36:35.073Z | completed | 2 | not recorded | 18 | 4 | yes |

Material changes of the protocol between the previous approved plan (SHA-256 `feadde2828abce15c5a10a98c0b40e40ba591da1549c249d4ea39c5ec3fc548e`) and the current one: `models[gpt-6.2-sol].parameters` (changed; affects accuracy.gpt-6.2-sol, input_tokens.gpt-6.2-sol); `practical_criterion` (changed; affects every analysis); `prompt.response_format` (changed; affects every analysis); `research_question` (changed; affects every analysis); `run.py` (changed; affects every analysis).

**Why the two differ.** The historical classification records what the rule of the time did: 4 analysis(es) declared in the approved plan were labelled confirmatory. The rule in force today assesses 4 of them as exploratory (material_change_after_model_answers). A model answer was returned in this study before the current plan was approved. Between the previous approved plan and the current one, 5 material field(s) of the protocol changed (models[gpt-6.2-sol].parameters, practical_criterion, prompt.response_format, research_question, run.py). The historical labels are kept as recorded; they are not rewritten, and no retroactive approval is given.

What the records do not prove:

- Whether any person read a model answer returned by an earlier attempt. The records show that an answer was returned and stored, not who saw it.
- Why the protocol changed between plan approvals. The records show which files changed, not the intent.
- Model calls made outside the recorded outbound proxy (another machine, the provider console, a notebook). They leave no record here.
- Model answers seen in another study that used the same dataset and question. Only attempts of this study are counted.

## Statistical correction and analysis history

This study has more than one recorded analysis. The earlier ones are published as they were recorded, and `results/analysis.json` is a public export of the recorded file (see `preregistration.json`, `public_export`). A recorded version with the same bytes as the current one is the same analysis: it is listed once, as `results/analysis.json`; the index is [analysis-history.json](analysis-history.json). The reference analysis is run-03 ([analysis/history/run-03/analysis.json](analysis/history/run-03/analysis.json)). The file the notebook reproduces, and the source of the numbers in this README, is run-04 ([results/analysis.json](results/analysis.json)): a new analytical run over the same historical observations. It does not replace the reference analysis; the comparison between the two is below.

| Analysis | Role | File | Recorded on | Engine (SHA-256 of analysis.py) | Validation |
|---|---|---|---|---|---|
| run-01 | aborted | [analysis/history/run-01/analysis.json](analysis/history/run-01/analysis.json) | 2026-12-04 | `878915f90746` | block (run_incomplete) |
| run-02 | superseded | [analysis/history/run-02/analysis.json](analysis/history/run-02/analysis.json) | 2026-12-04 | `878915f90746` | pass |
| run-03 | historical_reference | [analysis/history/run-03/analysis.json](analysis/history/run-03/analysis.json) | 2026-12-04 | `940a2000a180` | pass |
| run-04 | current_reanalysis | [results/analysis.json](results/analysis.json) | 2026-12-09 | `ab7d66fc728c` | warn |

- `aborted`: The analysis was blocked by the data contract (validation.status is "block"): it produced no statistical result and is not a valid analysis of the study.
- `superseded`: A valid analysis of the study that a later analysis replaced as the reference. It is kept as recorded.
- `historical_reference`: The analysis of record of the study: the last valid analysis made when the study ran, kept as recorded. When one interval is quoted as the reference, it is the one of this analysis.
- `current_reanalysis`: A new analytical run over the same historical observations, made after the plan became a historical plan. It does not replace the historical analyses. When present it is results/analysis.json, the file the notebook reproduces.

**run-02 to run-03.** Same plan, same observations and same run manifest. The analysis engine changed. Unchanged in every field the two analyses share: counts, estimates, raw p values.

Interval limits that changed:

| Analysis | Field | Before | After |
|---|---|---|---|
| accuracy.gpt-6-luna | difference_pp.ci_low | -7.83 | -7.96 |
| accuracy.gpt-6-luna | difference_pp.ci_high | -0.02 | 0.17 |
| accuracy.gpt-6.2-sol | difference_pp.ci_low | -4.41 | -4.57 |
| accuracy.gpt-6.2-sol | difference_pp.ci_high | 1.95 | 2.17 |

Other fields that changed: 6 (listed in analysis-history.json).

For accuracy.gpt-6-luna, the interval `difference_pp` excluded zero before and includes zero after. This changes the reading of the confidence interval. It is a statistical correction, not a cosmetic change.

**run-03 to run-04.** Same plan, same observations and same run manifest. The analysis engine changed. Unchanged in every field the two analyses share: counts, estimates, raw p values, interval limits.

## Public export and provenance

Some files in this folder are public exports of the stored files. Internal labels of the lab and internal file references were replaced by public ones in the JSON fields listed below, and nowhere else. No number was changed.

| File | Field (JSON path) | Text values in the field | Public value |
|---|---|---|---|
| `legacy_plans.json` | `plans.*` | 1 | `historical plan debb2200c003` |
| `results/analysis.json` | `plan_coverage.legacy_plan` | 1 | `historical plan debb2200c003` |
| `results/claims.json` | `claims.*.source_artifact` | 36 | https://arxiv.org/abs/2308.16884, https://github.com/facebookresearch/belebele, `results/analysis.json` |

The plan of this study is read as a historical plan. Its public identifier is `historical plan debb2200c003`: the words "historical plan" and the first 12 characters of the SHA-256 of experiment-plan.json. `legacy_plans.json` is generated at publication with the same identifier, so the notebook reads the plan as historical and its fresh run of `analysis.py` matches `results/analysis.json` in every field.

Three hashes are recorded for each exported file in `preregistration.json` (`public_export`), and they answer different questions:

- **Verification of the public file.** `exported_sha256` is the SHA-256 of the file published here. It is the hash in `manifest.json` and in `artifact_origins`. Check the files of this folder against it.
- **Historical provenance.** `original_sha256` is the SHA-256 of the file as the lab stored it, before the export. The stored original is not published, so this hash cannot be checked against this folder and is not expected to match the public file.
- **Proof that only the listed fields changed.** `masked_sha256` is the SHA-256 of the file after every text value in the fields listed above is replaced by the fixed token `"[mapped field]"`. The stored original and the public file give the same value. `tools/verify_folder.py` recomputes it from the public file, and accepts only the fields of the fixed export rules as mapped. This is a consistency check inside the folder: it catches a change to a number, or to any other byte outside the listed fields, that does not also rewrite this record. It does not protect against someone who rewrites the file and the record together. The anchor against that is the git history of the public repository.

`historical_classification.analysis_sha256` and `results_gate.analysis_sha256` in `preregistration.json`, when present, are historical provenance: each is the hash of the stored analysis, equal to the `original_sha256` of `results/analysis.json`, and neither is the hash of the file published here. In the same way, `provenance.legacy_plans_sha256` inside `results/analysis.json` is the hash of the lab's own list of historical plans, not of `legacy_plans.json` in this folder.

`analysis.py` is published exactly as it ran, and its SHA-256 is fixed in `preregistration.json`. Two comments in it mention the lab's internal name for this study. They are left as they are because changing them would change the hash of the engine. The exception is narrow: it covers only lines 1146 and 1249 of the file with SHA-256 `ab7d66fc728c`, each fixed by the hash of its text in `public_export.not_mapped`.

## Rerunning the collection

To rerun the collection, start it with [collect.py](collect.py), not with `run.py`: `python -I collect.py`. It takes the same arguments and reads the same environment variables as `run.py`, and it needs your own API credentials. `-I` is the isolated mode of Python: the interpreter ignores the `PYTHON*` environment variables and does not import code from the current directory. `run.py` and `collect.py` use the standard library only.

`run.py` is published byte for byte as it was recorded when the plan was approved, so it cannot be edited. `collect.py` does three things, in this order:

1. It checks that `run.py` has the SHA-256 recorded in `preregistration.json` (`run_py_sha256`). If it does not, nothing is run and the exit code is 2.
2. It follows an HTTP redirect (301, 302, 303, 307, 308) only when the request has nothing but harmless headers (such as `Content-Type` and `User-Agent`) and no user name or password in its address. Any other request is treated as carrying a credential: its redirect is refused, the request fails and nothing is sent to the redirect target. If this happens, the exit code is 3, whatever else happened in the run.
3. It runs `run.py` unchanged. Requests without a credential, such as the dataset download, follow redirects as before. Otherwise the exit code is the one of `run.py`.

A comment in `run.py` says: "The key is only ever sent to OPENAI_BASE." That sentence holds only when the collection is started from `collect.py`. Started directly, `run.py` follows redirects with the default handler of `urllib`, which copies the `Authorization` header to the redirect target.

What this guarantees, and what it does not:

- The check guarantees that the `run.py` that runs has the bytes of the hash recorded in this folder. It does not protect against a change of `run.py` and of the record together. The anchor against that is the git history of the public repository: compare this folder with the published commit.
- The guard covers the default opener of `urllib`, which is what the recorded `run.py` uses for every request. It does not cover other HTTP libraries.

## Limitations

The most important limitation is uncertainty for gpt-6-luna: its two intervals disagree on whether the difference could be zero, and the test does not reject after the adjustment for multiple comparisons, so for that model accuracy equivalence was not demonstrated within the margin, and a drop is not established either. Both models scored close to the top of the scale in both languages, so few questions were answered differently across the languages: 8 right only in English and 1 right only in Portuguese for gpt-6-luna, and 3 and 1 for gpt-6.2-sol. Each estimated gap rests on those few disagreements, which gives the exact test little power. A high score does not by itself hide a drop. The results apply only to this benchmark, Portuguese, these models and a prompt whose instructions stay in English. Belebele is public, so the models may have seen it during training. gpt-6.2-sol ran with API defaults and a single call per question, so its answers may vary between runs. The list of limitations was written after the results were known.

The block and the table below quote `results/limitations.json` word for word, as it was written when the study ran. Where they say "Four confirmatory tests" or "pre-registered intervals", read those as the labels of the time: the four tests and their intervals are assessed today as exploratory.

The `dependence_ceiling_floor` row says high scores leave "little room to see a drop"; read it as stated above.

**Main limitation: uncertainty_multiplicity** (status applicable, impact high). Four confirmatory tests. For gpt-6-luna the two pre-registered intervals disagree on zero (Newcombe includes it, the passage bootstrap does not) and the unadjusted p-value is above a Bonferroni threshold for four tests, so neither equivalence nor a drop is established.

| Category | Status | Impact | Justification |
|---|---|---|---|
| sample | applicable | medium | 200 new questions from one benchmark; only 9 (gpt-6-luna) and 4 (gpt-6.2-sol) questions were answered differently across the two languages, so each estimate rests on few disagreements. |
| dependence_ceiling_floor | applicable | high | Both models score above 90% in both languages, leaving little room to see a drop. 33 passages hold more than one question; the Newcombe interval and McNemar test treat questions as independent, the bootstrap resamples passages. |
| contamination | unknown | medium | Belebele is public since 2023 and may be in the training data of both models; the run cannot tell whether answers come from reading or memory. |
| prompt_sensitivity | applicable | medium | One prompt template with English instructions and labels in both conditions, one translation per question, and a strict answer parser; other wording could change results. |
| api_variability | applicable | medium | One run per question. gpt-6.2-sol rejected the registered settings and ran with API defaults (no temperature control), as in round 1; its answers may vary between runs. |
| failures_exclusions | not_applicable | - | No technical errors, no invalid answers, no excluded pairs; the run completed all planned calls. |
| generalization | applicable | high | One reading-comprehension benchmark, Portuguese only, two OpenAI models; results do not extend to other tasks, languages, models or to fully Portuguese prompts. |
| uncertainty_multiplicity (main) | applicable | high | Four confirmatory tests. For gpt-6-luna the two pre-registered intervals disagree on zero (Newcombe includes it, the passage bootstrap does not) and the unadjusted p-value is above a Bonferroni threshold for four tests, so neither equivalence nor a drop is established. |
| ground_truth | not_applicable | - | Answer key comes from the dataset, with the same correct option in both languages. |

## Reproducibility

The notebook in this folder recomputes the statistical results from the published per-item observations (`results/observations.csv`) and checks every cited number from the analysis (`results/analysis.json`, `results/claims.json`) against them. It runs offline, with the pinned dependencies in `requirements.txt` (Python 3.13).

The observations themselves come from API calls. They can be replicated with your own key. Start the collection with `collect.py` (`python -I collect.py`), not with `run.py`. `collect.py` checks that `run.py` has the SHA-256 recorded in `preregistration.json`, runs it unchanged, and refuses any redirect of a request that may carry your key. What the comments of `run.py` say about where the key is sent holds only when the collection is started this way. The collection then downloads the dataset, draws the items with the seed of the plan (20261204), checks the answer parser and the model settings, and calls the models; `spec.public.json` lists the models, the output token cap and the expected number of calls. The collection reads `OPENAI_API_KEY` from the environment and writes to `/exp/results`, so it is meant to run in a container or with that path adjusted. It also requires `RUN_ID` and `EXPERIMENT_ID` in the environment and stops before any call if either is missing. They are identifiers that you choose; they are copied into every observation and into the run manifest. The published run used `run-e4dbf2082634` and `another-language-replication` (see `results/run_manifest.json`).

The collection writes `observations.jsonl`, one line per scored call, and `run_manifest.json`. The file published here, `results/observations.csv`, is a public export of those stored observations, with the columns described in `data/README.md`. The export step belongs to the lab's internal tooling and is not included in this folder. A new collection therefore produces `observations.jsonl`, not this CSV; to analyse a new collection with the notebook, you have to write the same columns to a CSV yourself.

What you can reproduce from this folder alone, offline: the whole statistical analysis, every number cited from it and the figures, starting from `results/observations.csv`. What needs tooling that is not published: turning `observations.jsonl` into the CSV. What depends on model answers: the observations. A new collection will not necessarily return identical answers, especially for gpt-6.2-sol, which ran without a fixed temperature, so a rerun is a replication and not a copy.

The analysis engine is `analysis.py`. `manifest.json` lists the SHA-256 and the size of every other file in this folder, including `results/observations.csv`. The `provenance` block of `results/analysis.json` records the SHA-256 of the engine and of the inputs it received. The observations hash recorded there is the hash of the internal stored file, not of the published CSV, so it cannot be checked against this folder. The link between the published CSV and the analysis is checked by recomputation: the notebook rebuilds the analysis from the CSV and compares the result with `results/analysis.json`.

In `results/claims.json`, the `source_artifact` of each cited number points to a public source: `results/analysis.json` for the numbers of the analysis, and the paper and repository links in References for the two Belebele dataset counts. `results/analysis.json` names the historical plan by a neutral identifier, and `legacy_plans.json` maps the SHA-256 of `experiment-plan.json` to that same identifier, so that the notebook can reproduce the historical analysis. `preregistration.json` (`public_export` and `artifact_origins`) lists which fields were mapped and how each of these files was produced; no numerical field was mapped.

`run.py` embeds a list of 200 exclusion keys (`FIRST_ROUND_KEYS`), one for each question used in the first round of this test. Each key is a reference taken from the dataset's metadata (the source link of the passage, the split and the question number). It contains no passage, question or answer text. Before sampling, the collection removes every passage that appears in that list, so the replication runs on new passages only, and it stops without calling any model if a key cannot be resolved or if the sample overlaps the first round. `results/run_manifest.json` records that all 200 keys were resolved and that the overlap was 0. Rerunning the collection with the same exclusion needs this list, which is why it stays inside the historical code. The keys are identifiers taken from the dataset's metadata, not original code, so the MIT License of the code does not extend to them. The dataset is licensed under CC BY-SA 4.0; `data/LICENSE.md` states the terms that apply to identifiers embedded in `run.py`.

Pre-registration: the approved plan is `experiment-plan.json`, byte for byte, with its hashes in `preregistration.json`. It was approved after an earlier collection attempt in this study had returned a model answer, and it is not anchored in a public commit, so the analyses are reported as exploratory.

The plan's criterion for input tokens is that the lower bound of the passage-level interval lies above 5% over the English mean (`experiment-plan.json`, `practical_criterion`). It is a percent increase in input tokens, separate from the accuracy margin of 5 percentage points.

## References

- Bandarkar et al. (2024). The Belebele Benchmark: a Parallel Reading Comprehension Dataset in 122 Language Variants. Proceedings of the 62nd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers), pages 749-775. Preprint: https://arxiv.org/abs/2308.16884
- Belebele official repository and license statement: https://github.com/facebookresearch/belebele
- Belebele dataset on Hugging Face: https://huggingface.co/datasets/facebook/belebele
- License terms as applied to this folder (CC BY-SA 4.0): [data/LICENSE.md](data/LICENSE.md)
- Newcombe (1998), hybrid score interval for paired proportions, method 10, as implemented in `analysis.py`.

## Related Video

"Does an AI do worse in Portuguese? An exploratory replication", a short video in the series AI in Practice, by Hélio Cunha.

Video: pending (the link is added after the video is published).
