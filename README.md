# AI in Practice: a model evaluation lab

Reproducible experiments on how AI models behave. Each study asks one question, follows an approved and hashed plan,
compares conditions on the same items and reports the result with a statistical test, an interval and its
limitations. Whether the plan was approved before data collection is recorded per study and shown in the
"Pre-registered" column below. One numbered folder per study. Each folder holds the plan, the code that collected
the data, the observations it produced, the analysis, and a notebook that recomputes the statistical results from
the published per-item observations; the observations themselves come from API calls that can be replicated with
your own key. The notebook runs with no network access.

By Hélio Cunha.

## Studies

| # | Experiment | Question | Pre-registered | Video |
|---|---|---|---|---|
| [001](001-another-language-replication/) | Reading comprehension in Portuguese vs English: an exploratory replication on Belebele | On new Belebele passages, with English instructions in both conditions: for each model, is accuracy in Portuguese equivalent to accuracy in English within 5 percentage points, and do Portuguese requests use more than 5 percent more input tokens? | no (exploratory) | pending |

- **Pre-registered: yes** means the folder's `preregistration.json` records that the plan was approved, with the
  SHA-256 of the experiment plan and of the code, before any data was collected for the study and before any model
  had answered in it, and nothing else in that file contradicts it. Anyone can check that the plan in the folder is
  the one that was approved. When the plan hash was also anchored in public, the folder README says "plan hash
  anchored in commit `SHA` on `DATE`, before data collection": that commit added the hash to
  [PREREGISTRATIONS.md](PREREGISTRATIONS.md) before the folder existed. Otherwise it says "registered internally".
- **Pre-registered: no (plan on record)** means the folder has an approved and hashed plan, but the record does not
  place the approval before all data collection (`before_data` is false in `preregistration.json`), or only part of
  the analyses count as confirmatory. The folder README says which.
- **Pre-registered: no (exploratory)** means the folder has an approved and hashed plan, and the current
  methodological assessment recorded in `preregistration.json` classifies the study as exploratory, for example
  because a model had already answered before the plan was approved. The results are reported as exploratory.
- **Pre-registered: not established** means `preregistration.json` exists but is incomplete, is inconsistent, or
  does not show whether a model had answered before the approval, so the index does not classify the study.
- **Pre-registered: no** means the folder has no `preregistration.json`. It marks studies imported from earlier work.
  Their analysis plan (`reanalysis-plan.json`) was written after the data, and their README says so.
- **withdrawn** marks a number that was reserved for a study that was not published. Numbers are never reused.
- **Question** shows the research question of the study plan. When that question is longer than the cell allows, the
  cell shows a shorter display label instead; the full question, unchanged, is `research_question` in the folder's
  `experiment-plan.json`.

## Methods shared by all studies

Every folder is analysed by the same file, `analysis.py`: Python standard library only, deterministic, no network.
The notebook imports that same file, so the published analysis and its check are one computation.

- **Plan first.** The plan names the question, the models, the items, the comparisons and the exclusion policy.
  It is approved and hashed. Whether the approval came before data collection is recorded per study in
  `preregistration.json` (see "Pre-registered" above). Intervals are at 95% unless the plan sets another level.
- **Paired design.** Both conditions of a comparison run on the same items, and the analysis works on the pairs.
- **Accuracy differences.** A 2x2 table of the pairs, a two-sided exact McNemar test (binomial on the discordant
  pairs) and a Newcombe interval for the paired difference.
- **Rates.** A single rate, such as how often a judge changes its verdict when the two answers swap places, gets a
  Wilson score interval.
- **Token measures.** A paired percentile bootstrap over items, or over groups of items when the plan says so, with
  the number of resamples and the seed fixed in the plan.
- **Equivalence.** Two conditions are called equivalent only against a margin set in the plan, and only when the
  interval of the difference lies entirely inside it. When the plan also asks for a bootstrap interval, both
  intervals must lie inside the margin.
- **No difference detected is not equivalence.** When an interval includes zero, the README says that no difference
  was detected in this sample, never "no difference", "equivalent" or "the same".
- **Multiple comparisons.** When the study plan specifies Holm adjustment, the analysis code adjusts p-values for
  eligible tests within each comparison family and reports both raw and adjusted values. When no adjustment is
  specified, p-values remain unadjusted. Each study documents the applicable multiplicity limitations.
- **Limitations.** Every folder rates nine categories (sample size, dependence and ceiling or floor effects,
  contamination, prompt sensitivity, API variability, failures and exclusions, generalization, uncertainty and
  multiplicity, ground truth) and names the highest-impact one first.
- **Scope of claims.** Results are about the models, prompts, languages and tasks that were tested. Exploratory
  results are labelled as such. Every result a folder README cites comes from `results/claims.json`.

## What is in a folder

| Path | Content |
|---|---|
| `README.md` | Question, findings, design, limitations and references |
| `experiment-plan.json`, `preregistration.json` | The approved plan, its hashes and the record of whether approval came before the data |
| `spec.public.json`, `run.py` | Models, limits and the code that ran the study |
| `collect.py` | When present: the entry point to rerun the collection (it checks and runs `run.py`) |
| `results/` | Observations per item, the analysis output and every number the README cites (`claims.json`) |
| `analysis.py`, `analysis.ipynb` | The analysis, and a notebook that re-runs it and compares the result |
| `figures/` | Figures generated by the notebook |
| `data/README.md` | Dataset name, version, source, license and attribution |
| `manifest.json` | SHA-256 and size of every other file in the folder |

No folder contains dataset text. When a dataset's license does not allow redistributing per-item results,
`data/ACQUIRE.md` explains how to obtain the data.

## How to reproduce any folder

Requirements: Docker and Python 3. From the repository root, with `d` set to a folder name:

```sh
d=NNN-slug
python3 -I tools/verify_folder.py "$d"
python3 -I tools/check_notebook.py pins "$d"
docker build -f .github/notebook/Dockerfile --build-arg LOCK=requirements.lock -t notebook:ci .github/notebook
cp -r "$d" "/tmp/$d" && rm -f "/tmp/$d"/figures/*.png && chmod -R a+rwX "/tmp/$d"
docker run --rm --network none --read-only --tmpfs /tmp \
  --user 1000:1000 --mount "type=bind,src=/tmp/$d,dst=/work" notebook:ci \
  --to notebook --execute --inplace --ExecutePreprocessor.timeout=600 analysis.ipynb
python3 -I tools/check_notebook.py outputs "/tmp/$d" "$d"
```

`tools/verify_folder.py` checks that the folder has only the expected files and that every file matches
`manifest.json`. `tools/check_notebook.py pins` checks that `analysis.py` and the notebook cells that load the data,
reproduce the analysis and check the claims are the reviewed ones (their SHA-256 is pinned in
`tools/notebook_pins.json`) and run before any other code. The image installs exact package versions, each pinned by
hash, and only the build step uses the network.

The notebook rebuilds the analysis from `results/observations.csv`, compares it with `results/analysis.json` (exact
for integers and text, a relative tolerance of 1e-12 for floating point) and prints `REPRODUCED` when they match.
It then reads every number in `results/claims.json` that comes from the analysis again from `results/analysis.json`,
at the path recorded in the claim, and prints `CLAIMS CHECKED` when all of them match; numbers quoted from a
reference are listed, not recomputed. Any difference stops the notebook with an error. `tools/check_notebook.py
outputs` then requires both lines in the printed output of the executed notebook, and requires every figure the
notebook wrote to have the same pixels as the committed one (pixels, not file bytes: the compressed PNG stream can
differ between machines).

What this does not check: the observations themselves come from calls to the models' APIs. `run.py` and
`spec.public.json` show exactly how they were collected, and anyone can run them again with their own API key. In
a folder that has `collect.py`, start the collection with it (`python -I collect.py`), not with `run.py`: it checks
the recorded hash of `run.py`, runs it unchanged and refuses any redirect of a request that may carry the key.
Model answers can change over time, so a new run is a replication, not a byte-for-byte copy.

## How this repository is protected

- The `verify` workflow runs the steps above on every pull request. A pull request may change only study folders
  (`NNN-slug/`), rows of the studies table in this README and new lines of `PREREGISTRATIONS.md`; any other path
  fails the check.
- `main` accepts changes only through pull requests with the `verify` check green, also for administrators, with no
  bypass allowed. `.github/CODEOWNERS` requires the owner's review for `.github/`, `tools/`, `LICENSE` and
  `CITATION.cff`, so the CI and the verification tools cannot be changed by the same pull request they verify.
- The token that opens and merges pull requests can write contents and pull requests of this repository only. It has
  no Workflows permission (GitHub refuses its pushes to `.github/workflows/`) and no administration permission.

## Corrections

Corrections are made by pull request. A corrected folder gains an `Errata` section in its README, and the git history
keeps the previous version.

## How to cite

See [CITATION.cff](CITATION.cff), or use "Cite this repository" on the repository page. To cite one study, cite the
repository and name the folder.

## Licenses

- Code (`*.py`, the notebooks' code, `tools/`, `.github/`): MIT, see [LICENSE](LICENSE).
- Text and figures (README files, the notebooks' prose, `figures/`): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Data: each folder's `data/README.md` names the dataset, its license and the attribution. Results derived from a
  dataset can carry that dataset's license; `data/LICENSE.md` says so when it applies.

## Contact

Through my GitHub profile: [heliodcf](https://github.com/heliodcf).
