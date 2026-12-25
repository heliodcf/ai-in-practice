# Data

This folder does not contain the dataset. It records where the data comes from and what this experiment redistributes.

## Source

- Dataset: facebook/belebele
- Version: datasets-server rows, configs eng_Latn and por_Latn, split test (fallback: config default, split per language)
- URL: https://huggingface.co/datasets/facebook/belebele
- License: CC-BY-SA-4.0 (https://spdx.org/licenses/CC-BY-SA-4.0.html), https://creativecommons.org/licenses/by-sa/4.0/
- License statement: https://github.com/facebookresearch/belebele

## What is redistributed here

`results/observations.csv`: per-item results of our runs, one row per item, condition, model and repetition. It holds labels and measurements, checked by format, and no dataset text. Columns:

- `schema`: version of the data contract.
- `experiment_id`: id of the experiment.
- `run_id`: id of the run that produced the row.
- `item_id`: id of the item in this experiment.
- `group_id`: group of the item (items drawn from the same source text share a group), or empty.
- `condition`: experimental condition of the row.
- `model`: model that answered.
- `repetition`: repetition number.
- `ground_truth`: expected answer of the item. It is taken from the dataset as a label (for example an option letter), never as text.
- `response`: answer read from the model output, in the same label format.
- `status`: outcome of the call (for example whether a valid answer was read).
- `correct`: whether `response` matches `ground_truth` (`true`, `false` or empty).
- `input_tokens`: input tokens reported by the API.
- `output_tokens`: output tokens reported by the API.
- `timestamp`: time of the call (UTC).
- `raw_ref`: always empty here. The raw model output is not published.
- `settings`: model settings of the call, as JSON.

Aggregated statistics are in `results/analysis.json`.

Rerunning the experiment requires downloading the dataset from its source: see `data/ACQUIRE.md`.

## Plan policy and later disclosure decision

The approved experiment plan (`experiment-plan.json`) records the redistribution policy for this dataset as `aggregates_only`. The plan and its hash are unchanged.

Publishing the per-item file is a disclosure decision made after the plan was approved. It is not part of the plan and it is not preregistered:

- Decided on: 2026-12-06
- Decided by: Hélio Cunha
- Scope: the derived per-item results in `results/observations.csv`, without any dataset text.
- Reason: The dataset license (CC BY-SA 4.0), read on 2026-12-06, allows sharing derived results with attribution under the same license, and the per-item results allow full offline reproduction of the analysis.

## What is not

This folder contains no passage, question, image or video from the dataset.

## Attribution

"facebook/belebele" (https://huggingface.co/datasets/facebook/belebele), licensed under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). Changes: derived per-item results; no dataset text.

- Reference: Bandarkar et al., "The Belebele Benchmark: a Parallel Reading Comprehension Dataset in 122 Language Variants", Proceedings of the 62nd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers), 2024, pages 749-775, https://aclanthology.org/2024.acl-long.44
- Official repository: https://github.com/facebookresearch/belebele
- Origin: The source texts of Belebele come from FLORES-200 (https://github.com/facebookresearch/flores), which is also under CC BY-SA 4.0.
- Derived data: `results/observations.csv` is our own derived data, computed from the dataset. It is not the dataset and is not a substitute for it.
- Intended use: The dataset authors state: "The Belebele dataset is intended to be used only as a test set, and not for training or validation." This experiment uses it only to evaluate models, and the derived results here are published for that purpose only.

The derived per-item results are shared under the same license (CC BY-SA 4.0): see `data/LICENSE.md`.
