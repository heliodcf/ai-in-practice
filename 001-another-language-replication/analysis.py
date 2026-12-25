"""Deterministic analysis engine of the AI in Practice experiments (ai-in-practice.analysis/1).

One file, Python standard library only. It produced results/analysis.json offline (`python -I analysis.py run ...`,
no network) and the public notebook imports the same file, so there is a single computation.

Code computes; agents interpret; the owner approves. Nothing here calls a model or the network.

Determinism: every key of analysis.json except `provenance` is a pure function of the input files (plan,
observations, run manifest, preregistered ids). The bootstrap uses `random.Random(seed).random()`, whose sequence
is stable across Python versions, and the percentile ranks are computed with exact fractions. `provenance` holds
what legitimately varies between environments or versions of this file: the interpreter version, the sha256 of
this script and of each input. Compare two runs on everything but `provenance`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import statistics
import sys
from fractions import Fraction
from math import comb
from pathlib import Path

SCHEMA_ANALYSIS = "ai-in-practice.analysis/1"
SCHEMA_OBSERVATION = "ai-in-practice.observation/1"
SCHEMA_MANIFEST = "ai-in-practice.run/1"
# run_id is published: a neutral, opaque id (never a label of the system that ran the experiment)
RUN_ID = re.compile(r"run-[0-9a-f]{12}")
STATUS = ("ok", "technical_error", "invalid")
OBS_FIELDS = (
    "schema", "experiment_id", "run_id", "item_id", "group_id", "condition", "model", "repetition",
    "ground_truth", "response", "status", "correct", "input_tokens", "output_tokens", "timestamp", "raw_ref", "settings",
)
MEASURES = ("input_tokens", "output_tokens")

BLOCK = "block"
WARN = "warn"
PAIRED_BINARY = "paired_binary"
PAIRED_MEASURE = "paired_measure"
ORDER_CONSISTENCY = "order_consistency"
ANALYSERS = (PAIRED_BINARY, PAIRED_MEASURE, ORDER_CONSISTENCY)
# order_consistency compares the verdict of a judge shown the same two answers in both orders. `response` is the
# answer picked, normalised to the original order (the same string wins in both orders when the judge is consistent),
# or TIE_RESPONSE for a tie. The conditions are exactly these two, reference first.
ORDER_CONDITIONS = ["ab", "ba"]
TIE_RESPONSE = "tie"
BOOTSTRAP_UNITS = ("group", "item")
# exclusion_policy of the plan (experiment-plan.json or reanalysis-plan.json): what happens to a pair with a non-ok side.
# technical_error: the call failed; retries happen at run time, so both values exclude the pair here.
# invalid: the call answered but could not be read; count_as_wrong keeps the pair with correct = false.
POLICY_TECHNICAL_ERROR = ("exclude_pair", "retry_then_exclude")
POLICY_INVALID = ("count_as_wrong", "exclude_pair")
POLICY_KEYS = ("technical_error", "invalid", "max_retries", "timeout_s")
# A plan of the current track also states max_excluded_fraction: the share of the planned pairs of one analysis
# (sampling.n_items x repetitions) that the policy may exclude. Above it the analysis is still reported, and every
# clause of the decision rule that reads it is inconclusive (excluded_above_limit). The other bounds are the plan gate's.
POLICY_LIMIT = "max_excluded_fraction"
# The denominator of that share, named in the output (exclusion_limit.denominator_basis): the pairs the plan planned for
# one analysis, never the pairs collected or the pairs left. The numerator counts pairs (not calls), each pair once: the
# pairs excluded by status, the pairs kept with an invalid side counted as wrong (invalid: count_as_wrong) and, in a
# paired_measure analysis, the other pairs kept without the measure. A pair with an invalid side counts whichever value
# `invalid` has, so the choice between exclude_pair and count_as_wrong never moves an analysis across the limit.
# Compared in exact arithmetic, with the limit read as the decimal written in the plan: a fraction equal to the limit
# is within it. The limit goes from 0 to below 1: a limit of exactly 1 blocks the plan (no share would be above it, so
# an analysis with every pair but one excluded would still decide). The output states the limit next to every count,
# and the fewest pairs an analysis can keep and still be within it (exclusion_limit.min_analyzable_pairs: the planned
# pairs minus floor(limit x planned pairs), in exact arithmetic). That number is a report, it decides nothing.
LIMIT_DENOMINATOR = "planned_pairs"
LIMIT_DENOMINATOR_DEFINITION = "sampling.n_items x repetitions of the plan: the pairs planned for one analysis, whatever was collected"
LIMIT_NUMERATOR_DEFINITION = ("pairs excluded by status (technical_error, invalid), plus the pairs kept with an invalid side "
                              "counted as wrong (invalid: count_as_wrong), plus, in a paired_measure analysis, the other pairs "
                              "kept that have no value of the measure on one side; each pair counts once (numerator_parts)")
# reason of a test or an equivalence block that is not valid for a decision (valid_for_decision false), and of a clause
REASON_ABOVE_LIMIT = "excluded_above_limit"
LIMIT_COMPARISON = {"method": "exact_rational", "rule": "above the limit when numerator / denominator > limit, the limit read "
                                                        "as the decimal written in the plan; a fraction equal to the limit is "
                                                        "within it"}
# first words of the note of an analysis whose excluded pairs are above the limit
NOTE_ABOVE_LIMIT = "excluded pairs above the limit of the plan"
# execution.status of analysis.json, from validation.status: whether the engine ran and what it warned about. It is
# never a result of the study: the scientific conclusion is study_decision.outcome (met, not_met, inconclusive).
EXECUTION_STATUS = {"pass": "completed", WARN: "completed_with_warning", BLOCK: "blocked"}
EXECUTION_NOTE = "status of the execution of the engine, not a result of the study: the scientific conclusion is study_decision.outcome"
POLICY_RETRIES = (0, 5)
POLICY_TIMEOUT = (1, 600)
BOOTSTRAP_RESAMPLES = (1000, 100000)  # a plan of the current track; the same range as the plan gate
# id of an analysis in a plan of the current track, the same pattern as the plan gate (plano.ts, RE_ANALISE)
_ANALYSIS_ID = re.compile(r"[a-z][a-z0-9_]*\.[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
MAX_CONDITION = 60  # characters of a condition of manipulated_variable, as in the plan gate
DEFAULT_CONFIDENCE = 0.95
# Multiplicity: Holm within each family of confirmatory analyses that have a p-value. Only paired_binary has a test
# (exact McNemar); paired_measure and order_consistency are estimates without a test and never enter a family.
P_VALUE_KINDS = (PAIRED_BINARY,)
MULTIPLICITY_METHODS = ("holm",)
# the earlier form of the field, {method, family}, in plans approved before families: read, never rewritten
LEGACY_MULTIPLICITY_METHODS = ("none", "holm")
DEFAULT_ALPHA = 0.05
DEFAULT_FAMILY = "confirmatory"
# Every test and interval of the engine is two-sided. A plan of the current track that asks for anything else blocks:
# a one-sided request is never turned into a two-sided analysis in silence.
DIRECTION_EXECUTED = "two-sided"
# confidence_level of a plan of the current track, open interval, the same range as the plan gate (plano.ts, CONFIANCA).
# At or below 0.8 no claim of the channel is made (and it is usually alpha typed in the wrong field); at or above 0.999
# the percentile bootstrap bound falls on the extreme replicates with the resample counts the gate accepts.
CONFIDENCE_RANGE = (0.8, 0.999)
# ---------------------------------------------------------------- decision rule of the study (ai-in-practice.decision-rule/1)
# `decision_rules` of the plan: the rule that turns the analyses into the decision of the STUDY, apart from the
# decision of each test. One level: `combine` (all / any) over clauses of three types. Free text (practical_criterion)
# never decides. The plan gate (plano.ts) applies the same rules; shared cases in tests/fixtures/plan_contract_cases.json.
SCHEMA_DECISION_RULE = "ai-in-practice.decision-rule/1"
RULE_KEYS = ("schema", "primary_decision_rule", "descriptive_intervals", "on_missing_data", "on_interval_not_computable",
             "on_inconclusive")
RULE_COMBINE = ("all", "any")
CLAUSE_INTERVAL = "interval_within_margin"  # the equivalence decision of the analysis: every interval inside +/- margin
CLAUSE_TEST = "test_rejects"  # the Holm decision of the test inside its multiplicity family
CLAUSE_THRESHOLD = "effect_threshold"  # an estimate or interval bound compared with a practical threshold
CLAUSE_KEYS = {
    CLAUSE_INTERVAL: ("id", "type", "analysis_id", "intervals", "margin", "unit", "decision_level"),
    CLAUSE_TEST: ("id", "type", "analysis_id", "family", "alpha", "adjustment"),
    CLAUSE_THRESHOLD: ("id", "type", "analysis_id", "quantity", "statistic", "comparison", "threshold", "unit"),
}
# quantity -> unit, per kind of analysis: the estimates (with an interval) the engine reports
QUANTITIES = {
    PAIRED_BINARY: {"difference_pp": "percentage_points"},
    PAIRED_MEASURE: {"difference": "tokens", "relative_difference_pct": "percent"},
    ORDER_CONSISTENCY: {"rate_pct": "percent"},
}
STATISTICS = ("estimate", "ci_low", "ci_high", "interval")  # interval: the comparison holds at both bounds
COMPARISONS = ("lt", "le", "gt", "ge", "abs_lt", "abs_le", "abs_gt", "abs_ge")
# what a clause is worth when its input is missing (analysis not pre-registered) or its interval cannot be computed
ON_UNAVAILABLE = ("inconclusive", "not_met")
ON_INCONCLUSIVE = ("report_inconclusive",)
MAX_CLAUSES = 20
# Comparison of a float with a number written in the plan: equal when |value - target| <= tolerance * max(1, |target|).
# One constant for the decision_level of a clause, for an interval bound against a threshold and for an interval bound
# against an equivalence margin. An estimate is not compared this way: it is compared exactly, from its integer totals.
COMPARISON_TOLERANCE = 1e-9
LEVEL_TOLERANCE = COMPARISON_TOLERANCE
MET = "met"
NOT_MET = "not_met"
INCONCLUSIVE = "inconclusive"
# How `combine` turns the results of the clauses into the outcome of the study (combine_outcome), written in
# study_decision.combine_rule. Inconclusive never counts as met: in `all` it keeps the study from met, in `any` it is
# only overridden by a clause that is met on its own data.
COMBINE_RULES = {"all": "all: one not_met gives not_met; else one inconclusive gives inconclusive; else met",
                 "any": "any: one met gives met; else one inconclusive gives inconclusive; else not_met"}
# ---------------------------------------------------------------- plan field registry
# Every field of the plan, with what the engine does with it. A field that controls the method is applied, refused or
# named as metadata: none is accepted and then ignored in silence. Paths use "." for an object and "[]" for the
# objects of a list. validate_plan refuses a field that is not here, tests/test_cobertura_plano.py changes each
# applied field and expects another output that is not a block (and the same output for each metadata field), and
# tests/fixtures/plan_fields.json keeps this table equal to the fields the plan gate accepts (plano.ts).
SCHEMA_PLAN = "ai-in-practice.plan/1"
APPLIED = "applied"  # read by the computation or by a decision of the engine: another value gives another output
REJECTED = "rejected"  # one supported value (or a closed set with the same computation); anything else blocks
# checked_equal: the field repeats what ANOTHER field of the plan fixes. The engine computes with that other field,
# never with this one, and checks that the two agree: a divergence blocks (plan_invalid). It exists so that the rule
# of the study can be read alone, and it can never make the engine compute something else
CHECKED_EQUAL = "checked_equal"
METADATA = "metadata"  # no number, interval, test or decision of the engine depends on it
_GATE = "checked by the plan gate before any data, not by the engine"
PLAN_FIELDS: dict[str, tuple[str, str]] = {
    "schema": (REJECTED, f"only {SCHEMA_PLAN} is supported; another version blocks a plan of the current track"),
    "version": (METADATA, f"revision counter of the plan, {_GATE}; the engine analyses the plan it is given"),
    "changes[].field": (METADATA, "history of amendments, read by people"),
    "changes[].from": (METADATA, "history of amendments, read by people"),
    "changes[].to": (METADATA, "history of amendments, read by people"),
    "changes[].reason": (METADATA, "history of amendments, read by people"),
    "research_question": (METADATA, "free text read by people; the analyses are the executable form of the question"),
    "hypothesis": (METADATA, "free text read by people; the engine tests only what analyses, margins and families declare"),
    "direction": (REJECTED, "only two-sided is computed; greater, less or another value blocks a plan of the current track "
                            "and is the warning direction_not_executed in a legacy plan"),
    "unit_of_observation": (METADATA, "free text; the unit the engine pairs is (model, item_id, repetition) of the observations"),
    "population": (METADATA, "free text read by people"),
    "dataset.name": (METADATA, "provenance of the data, read by people"),
    "dataset.version": (APPLIED, "compared with dataset_version of the run manifest (collection_check): another version, "
                                 "or none recorded, blocks"),
    "dataset.source_url": (METADATA, "provenance of the data, read by people"),
    "dataset.license.id": (METADATA, f"licence of the data, {_GATE}"),
    "dataset.license.url": (METADATA, f"licence of the data, {_GATE}"),
    "dataset.license.redistribution": (METADATA, f"licence of the data, {_GATE}"),
    "sampling.method": (METADATA, "how the collection script drew the items; the engine analyses the observations it receives"),
    "sampling.n_items": (APPLIED, "planned sample size, compared with items_sampled of the run manifest and with the items "
                                  "of the observations (collection_check): another count blocks"),
    "sampling.seed": (METADATA, "seed of the collection script; the bootstrap uses bootstrap.seed"),
    "sampling.groups": (METADATA, "description of what groups items; the engine groups by group_id of the observations"),
    "sampling.selection_note": (METADATA, "free text read by people"),
    "models[].id": (APPLIED, "planned models, compared with the models of the run manifest and of the observations "
                             "(collection_check): another model blocks"),
    "models[].parameters": (METADATA, "settings of the collection script; the engine only compares the accepted settings "
                                      "recorded in the observations"),
    "prompt.template_ref": (METADATA, "reference to the collection script, read by people"),
    "prompt.response_format": (METADATA, "free text; scoring happened at collection, the engine reads correct and status"),
    "manipulated_variable.name": (METADATA, "free text read by people"),
    "manipulated_variable.conditions": (APPLIED, "planned conditions, compared with the conditions of the run manifest and of "
                                                 "the observations (collection_check): another condition blocks"),
    "manipulated_variable.reference_condition": (CHECKED_EQUAL, "must be the first element of every analyses[].conditions, "
                                                                "the reference the engine uses: a divergence blocks a plan "
                                                                "of the current track"),
    "controls": (METADATA, "free text read by people"),
    "repetitions": (APPLIED, "expected observations per condition (items_sampled x repetitions): another count blocks"),
    "analyses[].id": (APPLIED, "matched against the pre-registered ids, the margins and the families"),
    "analyses[].kind": (APPLIED, "selects the analysis; a kind the engine does not implement blocks"),
    "analyses[].model": (APPLIED, "selects the observations of the analysis"),
    "analyses[].conditions": (APPLIED, "[reference, treatment]: selects and orients the pairs"),
    "analyses[].measure": (APPLIED, "token measure of a paired_measure analysis"),
    "analyses[].role": (METADATA, "copied to `role` of the analysis in the output; no number or decision reads it"),
    "analyses[].confirmatory": (APPLIED, "with the pre-registered ids, labels the analysis confirmatory: only those enter a Holm family"),
    "confidence_level": (APPLIED, "level of every interval and of the equivalence decision"),
    "bootstrap.resamples": (APPLIED, "number of bootstrap replicates"),
    "bootstrap.seed": (APPLIED, "seed of the bootstrap"),
    "bootstrap.unit": (APPLIED, "what the bootstrap resamples: groups or items"),
    "multiplicity.method": (REJECTED, "only holm is computed; in the earlier form, holm keeps the Holm decision and none "
                                      "leaves the raw p-values (Holm goes to additional_analysis)"),
    "multiplicity.alpha": (APPLIED, "threshold of the Holm decision"),
    "multiplicity.families[].id": (APPLIED, "identifies the family in the output"),
    "multiplicity.families[].analyses": (APPLIED, "members of the family: sets m and the Holm adjustment"),
    "multiplicity.family": (APPLIED, "earlier form, read only in a legacy plan: recorded in legacy_declaration; its size is "
                                     "the m of the sensitivity entry of additional_analysis; never builds the family of the tests"),
    "equivalence_margins[].analysis_id": (APPLIED, "which analysis gets an equivalence decision"),
    "equivalence_margins[].margin": (APPLIED, "margin of the equivalence decision, in percentage points"),
    "equivalence_margins[].unit": (REJECTED, "only percentage_points is supported"),
    "equivalence_margin": (APPLIED, "earlier single-object form of equivalence_margins, read only in a legacy plan"),
    "exclusion_policy": (APPLIED, "null or an object: with null a pair with a side that is not ok blocks"),
    "exclusion_policy.technical_error": (REJECTED, "exclude_pair or retry_then_exclude; retries happen at collection, so "
                                                   "both exclude the pair here; another value blocks"),
    "exclusion_policy.invalid": (APPLIED, "count_as_wrong keeps the pair as wrong, exclude_pair drops it"),
    "exclusion_policy.max_retries": (METADATA, "setting of the collection script; the retries happened before the observations "
                                               "exist. An integer from 0 to 5 in a plan of the current track, or it blocks"),
    "exclusion_policy.timeout_s": (METADATA, "setting of the collection script. A number from 1 to 600 in a plan of the current "
                                             "track, or it blocks"),
    "exclusion_policy.max_excluded_fraction": (APPLIED, "share (0 to below 1) of the planned pairs of an analysis, n_items x repetitions, "
                                                        "that the policy may exclude: above it every clause that reads the "
                                                        "analysis is inconclusive (excluded_above_limit)"),
    "decision_rules": (APPLIED, "null or an object: the rule of the decision of the study (study_decision); null only "
                                "without a confirmatory analysis"),
    "decision_rules.schema": (REJECTED, f"only {SCHEMA_DECISION_RULE} is supported"),
    "decision_rules.primary_decision_rule.combine": (APPLIED, "all or any: how the results of the clauses give the outcome"),
    "decision_rules.primary_decision_rule.clauses[].id": (APPLIED, "identifies the clause in study_decision"),
    "decision_rules.primary_decision_rule.clauses[].type": (APPLIED, "interval_within_margin, test_rejects or effect_threshold: "
                                                                     "selects what the clause evaluates"),
    "decision_rules.primary_decision_rule.clauses[].analysis_id": (APPLIED, "the confirmatory analysis the clause reads"),
    "decision_rules.primary_decision_rule.clauses[].intervals": (REJECTED, "intervals that decide the margin: must be every "
                                                                           "interval the engine computes for the analysis"),
    # the six fields below repeat another field of the plan: the engine computes with that one and checks these
    "decision_rules.primary_decision_rule.clauses[].margin": (CHECKED_EQUAL, "must equal the margin of the analysis in "
                                                                             "equivalence_margins, the one the engine applies"),
    "decision_rules.primary_decision_rule.clauses[].unit": (CHECKED_EQUAL, "must be the unit of the margin (equivalence_margins) "
                                                                           "or of the quantity the clause names"),
    "decision_rules.primary_decision_rule.clauses[].decision_level": (CHECKED_EQUAL, "must be the level that confidence_level "
                                                                                     "and the number of margins give"),
    "decision_rules.primary_decision_rule.clauses[].family": (CHECKED_EQUAL, "must be the family of the analysis in "
                                                                             "multiplicity.families"),
    "decision_rules.primary_decision_rule.clauses[].alpha": (CHECKED_EQUAL, "must equal multiplicity.alpha, the one the engine applies"),
    "decision_rules.primary_decision_rule.clauses[].adjustment": (CHECKED_EQUAL, "must equal multiplicity.method (only holm)"),
    "decision_rules.primary_decision_rule.clauses[].quantity": (APPLIED, "estimate of the analysis compared with the threshold"),
    "decision_rules.primary_decision_rule.clauses[].statistic": (APPLIED, "estimate, ci_low, ci_high or interval (both bounds)"),
    "decision_rules.primary_decision_rule.clauses[].comparison": (APPLIED, "lt, le, gt, ge, or abs_ with the absolute value"),
    "decision_rules.primary_decision_rule.clauses[].threshold": (APPLIED, "practical threshold, in the unit of the quantity"),
    "decision_rules.descriptive_intervals[].analysis_id": (APPLIED, "analysis of an interval declared descriptive"),
    "decision_rules.descriptive_intervals[].interval": (APPLIED, "interval declared descriptive: a clause that decides on "
                                                                 "it blocks"),
    "decision_rules.on_missing_data": (APPLIED, "result of a clause whose analysis is not pre-registered: inconclusive or not_met"),
    "decision_rules.on_interval_not_computable": (APPLIED, "result of a clause whose estimate or interval is not reported: "
                                                           "inconclusive or not_met"),
    "decision_rules.on_inconclusive": (REJECTED, "only report_inconclusive: an inconclusive study is reported as "
                                                 "inconclusive, never as met"),
    "practical_criterion": (METADATA, "free text read by people, the explanation of decision_rules; it decides nothing: "
                                      "study_decision comes only from decision_rules"),
}
# Two tracks. The track is CURRENT by default: an unknown field, a missing applied field or another schema blocks.
# A plan is LEGACY only when the sha256 of the bytes of its file is in the versioned list of historical plans
# (legacy_plans.json next to this file: plans approved and hashed before the current contract, never rewritten), and it
# does not carry the current form. There the same findings are named warnings and the output records the treatment
# (plan_coverage). The engine is the line that publishes, so it never takes "this plan omits the new fields" as proof
# that the plan is historical: a plan outside the list without the current form blocks. `schema` and `version` do not
# tell the tracks apart: both carry ai-in-practice.plan/1, and `version` counts revisions of one plan.
# What reproducing a folder proves: that analysis.json is a deterministic function of the plan, the observations, the
# run manifest, this pinned engine and the list in the folder. It does not prove that the plan was historical: that is
# attested by the versioned list of the repository and by the sha256 of the plan in the pre-registration.
TRACK_CURRENT = "current"
TRACK_LEGACY = "legacy"
TRACK_CRITERION = ("current by default; legacy only when the sha256 of the plan file is in the list of historical plans "
                   "(legacy_plans.json) and the plan carries neither multiplicity families nor decision_rules")
# plan_coverage.track_source: what decided the track
SOURCE_FORM = "plan_form"  # the plan carries the current form (multiplicity families or decision_rules)
SOURCE_ALLOWLIST = "legacy_allowlist"  # the sha256 of the plan file is in the list of historical plans
SOURCE_NOT_RECOGNISED = "not_recognised"  # neither: validated as current, and blocked
SCHEMA_LEGACY_PLANS = "ai-in-practice.legacy-plans/1"
LEGACY_PLANS_FILE = "legacy_plans.json"
_SHA256 = re.compile(r"[0-9a-f]{64}")
# read only in a legacy plan
LEGACY_ONLY_FIELDS = ("equivalence_margin", "multiplicity.family")
# a plan of the current track states these itself: the engine applies them and has no silent default there
REQUIRED_CURRENT = ("schema", "direction", "dataset", "sampling", "models", "manipulated_variable", "repetitions", "analyses",
                    "confidence_level", "multiplicity", "equivalence_margins", "exclusion_policy", "decision_rules")
MAX_UNKNOWN_FIELDS = 20
# Issue messages go to analysis.json (public) and to the review of the run: ids and codes only, never
# free text written inside the container (responses, stop reasons), and never longer than this.
MAX_MESSAGE = 300
_SAFE_TOKEN = re.compile(r"[A-Za-z0-9._:-]{1,80}")
# Newcombe bounds closer than this are one point (floating-point noise around a zero-width interval).
_DEGENERATE_WIDTH = 1e-12


# ---------------------------------------------------------------- statistics (pure)

def z_two_sided(confidence: float) -> float:
    """Normal quantile for a two-sided interval (0.95 -> 1.959963984540054)."""
    return statistics.NormalDist().inv_cdf(1 - (1 - confidence) / 2)


def wilson(k: int, n: int, z: float) -> tuple[float, float]:
    """Wilson score interval for k successes in n trials (Wilson 1927, JASA 22:209), no continuity correction.

    The bounds are the two roots of (k/n - p)^2 = z^2 p (1 - p) / n. Unlike the Wald interval it stays inside [0, 1]
    and keeps a width at k = 0 or k = n. Returns proportions (multiply by 100 for percent)."""
    if n <= 0:
        raise ValueError("wilson: n must be > 0")
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    # the bounds are exactly 0 and 1 at the edges (no 2.7e-17 from rounding)
    return (0.0 if k == 0 else max(0.0, centre - half)), (1.0 if k == n else min(1.0, centre + half))


def newcombe_phi(both: int, treatment_only: int, reference_only: int, neither: int) -> float:
    """Continuity-corrected phi of Newcombe 1998, method 10: when AD - BC > 0 its numerator is
    max(AD - BC - N/2, 0); when AD - BC <= 0 it is left unchanged. 0 when a margin is empty (Newcombe's rule)."""
    n = both + treatment_only + reference_only + neither
    den = (both + treatment_only) * (reference_only + neither) * (both + reference_only) * (treatment_only + neither)
    if den == 0:
        return 0.0
    num = both * neither - treatment_only * reference_only
    if num > 0:
        num = max(num - n / 2, 0)
    return num / math.sqrt(den)


def newcombe_paired(both: int, treatment_only: int, reference_only: int, neither: int, z: float) -> tuple[float, float, float]:
    """Difference of paired proportions (treatment - reference) with Newcombe's hybrid score interval
    (Newcombe 1998, Stat Med 17:2635, method 10: Wilson score limits with the continuity-corrected phi, see
    newcombe_phi; the Wilson limits themselves have no continuity correction).

    Returns (estimate, low, high) as proportions in [-1, 1].
    """
    n = both + treatment_only + reference_only + neither
    if n <= 0:
        raise ValueError("newcombe_paired: no pairs")
    p1 = (both + treatment_only) / n
    p2 = (both + reference_only) / n
    l1, u1 = wilson(both + treatment_only, n, z)
    l2, u2 = wilson(both + reference_only, n, z)
    phi = newcombe_phi(both, treatment_only, reference_only, neither)
    delta = math.sqrt(max(0.0, (p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2))
    eps = math.sqrt(max(0.0, (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2))
    theta = p1 - p2
    return theta, max(-1.0, theta - delta), min(1.0, theta + eps)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value (binomial on the discordant pairs, p = 0.5), computed with exact fractions.
    No discordant pairs: 1.0 (the test carries no information; the caller adds a note)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = Fraction(sum(comb(n, i) for i in range(min(b, c) + 1)), 2 ** n)
    return float(min(Fraction(1), 2 * tail))


def holm(pvalues: dict[str, float], m: int | None = None) -> dict[str, float]:
    """Holm (1979) step-down adjusted p-values of one family, keyed like the input.

    The raw p-values are sorted ascending, ties broken by id so the result is deterministic; with m tests,
    p_holm(i) = max over j <= i of min(1, (m - j + 1) * p(j)), j 1-indexed, which is monotonic by construction.
    An empty family gives {}. Every p-value must be a number in [0, 1].

    `m` (default: the number of p-values) is the size of a family that holds hypotheses without a p-value here. They
    are ranked last, so each p-value given gets the largest multiplier it could have: an upper bound of its adjusted
    p-value. Only the sensitivity entry of additional_analysis uses it."""
    for k, p in pvalues.items():
        if not (_is_number(p) and 0 <= p <= 1):  # NaN fails both comparisons
            raise ValueError(f"holm: the p-value of {describe(k)} must be a number in [0, 1], got {describe(p)}")
    order = sorted(pvalues, key=lambda k: (pvalues[k], k))
    if m is None:
        m = len(order)
    elif not (_is_int(m) and m >= len(order)):
        raise ValueError(f"holm: m must be an integer >= the number of p-values ({len(order)}), got {describe(m)}")
    adjusted: dict[str, float] = {}
    running = 0.0
    for j, k in enumerate(order):
        running = max(running, min(1.0, (m - j) * float(pvalues[k])))
        adjusted[k] = running
    return {k: adjusted[k] for k in pvalues}


def holm_decision(p_holm: float, alpha: float) -> str:
    """"reject" when the adjusted p-value is at most alpha (p_holm = alpha rejects), else "not_rejected"."""
    return "reject" if p_holm <= alpha else "not_rejected"


def _exact(p: float | Fraction | int) -> Fraction:
    """Exact rational for a probability. A float is read as its shortest decimal form (0.025 -> 1/40), which is the
    number the plan author wrote, not its binary approximation (0.025000000000000001387...)."""
    return Fraction(repr(p)) if isinstance(p, float) else Fraction(p)


def quantile_type1(sorted_values: list[float], p: float | Fraction) -> float:
    """Inverse empirical CDF (Hyndman and Fan type 1): x_(ceil(n p)), 1-indexed, with n p computed exactly."""
    n = len(sorted_values)
    if n == 0:
        raise ValueError("quantile_type1: no values")
    q = _exact(p)
    if not 0 <= q <= 1:
        raise ValueError(f"quantile_type1: p must be in [0, 1], got {p}")
    k = min(n, max(1, math.ceil(n * q)))
    return sorted_values[k - 1]


def interval_ranks(n: int, confidence: float | Fraction) -> tuple[int, int]:
    """1-indexed ranks of the two percentile bounds (type 1) among n sorted replicates: ceil(n alpha/2) and
    ceil(n (1 - alpha/2)), with alpha = 1 - confidence in exact arithmetic (10000 at 0.95 -> 250 and 9750)."""
    tail = (1 - _exact(confidence)) / 2
    return min(n, max(1, math.ceil(n * tail))), min(n, max(1, math.ceil(n * (1 - tail))))


def bootstrap_paired(units: list[tuple[float, float, int]], resamples: int, seed: int, confidence: float | Fraction) -> dict:
    """Paired percentile bootstrap over independent units (a group, or an item when there are no groups).

    `units`: (sum_reference, sum_treatment, n_items) per unit. Each replicate draws len(units) units with
    replacement using `random.Random(seed).random()` (its sequence is guaranteed stable across Python versions)
    and recomputes the mean difference and the relative difference of means. `rel` is None when a replicate has
    a reference total of 0 (the ratio is undefined there).
    """
    if not units:
        raise ValueError("bootstrap_paired: no units")
    if resamples < 1:
        raise ValueError("bootstrap_paired: resamples must be >= 1")
    rng = random.Random(seed)
    g = len(units)
    diffs: list[float] = []
    rels: list[float] = []
    undefined_rel = False
    for _ in range(resamples):
        sr = st = 0.0
        n = 0
        for _ in range(g):
            r, t, k = units[int(rng.random() * g)]
            sr += r
            st += t
            n += k
        diffs.append((st - sr) / n)
        if sr:
            rels.append((st / sr - 1) * 100)
        else:
            undefined_rel = True
    lo, hi = interval_ranks(resamples, confidence)
    diffs.sort()
    rels.sort()
    return {"diff": (diffs[lo - 1], diffs[hi - 1]), "rel": None if undefined_rel else (rels[lo - 1], rels[hi - 1])}


# ---------------------------------------------------------------- data contract

def describe(v: object) -> str:
    """Safe rendering of a value written inside the container: a number or a short id as is, anything else as type
    and size."""
    if v is None or isinstance(v, bool):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, str):
        return v if _SAFE_TOKEN.fullmatch(v) else f"<text, {len(v)} chars>"
    if isinstance(v, (list, tuple)):
        return "(" + ", ".join(describe(x) for x in v[:4]) + (", ..." if len(v) > 4 else "") + ")"
    return f"<{type(v).__name__}>"


def issue(level: str, code: str, message: str) -> dict:
    """One validation issue. The message is capped at MAX_MESSAGE characters."""
    if len(message) > MAX_MESSAGE:
        message = message[:MAX_MESSAGE - 3] + "..."
    return {"level": level, "code": code, "message": message}


def read_jsonl(path: Path) -> list[dict]:
    """JSON Lines reader. Splits on "\\n" only: U+2028, U+0085 and friends inside a JSON string are not line breaks."""
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if not line.strip():
            continue
        v = json.loads(line)
        if not isinstance(v, dict):
            raise ValueError(f"{path.name} line {i}: not an object")
        rows.append(v)
    return rows


MAX_INT = 2 ** 53  # the largest integer every JSON reader keeps exact; a larger one in a plan or an observation is refused


def _is_int(v: object) -> bool:
    """An integer (not a bool) of at most MAX_INT in absolute value: a count, a seed or an index is never larger, and
    an integer of hundreds of digits would overflow a float or never end a loop."""
    return isinstance(v, int) and not isinstance(v, bool) and -MAX_INT <= v <= MAX_INT


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_finite(v: object) -> bool:
    """A number that is a finite float: not NaN, not Infinity (json.loads reads 1e999 as inf) and not an integer too
    large to be one."""
    if not _is_number(v):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:
        return False


def needs_bootstrap(plan: dict) -> bool:
    """True when the plan resamples: it has a paired_measure analysis, or its accuracy margins are also judged on a
    bootstrap interval (see accuracy_bootstrap)."""
    return (any(isinstance(a, dict) and a.get("kind") == PAIRED_MEASURE for a in plan.get("analyses") or [])
            or accuracy_bootstrap(plan))


def accuracy_bootstrap(plan: dict) -> bool:
    """True when a paired_binary analysis with a pre-registered equivalence margin also gets a percentile bootstrap
    interval of its accuracy difference: the plan has a bootstrap block and at least one margin. Without either,
    the Newcombe interval is the only interval (plans written before this rule keep their output)."""
    margins = _raw_margins(plan)
    return plan.get("bootstrap") is not None and isinstance(margins, list) and len(margins) > 0


def _raw_margins(plan: dict) -> list:
    """The plan's equivalence margins as a list: `equivalence_margins` (one per analysis), or the single
    `equivalence_margin` object of plans written before the list (null = none)."""
    if "equivalence_margins" in plan:
        return plan["equivalence_margins"]
    legacy = plan.get("equivalence_margin")
    return [] if legacy is None else [legacy]


def _margin_problems(plan: dict) -> list[str]:
    """Each margin names a paired_binary analysis of the plan, once, with a positive margin in percentage points."""
    if "equivalence_margins" in plan and "equivalence_margin" in plan:
        return ["equivalence_margins and equivalence_margin: use only equivalence_margins"]
    margins = _raw_margins(plan)
    if not isinstance(margins, list):
        return ["equivalence_margins must be a list"]
    analyses = plan.get("analyses") if isinstance(plan.get("analyses"), list) else []
    binary = {a["id"] for a in analyses if isinstance(a, dict) and isinstance(a.get("id"), str) and a.get("kind") == PAIRED_BINARY}
    out: list[str] = []
    seen: set[str] = set()
    for i, m in enumerate(margins):
        where = f"equivalence_margins[{i}]"
        if not isinstance(m, dict) or set(m) != {"analysis_id", "margin", "unit"}:
            out.append(f"{where} must be an object with exactly analysis_id, margin and unit")
            continue
        aid = m["analysis_id"]
        if not isinstance(aid, str) or aid not in binary:
            out.append(f"{where}.analysis_id {describe(aid)} is not a paired_binary analysis of the plan")
        elif aid in seen:
            out.append(f"{where}.analysis_id {describe(aid)} is repeated (one margin per analysis)")
        else:
            seen.add(aid)
        if not (_is_finite(m["margin"]) and m["margin"] > 0):
            out.append(f"{where}.margin must be a finite number greater than 0")
        if m["unit"] != "percentage_points":
            out.append(f"{where}.unit must be percentage_points")
    return out


def equivalence_margins(plan: dict) -> dict[str, float]:
    """analysis id -> pre-registered equivalence margin, in percentage points (after validate_plan)."""
    return {m["analysis_id"]: m["margin"] for m in _raw_margins(plan)}


def equivalence(difference_pp: dict, margin: float, bootstrap_pp: dict | None = None, tolerant: bool = False) -> dict:
    """Equivalence at the analysis' own pre-registered margin: the confidence interval of the difference lies
    entirely inside (-margin, +margin). No interval reported means no conclusion.

    With a bootstrap interval (`bootstrap_pp`, see accuracy_bootstrap) both intervals must lie inside the margin and
    the bootstrap interval must have nonzero width. `intervals` holds the check of each one and `failed` names the
    intervals that failed. A failed check concludes "not equivalent"; otherwise an unreported interval concludes
    nothing.

    `tolerant` (a plan of the current track): a bound within COMPARISON_TOLERANCE of the margin is at the boundary, so
    it is not inside, and the block says so in `comparison`. A legacy plan keeps the strict float comparison its
    published analysis used, and no `comparison` key."""
    def inside(lo: float, hi: float) -> bool:
        if tolerant and (_close(lo, -margin) or _close(hi, margin)):
            return False
        return bool(-margin < lo and hi < margin)

    how = {"comparison": {"method": "float_tolerance", "tolerance": COMPARISON_TOLERANCE,
                          "rule": "a bound within the tolerance of the margin is at the boundary: not inside"}} if tolerant else {}
    lo, hi = difference_pp["ci_low"], difference_pp["ci_high"]
    newcombe_inside = None if lo is None or hi is None else inside(lo, hi)
    if bootstrap_pp is None:
        return {"margin_pp": margin, "unit": "percentage_points", "equivalent": newcombe_inside,
                "rule": "equivalent when the confidence interval of the difference lies entirely inside +/- margin",
                "pre_registered": True, **how}
    b_lo, b_hi = bootstrap_pp["ci_low"], bootstrap_pp["ci_high"]
    checks = [{"interval": "difference_pp", "inside_margin": newcombe_inside},
              {"interval": "difference_pp_bootstrap", "inside_margin": inside(b_lo, b_hi),
               "nonzero_width": b_hi - b_lo > _DEGENERATE_WIDTH}]
    failed = [c["interval"] for c in checks if c["inside_margin"] is False or c.get("nonzero_width") is False]
    concluded = False if failed else None if newcombe_inside is None else True
    return {"margin_pp": margin, "unit": "percentage_points", "equivalent": concluded,
            "rule": ("equivalent only when every interval of the difference lies entirely inside +/- margin: the Newcombe "
                     "interval (difference_pp) and the percentile bootstrap interval (difference_pp_bootstrap), and the "
                     "bootstrap interval has nonzero width; a zero-width bootstrap interval does not establish equivalence"),
            "pre_registered": True, "intervals": checks, "failed": failed, **how}


def equivalence_interval_policy(k: int, bonferroni: bool, level: float) -> dict:
    """Where the level of the intervals that decide equivalence came from, for k margins.

    - single_claim: one margin, nothing to adjust for; the level is the plan's confidence_level.
    - plan_families_bonferroni: k > 1 and the plan declares multiplicity families; the engine judged each margin at
      1 - (1 - confidence_level) / k (`level`).
    - plan_confidence_level: k > 1 in a legacy plan; the level is the one the plan fixed and the engine added no
      adjustment. The engine does not say what the plan meant by that level: the plan does."""
    if bonferroni:
        return {"source": "plan_families_bonferroni", "confidence_level": level, "additional_adjustment_applied": True,
                "reason": f"{k} equivalence claims and multiplicity families declared in the plan: each margin is judged on "
                          f"intervals at 1 - (1 - confidence_level) / {k}"}
    if k == 1:
        return {"source": "single_claim", "confidence_level": level, "additional_adjustment_applied": False,
                "reason": "one equivalence claim: the interval is at the plan's confidence_level and there is nothing to adjust for"}
    return {"source": "plan_confidence_level", "confidence_level": level, "additional_adjustment_applied": False,
            "reason": f"{k} equivalence claims in a plan that declares no multiplicity families: the interval level is the one "
                      "fixed in the plan (confidence_level), and the engine applied no additional adjustment, to avoid "
                      "adjusting twice; what that level accounts for is stated by the plan, not by the engine"}


def _multiplicity_problems(plan: dict) -> list[str]:
    """`multiplicity` is optional. When present: method holm, alpha in (0, 1), families with unique ids; every
    analysis of a family exists, is confirmatory and has a p-value (see P_VALUE_KINDS), and every confirmatory analysis
    with a p-value is in exactly one family. The earlier form {method, family} is only checked for shape."""
    if "multiplicity" not in plan:
        return []
    m = plan["multiplicity"]
    if not isinstance(m, dict):
        return ["multiplicity must be an object with method, alpha and families"]
    if "families" not in m:
        if set(m) != {"method", "family"}:
            return ["multiplicity must have exactly method, alpha and families (or method and family, the earlier form)"]
        out = []
        if m["method"] not in LEGACY_MULTIPLICITY_METHODS:
            out.append(f"multiplicity.method {describe(m['method'])} must be one of {', '.join(LEGACY_MULTIPLICITY_METHODS)} in the earlier form")
        if not (isinstance(m["family"], list) and all(isinstance(x, str) for x in m["family"])):
            out.append("multiplicity.family must be a list of analysis ids")
        return out
    out: list[str] = []
    if set(m) != {"method", "alpha", "families"}:
        out.append(f"multiplicity must have exactly method, alpha and families, got {describe(sorted(m))}")
    if m.get("method") not in MULTIPLICITY_METHODS:
        out.append(f"multiplicity.method {describe(m.get('method'))} must be one of {', '.join(MULTIPLICITY_METHODS)}")
    if not (_is_number(m.get("alpha")) and 0 < m["alpha"] < 1):
        out.append("multiplicity.alpha must be a number strictly between 0 and 1")
    families = m.get("families")
    if not isinstance(families, list):
        out.append("multiplicity.families must be a list")
        return out
    analyses = plan.get("analyses") if isinstance(plan.get("analyses"), list) else []
    by_id = {a["id"]: a for a in analyses if isinstance(a, dict) and isinstance(a.get("id"), str)}
    family_ids: set[str] = set()
    member_of: dict[str, str] = {}
    for i, f in enumerate(families):
        where = f"multiplicity.families[{i}]"
        if not isinstance(f, dict) or set(f) != {"id", "analyses"}:
            out.append(f"{where} must be an object with exactly id and analyses")
            continue
        fid = f["id"]
        if not (isinstance(fid, str) and _SAFE_TOKEN.fullmatch(fid)):
            out.append(f"{where}.id must be a non-empty id (letters, digits and . _ : -, up to 80 characters)")
        elif fid in family_ids:
            out.append(f"{where}.id {describe(fid)} is repeated")
        else:
            family_ids.add(fid)
        members = f["analyses"]
        if not (isinstance(members, list) and members):
            out.append(f"{where}.analyses must be a non-empty list")
            continue
        for j, aid in enumerate(members):
            w = f"{where}.analyses[{j}]"
            a = by_id.get(aid) if isinstance(aid, str) else None
            if a is None:
                out.append(f"{w} {describe(aid)} is not an analysis of the plan")
                continue
            if a.get("confirmatory") is not True:
                out.append(f"{w} {describe(aid)} is not confirmatory: only confirmatory analyses enter a family")
            if a.get("kind") not in P_VALUE_KINDS:
                out.append(f"{w} {describe(aid)} has no p-value ({describe(a.get('kind'))}; only {', '.join(P_VALUE_KINDS)} has a test)")
            if aid in member_of:
                out.append(f"{w} {describe(aid)} is already in family {describe(member_of[aid])} (one family per analysis)")
            else:
                member_of[aid] = fid if isinstance(fid, str) else str(i)
    for aid, a in by_id.items():
        if a.get("confirmatory") is True and a.get("kind") in P_VALUE_KINDS and aid not in member_of:
            out.append(f"multiplicity.families: the confirmatory analysis {describe(aid)} has a p-value and is in no family")
    return out


def published_intervals(plan: dict, a: dict) -> list[str]:
    """Names of the estimates with an interval that the engine reports for one analysis of the plan."""
    if a.get("kind") == PAIRED_BINARY:
        margins = _raw_margins(plan)
        with_margin = isinstance(margins, list) and any(isinstance(m, dict) and m.get("analysis_id") == a.get("id") for m in margins)
        return ["difference_pp"] + (["difference_pp_bootstrap"] if with_margin and accuracy_bootstrap(plan) else [])
    return list(QUANTITIES.get(a.get("kind"), {})) if isinstance(a.get("kind"), str) else []


def equivalence_level(plan: dict) -> float | None:
    """Level of the intervals that decide the equivalence margins of a plan of the current track: confidence_level
    with one margin, 1 - (1 - confidence_level) / k with k > 1 (Bonferroni, see run). None when it cannot be computed
    (confidence_level or the margins are invalid; validate_plan reports that)."""
    c = plan.get("confidence_level")
    margins = _raw_margins(plan)
    if not (_is_number(c) and 0 < c < 1 and isinstance(margins, list)):
        return None
    k = len(margins)
    return float(c) if k <= 1 else float(1 - (1 - _exact(c)) / k)


def _decision_rule_problems(plan: dict) -> list[str]:
    """`decision_rules` of a plan of the current track (see SCHEMA_DECISION_RULE). Null only when no analysis is
    confirmatory. Every clause reads a confirmatory analysis and is coherent with the fields that the engine executes:
    a margin clause repeats the margin of equivalence_margins, names every interval the engine judges and states the
    level it uses; a test clause repeats the family, alpha and method of `multiplicity`; a threshold clause names a
    quantity of the analysis in its unit. A margin of a confirmatory analysis that no clause uses, and an interval
    declared descriptive that a clause decides on, are conflicts. Each message starts with the path of the field."""
    if "decision_rules" not in plan:
        return []  # REQUIRED_CURRENT reports it
    analyses = plan.get("analyses") if isinstance(plan.get("analyses"), list) else []
    by_id = {a["id"]: a for a in analyses if isinstance(a, dict) and isinstance(a.get("id"), str)}
    confirmatory = {aid for aid, a in by_id.items() if a.get("confirmatory") is True}
    d = plan["decision_rules"]
    if d is None:
        return ["decision_rules must be an object: the plan has a confirmatory analysis, and the decision of the study "
                "cannot be left to free text"] if confirmatory else []
    if not isinstance(d, dict) or set(d) != set(RULE_KEYS):
        return [f"decision_rules must be null or an object with exactly {', '.join(RULE_KEYS)}"]
    if not confirmatory:
        return ["decision_rules must be null: the plan has no confirmatory analysis for a rule to read"]
    out: list[str] = []
    if d["schema"] != SCHEMA_DECISION_RULE:
        out.append(f"decision_rules.schema {describe(d['schema'])} is not supported: must be {SCHEMA_DECISION_RULE}")
    for key, accepted in (("on_missing_data", ON_UNAVAILABLE), ("on_interval_not_computable", ON_UNAVAILABLE), ("on_inconclusive", ON_INCONCLUSIVE)):
        if not (isinstance(d[key], str) and d[key] in accepted):
            out.append(f"decision_rules.{key} {describe(d[key])} must be one of {', '.join(accepted)}")
    where_rule = "decision_rules.primary_decision_rule"
    rule = d["primary_decision_rule"]
    clauses: list = []
    if not isinstance(rule, dict) or set(rule) != {"combine", "clauses"}:
        out.append(f"{where_rule} must be an object with exactly combine and clauses")
    else:
        if not (isinstance(rule["combine"], str) and rule["combine"] in RULE_COMBINE):
            out.append(f"{where_rule}.combine {describe(rule['combine'])} must be one of {', '.join(RULE_COMBINE)}")
        if isinstance(rule["clauses"], list) and 1 <= len(rule["clauses"]) <= MAX_CLAUSES:
            clauses = rule["clauses"]
        else:
            out.append(f"{where_rule}.clauses must be a list of 1 to {MAX_CLAUSES} clauses")
    raw_margins = _raw_margins(plan)
    margins = {m["analysis_id"]: m.get("margin") for m in raw_margins if isinstance(m, dict) and isinstance(m.get("analysis_id"), str)} \
        if isinstance(raw_margins, list) else {}
    mult = plan.get("multiplicity") if isinstance(plan.get("multiplicity"), dict) else {}
    family_of: dict[str, str] = {}
    for f in mult.get("families") if isinstance(mult.get("families"), list) else []:
        if isinstance(f, dict) and isinstance(f.get("id"), str) and isinstance(f.get("analyses"), list):
            family_of.update({x: f["id"] for x in f["analyses"] if isinstance(x, str)})
    level = equivalence_level(plan)
    ids: set[str] = set()
    deciding: set[tuple[str, str]] = set()
    with_margin_clause: set[str] = set()
    for i, c in enumerate(clauses):
        where = f"{where_rule}.clauses[{i}]"
        if not isinstance(c, dict):
            out.append(f"{where} must be an object")
            continue
        kind_of_clause = c.get("type")
        if not (isinstance(kind_of_clause, str) and kind_of_clause in CLAUSE_KEYS):
            out.append(f"{where}.type {describe(kind_of_clause)} must be one of {', '.join(CLAUSE_KEYS)}")
            continue
        if set(c) != set(CLAUSE_KEYS[kind_of_clause]):
            out.append(f"{where} ({kind_of_clause}) must have exactly {', '.join(CLAUSE_KEYS[kind_of_clause])}")
            continue
        cid = c["id"]
        if not (isinstance(cid, str) and _SAFE_TOKEN.fullmatch(cid)):
            out.append(f"{where}.id must be a non-empty id (letters, digits and . _ : -, up to 80 characters)")
        elif cid in ids:
            out.append(f"{where}.id {describe(cid)} is repeated")
        else:
            ids.add(cid)
        aid = c["analysis_id"]
        a = by_id.get(aid) if isinstance(aid, str) else None
        if a is None:
            out.append(f"{where}.analysis_id {describe(aid)} is not an analysis of the plan")
            continue
        if aid not in confirmatory:
            out.append(f"{where}.analysis_id {describe(aid)} is not confirmatory: the rule of the study reads confirmatory analyses only")
            continue
        if kind_of_clause == CLAUSE_INTERVAL:
            if aid not in margins:
                out.append(f"{where}: the rule says an interval inside the margin decides, and {describe(aid)} has no margin in equivalence_margins")
                continue
            with_margin_clause.add(aid)
            expected = published_intervals(plan, a)
            deciding.update((aid, x) for x in expected)
            if not (_is_number(c["margin"]) and c["margin"] == margins[aid]):
                out.append(f"{where}.margin {describe(c['margin'])} differs from equivalence_margins ({describe(margins[aid])} for {describe(aid)})")
            if c["unit"] != "percentage_points":
                out.append(f"{where}.unit must be percentage_points")
            named = c["intervals"]
            if not (isinstance(named, list) and all(isinstance(x, str) for x in named) and sorted(named) == sorted(expected)):
                out.append(f"{where}.intervals must be exactly {', '.join(expected)}: the margin is judged on every interval "
                           "the engine computes for the analysis")
            if level is not None and not (_is_finite(c["decision_level"]) and abs(c["decision_level"] - level) <= LEVEL_TOLERANCE):
                out.append(f"{where}.decision_level must be {level!r}: confidence_level {plan['confidence_level']!r} with "
                           f"{len(raw_margins)} equivalence margins (1 - (1 - confidence_level) / k when k > 1)")
        elif kind_of_clause == CLAUSE_TEST:
            if a.get("kind") not in P_VALUE_KINDS:
                out.append(f"{where}.analysis_id {describe(aid)} has no p-value (only {', '.join(P_VALUE_KINDS)} has a test)")
                continue
            if not (isinstance(c["family"], str) and family_of.get(aid) == c["family"]):
                out.append(f"{where}.family {describe(c['family'])} is not the multiplicity family of {describe(aid)}")
            if not (_is_number(c["alpha"]) and c["alpha"] == mult.get("alpha")):
                out.append(f"{where}.alpha {describe(c['alpha'])} differs from multiplicity.alpha")
            if not (isinstance(c["adjustment"], str) and c["adjustment"] in MULTIPLICITY_METHODS and c["adjustment"] == mult.get("method")):
                out.append(f"{where}.adjustment {describe(c['adjustment'])} must be multiplicity.method ({', '.join(MULTIPLICITY_METHODS)})")
        else:
            units = QUANTITIES.get(a.get("kind"), {}) if isinstance(a.get("kind"), str) else {}
            quantity = c["quantity"]
            known = isinstance(quantity, str) and quantity in units
            if not known:
                out.append(f"{where}.quantity {describe(quantity)} is not a quantity of a {describe(a.get('kind'))} analysis ({', '.join(units)})")
            elif c["unit"] != units[quantity]:
                out.append(f"{where}.unit must be {units[quantity]} for {quantity}")
            statistic, comparison = c["statistic"], c["comparison"]
            if not (isinstance(statistic, str) and statistic in STATISTICS):
                out.append(f"{where}.statistic {describe(statistic)} must be one of {', '.join(STATISTICS)}")
            elif known and statistic != "estimate":
                deciding.add((aid, quantity))
            if not (isinstance(comparison, str) and comparison in COMPARISONS):
                out.append(f"{where}.comparison {describe(comparison)} must be one of {', '.join(COMPARISONS)}")
            elif statistic == "interval" and comparison in ("abs_gt", "abs_ge"):
                out.append(f"{where}.comparison {comparison} with statistic interval is ambiguous (an interval around zero has both "
                           "bounds far from zero): compare one bound")
            if not _is_finite(c["threshold"]):
                out.append(f"{where}.threshold must be a finite number")
    for aid in margins:
        if aid in confirmatory and aid not in with_margin_clause:
            out.append(f"decision_rules: equivalence_margins has a margin for the confirmatory analysis {describe(aid)} and no "
                       "interval_within_margin clause uses it")
    descriptive = d["descriptive_intervals"]
    if not isinstance(descriptive, list):
        out.append("decision_rules.descriptive_intervals must be a list")
        return out
    seen: set[tuple[str, str]] = set()
    for i, x in enumerate(descriptive):
        where = f"decision_rules.descriptive_intervals[{i}]"
        if not isinstance(x, dict) or set(x) != {"analysis_id", "interval"}:
            out.append(f"{where} must be an object with exactly analysis_id and interval")
            continue
        aid, name = x["analysis_id"], x["interval"]
        a = by_id.get(aid) if isinstance(aid, str) else None
        if a is None:
            out.append(f"{where}.analysis_id {describe(aid)} is not an analysis of the plan")
            continue
        reported = published_intervals(plan, a)
        if not (isinstance(name, str) and name in reported):
            out.append(f"{where}.interval {describe(name)} is not an interval the engine reports for {describe(aid)} ({', '.join(reported)})")
        elif (aid, name) in seen:
            out.append(f"{where}: {name} of {describe(aid)} is repeated")
        elif (aid, name) in deciding:
            out.append(f"{where}: {name} of {describe(aid)} decides in the rule and cannot be declared descriptive")
        else:
            seen.add((aid, name))
    return out


def _close(value: float, target: float) -> bool:
    """True when two floats are the same number up to COMPARISON_TOLERANCE: |value - target| <= tolerance * max(1, |target|)."""
    return abs(value - target) <= COMPARISON_TOLERANCE * max(1.0, abs(target))


def _compare(value: float | Fraction, comparison: str, threshold: float | Fraction) -> bool:
    """One comparison of a threshold clause; the `abs_` forms compare the absolute value. Two Fractions are compared
    exactly. With a float (an interval bound), a value within COMPARISON_TOLERANCE of the threshold is equal to it:
    le and ge hold there, lt and gt do not, whatever the last binary digits say."""
    v = abs(value) if comparison.startswith("abs_") else value
    op = comparison[4:] if comparison.startswith("abs_") else comparison
    exact = isinstance(v, Fraction) and isinstance(threshold, Fraction)
    equal = v == threshold if exact else _close(float(v), float(threshold))
    if equal:
        return op in ("le", "ge")
    return v < threshold if op in ("lt", "le") else v > threshold


def _exact_estimate(body: dict, quantity: str) -> Fraction:
    """The estimate of a quantity as an exact rational of the integer totals the analysis publishes (the same totals
    the float estimate was computed from). The published estimate stays the float; this is what a threshold clause
    compares, so that 115 against 100 tokens is +15% exactly and not 14.999999999999991. Asked only for an estimate
    that was published: with a reference total of 0 no relative difference is, and study_decision stops before this
    (interval_not_computable)."""
    n = body["n_pairs"]
    if quantity == "difference_pp":
        return Fraction(100 * (body["treatment"]["correct"] - body["reference"]["correct"]), n)
    if quantity == "rate_pct":
        return Fraction(100 * body["flips"], n)
    gap = body["treatment"]["total"] - body["reference"]["total"]
    if quantity == "difference":
        return Fraction(gap, n)
    return Fraction(100 * gap, body["reference"]["total"])


def excluded_above_limit(collection: dict | None) -> dict[str, dict]:
    """analysis id -> the counts of an analysis whose excluded pairs are above exclusion_policy.max_excluded_fraction,
    read from the `exclusions` check of collection_check (the inputs of a clause that is inconclusive for it):
    `limit_numerator` over `planned_pairs` is what was compared with the limit (excluded pairs, pairs with an invalid
    side counted as wrong and pairs without the measure, each pair once)."""
    checks = collection["checks"] if collection else []
    observed = next((c["observed"] for c in checks if c["check"] == "exclusions"), None) or []
    limit = next((c["planned"] or {} for c in checks if c["check"] == "exclusions"), {}).get(POLICY_LIMIT)
    compared = exclusion_limits(collection)
    return {x["analysis_id"]: {"excluded_pairs": sum(x["excluded_by_status"].values()),
                               "missing_measure_pairs": x["missing_measure_pairs"], "planned_pairs": x["planned_pairs"],
                               "excluded_fraction": x["excluded_fraction"], POLICY_LIMIT: limit,
                               "invalid_counted_as_wrong_pairs": compared[x["analysis_id"]]["numerator_parts"]["invalid_counted_as_wrong"],
                               "limit_numerator": compared[x["analysis_id"]]["numerator"]}
            for x in observed if x.get("above_limit")}


def exclusion_limits(collection: dict | None) -> dict[str, dict]:
    """analysis id -> its `exclusion_limit` block (limit, numerator, denominator, observed fraction, exclusions per
    reason and per condition, clauses affected), read from the `exclusions` check of collection_check. Empty when the
    plan has no limit (a legacy plan, or no exclusion policy) or the check could not be made."""
    checks = collection["checks"] if collection else []
    block = next((entry.get("exclusion_limit") for entry in checks if entry["check"] == "exclusions"), None) or {}
    return {x["analysis_id"]: {k: v for k, v in x.items() if k != "analysis_id"} for x in block.get("analyses", [])}


def combine_outcome(combine: str, results: list[str]) -> str:
    """The outcome of the study from the results of its clauses (see COMBINE_RULES).

    all: one not_met gives not_met; else one inconclusive gives inconclusive; else met.
    any: one met gives met; else one inconclusive gives inconclusive; else not_met.
    So an inconclusive clause is never worth met: with `all` the study is at most inconclusive, and with `any` the
    study is met only through a clause that is met itself."""
    if combine not in RULE_COMBINE:
        raise ValueError(f"combine_outcome: combine must be one of {', '.join(RULE_COMBINE)}, got {describe(combine)}")
    if not results or any(r not in (MET, NOT_MET, INCONCLUSIVE) for r in results):
        raise ValueError(f"combine_outcome: every result must be {MET}, {NOT_MET} or {INCONCLUSIVE}, and there must be at least one")
    decisive, other = (NOT_MET, MET) if combine == "all" else (MET, NOT_MET)
    return decisive if decisive in results else INCONCLUSIVE if INCONCLUSIVE in results else other


def study_decision(plan: dict, analyses: list[dict], confidence: float, legacy: bool = False,
                   over: dict[str, dict] | None = None) -> dict:
    """The `study_decision` block of analysis.json: the decision of the STUDY by the plan's `decision_rules`, apart from
    the decision of each test (`test.decision`) and of each margin (`equivalence.equivalent`), which are its inputs.
    `analyses` are the analyses of the output (after Holm). `over` is excluded_above_limit of the collection: a clause
    that reads one of its analyses is inconclusive (`reason` excluded_above_limit, the counts in `inputs`), whatever
    on_missing_data says: the plan fixed how much of the sample may be lost before the result stops deciding.

    Each clause is met, not_met or inconclusive, with the numbers it read (`inputs`):
    - interval_within_margin: the equivalence decision of the analysis, at its interval_level;
    - test_rejects: the Holm decision of the test in its family;
    - effect_threshold: the estimate, or the bounds of its interval at confidence_level, against the threshold.
    A clause whose analysis is not labelled confirmatory (not pre-registered), or whose test left its family, has no
    input (`reason` missing_data) and is worth on_missing_data. A clause whose estimate or interval was not reported
    (`reason` interval_not_computable) is worth on_interval_not_computable. `combine` all: one not_met gives not_met,
    else one inconclusive gives inconclusive, else met; any: one met gives met, else one inconclusive gives
    inconclusive, else not_met (combine_outcome; the rule applied is written in `combine_rule`). An inconclusive study
    is reported as inconclusive (on_inconclusive). No value the plan may give to on_missing_data,
    on_interval_not_computable or on_inconclusive makes a clause without input worth met, and nothing outside the plan
    and the data (an approval, a review) enters this function.

    `inconclusive_clauses` and `not_met_clauses` name, at the level of the study, the clauses that are inconclusive or
    not met (id and reason; empty lists when there is none): with `combine` any the outcome may be met through one
    clause while another is inconclusive (above the limit, say), and the outcome alone would not show it.

    `interval_roles` says, for every interval reported, whether a clause decides on it or it is descriptive.
    A legacy plan declares no rule and gets none: `outcome` null, `reason` not_declared_legacy."""
    if plan_track(plan, legacy) == TRACK_LEGACY:
        return {"schema": None, "source": "none", "outcome": None, "reason": "not_declared_legacy", "clauses": [], "interval_roles": []}
    d = plan["decision_rules"]
    if d is None:
        return {"schema": SCHEMA_DECISION_RULE, "source": "plan", "outcome": None, "reason": "no_confirmatory_analysis",
                "clauses": [], "inconclusive_clauses": [], "not_met_clauses": [], "interval_roles": []}
    by_id = {a["id"]: a for a in analyses}
    over = over or {}
    deciding: set[tuple[str, str]] = set()
    results: list[dict] = []
    for c in d["primary_decision_rule"]["clauses"]:
        body = by_id[c["analysis_id"]]
        result: str | None = None
        reason: str | None = None
        inputs: dict | None = None
        if c["type"] == CLAUSE_INTERVAL:
            deciding.update((c["analysis_id"], x) for x in c["intervals"])
        elif c["type"] == CLAUSE_THRESHOLD and c["statistic"] != "estimate":
            deciding.add((c["analysis_id"], c["quantity"]))
        if body["label"] != "confirmatory" or (c["type"] == CLAUSE_TEST and "decision" not in body["test"]):
            reason = "missing_data"
        elif c["analysis_id"] in over:
            reason = REASON_ABOVE_LIMIT
            inputs = dict(over[c["analysis_id"]])
        elif c["type"] == CLAUSE_INTERVAL:
            e = body["equivalence"]
            source = e.get("decision_intervals", body)
            inputs = {"margin": e["margin_pp"], "unit": e["unit"], "decision_level": e["interval_level"],
                      "intervals": [{"interval": x, "ci_low": source[x]["ci_low"], "ci_high": source[x]["ci_high"]}
                                    for x in ("difference_pp", "difference_pp_bootstrap") if x in source],
                      "equivalent": e["equivalent"],
                      "comparison_method": e["comparison"]["method"], "tolerance": e["comparison"]["tolerance"]}
            if e["equivalent"] is None:
                reason = "interval_not_computable"
            else:
                result = MET if e["equivalent"] else NOT_MET
        elif c["type"] == CLAUSE_TEST:
            t = body["test"]
            inputs = {"p_value": t["p_value"], "p_holm": t["p_holm"], "family": t["family"], "m": t["m"], "alpha": t["alpha"],
                      "adjustment": c["adjustment"], "decision": t["decision"]}
            result = MET if t["decision"] == "reject" else NOT_MET
        else:
            q = body[c["quantity"]]
            values = [q["ci_low"], q["ci_high"]] if c["statistic"] == "interval" else [q[c["statistic"]]]
            inputs = {"quantity": c["quantity"], "statistic": c["statistic"], "comparison": c["comparison"], "threshold": c["threshold"],
                      "unit": c["unit"], "values": values}
            if c["statistic"] != "estimate":
                inputs["confidence_level"] = confidence
            if any(v is None for v in values):
                reason = "interval_not_computable"
            elif c["statistic"] == "estimate":
                # the estimate comes from integer totals: decided in exact arithmetic against the decimal of the plan
                exact = _exact_estimate(body, c["quantity"])
                inputs.update({"comparison_method": "exact_rational", "exact_value": f"{exact.numerator}/{exact.denominator}"})
                result = MET if _compare(exact, c["comparison"], _exact(c["threshold"])) else NOT_MET
            else:
                # an interval bound is a float (score limits, bootstrap replicates): compared with the tolerance
                inputs.update({"comparison_method": "float_tolerance", "tolerance": COMPARISON_TOLERANCE})
                result = MET if all(_compare(v, c["comparison"], c["threshold"]) for v in values) else NOT_MET
        if reason == REASON_ABOVE_LIMIT:
            result = INCONCLUSIVE
        elif reason is not None:
            unavailable = d["on_missing_data"] if reason == "missing_data" else d["on_interval_not_computable"]
            result = INCONCLUSIVE if unavailable == "inconclusive" else NOT_MET
        results.append({"id": c["id"], "type": c["type"], "analysis_id": c["analysis_id"], "result": result, "reason": reason, "inputs": inputs})
    combine = d["primary_decision_rule"]["combine"]
    outcome = combine_outcome(combine, [r["result"] for r in results])
    declared = {(x["analysis_id"], x["interval"]) for x in d["descriptive_intervals"]}
    roles = [{"analysis_id": a["id"], "interval": x, "role": "decision" if (a["id"], x) in deciding else "descriptive",
              "declared_descriptive": (a["id"], x) in declared}
             for a in analyses for x in ("difference_pp", "difference_pp_bootstrap", "difference", "relative_difference_pct", "rate_pct") if x in a]
    return {"schema": SCHEMA_DECISION_RULE, "source": "plan", "outcome": outcome, "reason": None, "combine": combine,
            "combine_rule": COMBINE_RULES[combine],
            "p_values_decide": any(c["type"] == CLAUSE_TEST for c in d["primary_decision_rule"]["clauses"]), "clauses": results,
            "inconclusive_clauses": [{"id": r["id"], "reason": r["reason"]} for r in results if r["result"] == INCONCLUSIVE],
            "not_met_clauses": [{"id": r["id"], "reason": r["reason"]} for r in results if r["result"] == NOT_MET],
            "interval_roles": roles,
            "handling": {k: d[k] for k in ("on_missing_data", "on_interval_not_computable", "on_inconclusive")}}


def multiplicity_families(plan: dict, labels: dict[str, str]) -> tuple[dict, list[dict]]:
    """The `multiplicity` block of analysis.json and its warn issues (after validate_plan).

    Only analyses labelled confirmatory (confirmatory in the plan and pre-registered) with a p-value are adjusted.
    Families declared in the plan (source "plan") keep their ids; a declared member that is not labelled confirmatory
    leaves the family with a warning.

    A legacy plan declares no families, and the engine does not write a protocol for it:
    - earlier form with method holm (kept as `legacy_declaration`): Holm was pre-registered, so it is applied (source
      "default"): one family with every confirmatory analysis that has a p-value, alpha DEFAULT_ALPHA, with the warning
      multiplicity_default, and multiplicity_legacy_family_differs when the declared family is not that set of tests
      (see additional_analysis for the declared size as a sensitivity convention);
    - method none, or no `multiplicity` at all: no correction was pre-registered, so none is applied (method "none",
      no family): the tests keep their raw p-value and get no Holm decision. With two or more confirmatory tests the
      warning multiplicity_legacy_none says so, and the Holm the engine can compute goes to additional_analysis."""
    testable = [a["id"] for a in plan["analyses"] if a["kind"] in P_VALUE_KINDS and labels[a["id"]] == "confirmatory"]
    declared = plan.get("multiplicity")
    issues: list[dict] = []
    if isinstance(declared, dict) and "families" in declared:
        families = []
        for f in declared["families"]:
            kept = [x for x in f["analyses"] if x in testable]
            left = [x for x in f["analyses"] if x not in testable]
            if left:
                issues.append(issue(WARN, "multiplicity_not_preregistered",
                                    f"multiplicity family {describe(f['id'])}: {describe(left)} not pre-registered as confirmatory, "
                                    f"reported as exploratory outside the family (m = {len(kept)})"))
            families.append({"id": f["id"], "analyses": kept, "m": len(kept)})
        return {"method": declared["method"], "alpha": declared["alpha"], "source": "plan", "families": families}, issues
    if not (isinstance(declared, dict) and declared["method"] == "holm"):
        block = {"method": "none", "alpha": None, "source": "legacy_declaration" if isinstance(declared, dict) else "not_declared",
                 "families": []}
        if isinstance(declared, dict):
            block["legacy_declaration"] = {"method": declared["method"], "family": list(declared["family"])}
        if len(testable) > 1:
            said = "declares multiplicity.method none" if isinstance(declared, dict) else "declares no multiplicity"
            issues.append(issue(WARN, "multiplicity_legacy_none",
                                f"legacy plan {said} and has {len(testable)} confirmatory tests: each keeps its raw p-value, as "
                                "planned, with no adjusted decision. The Holm adjustment is in additional_analysis as a "
                                "sensitivity analysis added after the fact, not pre-registered"))
        return block, issues
    family = list(declared["family"])
    block = {"method": "holm", "alpha": DEFAULT_ALPHA, "source": "default",
             "families": [{"id": DEFAULT_FAMILY, "analyses": testable, "m": len(testable)}] if testable else [],
             "legacy_declaration": {"method": declared["method"], "family": family}}
    if testable:
        issues.append(issue(WARN, "multiplicity_default",
                            "multiplicity uses the earlier {method, family} form, which declares no families: the default "
                            f"applies: Holm over one family ({DEFAULT_FAMILY}) with the {len(testable)} confirmatory analyses that "
                            f"have a p-value, alpha {DEFAULT_ALPHA}"))
        if set(family) != set(testable):
            untested = len([x for x in family if x not in testable])
            undeclared = len([x for x in testable if x not in family])
            issues.append(issue(WARN, "multiplicity_legacy_family_differs",
                                f"the declared Holm family has {len(family)} analyses; {untested} of them are not a confirmatory "
                                f"test with a p-value and {undeclared} tested analyses are not in it. Holm runs on the tests that "
                                f"have a p-value (m = {len(testable)}); the declared size is in additional_analysis as a "
                                "sensitivity convention"))
    return block, issues


def additional_analysis(plan: dict, labels: dict[str, str], tests: dict[str, dict], legacy: bool = False) -> list[dict]:
    """The `additional_analysis` block of analysis.json: what the engine computed and the plan did not pre-register,
    kept apart from the analyses and never a decision of the study. Empty for a plan of the current track. `tests` maps
    an analysis id to its `test` block.

    - holm_post_hoc: a legacy plan that declared no correction (method none, or no `multiplicity`) with two or more
      confirmatory tests. Holm over those tests at DEFAULT_ALPHA, as a sensitivity analysis added after the fact.
    - holm_declared_family_size: a legacy plan that declared Holm over a family larger than its tests with a p-value
      (piece 18: four ids, two tests). Holm with m = the declared size (see holm), as a sensitivity convention; the
      decision of each test stays the one with m = the tests that have a p-value."""
    if plan_track(plan, legacy) == TRACK_CURRENT:
        return []
    testable = [a["id"] for a in plan["analyses"] if a["kind"] in P_VALUE_KINDS and labels[a["id"]] == "confirmatory"]
    declared = plan.get("multiplicity")
    raw = {x: tests[x]["p_value"] for x in testable}

    def entry(adjusted: dict[str, float], **fields) -> dict:
        return {"kind": "holm", "pre_registered": False, **fields, "alpha": DEFAULT_ALPHA,
                "alpha_source": "default of the engine: the plan declares no alpha",
                "results": [{"analysis_id": x, "p_value": raw[x], "p_holm": adjusted[x], "decision": holm_decision(adjusted[x], DEFAULT_ALPHA)}
                            for x in testable]}

    if not (isinstance(declared, dict) and declared["method"] == "holm"):
        if len(testable) < 2:
            return []
        return [entry(holm(raw), id="holm_post_hoc", status="post_hoc_sensitivity",
                      label="sensitivity analysis added after the fact, not pre-registered: the plan declared no multiplicity "
                            "correction. It is not a decision of the study",
                      family={"id": DEFAULT_FAMILY, "analyses": testable, "m": len(testable)})]
    family = list(declared["family"])
    size = len(set(family) | set(testable))
    if not testable or size == len(testable):
        return []
    return [entry(holm(raw, m=size), id="holm_declared_family_size", status="sensitivity_convention",
                  label="sensitivity convention, not pre-registered in this form: Holm with m = the size of the declared family, "
                        "the analyses without a p-value ranked last (an upper bound of each adjusted p-value). The decision of "
                        "each test uses m = the tests that have a p-value",
                  family={"id": DEFAULT_FAMILY, "declared": family, "analyses": testable, "m": size})]


def historical_decision(plan: dict, analyses: list[dict], legacy: bool = False) -> dict | None:
    """The `historical_decision` block of analysis.json, for a legacy plan only (null in a plan of the current track,
    which has study_decision): what the historical plan decided with, as computed, in one place. `analyses` are the
    analyses of the output.

    - tests: each confirmatory test with its raw p-value; p_holm, m, alpha and decision only when the plan
      pre-registered Holm in the earlier form (null otherwise: the Holm the engine can add is in additional_analysis).
      That form names the method and a list of analyses, and no alpha: `alpha_source` is "engine_default" (DEFAULT_ALPHA),
      `m` is the number of confirmatory tests that have a p-value and `m_declared` the size of the list the plan
      wrote (they differ when the list names analyses without a p-value);
    - equivalence: each confirmatory analysis with a margin, at the level of the plan, as `equivalence` reports it.
    Nothing here is a rule of the study: a legacy plan declared none. `note` says what came from the plan and what is
    a default of the engine."""
    if plan_track(plan, legacy) == TRACK_CURRENT:
        return None
    declared = plan.get("multiplicity")
    holm_declared = isinstance(declared, dict) and declared["method"] == "holm"
    confirmatory = [a for a in analyses if a["label"] == "confirmatory"]
    said = (f"The plan pre-registered Holm in the earlier form: the method comes from the plan; alpha {DEFAULT_ALPHA} is the "
            "default of the engine, because that form declares no alpha (alpha_source); m is the number of confirmatory tests "
            "that have a p-value, counted by the engine, and m_declared is the size of the family the plan wrote"
            if holm_declared else
            "The plan pre-registered no multiplicity correction: p_holm, m, alpha and decision are null, and the Holm the "
            "engine can compute is in additional_analysis, added after the fact")
    return {"source": "legacy_plan",
            "note": "what the historical plan decides with, as computed: the raw p-value of each confirmatory test and each "
                    "equivalence margin on the intervals at the level of the plan (margins and level come from the plan). "
                    + said,
            "multiplicity_pre_registered": declared["method"] if isinstance(declared, dict) else None,
            "tests": [{"analysis_id": a["id"], "p_value": a["test"]["p_value"],
                       "p_holm": a["test"].get("p_holm"), "m": a["test"].get("m"),
                       "m_declared": len(declared["family"]) if holm_declared else None,
                       "alpha": a["test"].get("alpha"), "alpha_source": "engine_default" if holm_declared else None,
                       "decision": a["test"].get("decision")}
                      for a in confirmatory if "test" in a],
            "equivalence": [{"analysis_id": a["id"], "margin_pp": a["equivalence"]["margin_pp"],
                             "interval_level": a["equivalence"]["interval_level"], "equivalent": a["equivalence"]["equivalent"]}
                            for a in confirmatory if "equivalence" in a]}


def _plan_tree() -> dict:
    """PLAN_FIELDS as a tree: segment -> children ({} for a field the engine does not look inside)."""
    root: dict = {}
    for path in PLAN_FIELDS:
        node = root
        for segment in path.split("."):
            node = node.setdefault(segment, {})
    return root


_PLAN_TREE = _plan_tree()


def current_form(plan: dict) -> bool:
    """True when the plan carries the form of the current contract: multiplicity with families, or decision_rules."""
    m = plan.get("multiplicity")
    return (isinstance(m, dict) and "families" in m) or "decision_rules" in plan


def plan_track(plan: dict, legacy: bool = False) -> str:
    """TRACK_CURRENT or TRACK_LEGACY (see TRACK_CRITERION). `legacy` says that the sha256 of the plan file is in the
    list of historical plans (run decides it); without it every plan is of the current track."""
    return TRACK_LEGACY if legacy and not current_form(plan) else TRACK_CURRENT


def track_source(plan: dict, legacy: bool = False) -> str:
    """What decided the track: SOURCE_FORM, SOURCE_ALLOWLIST or SOURCE_NOT_RECOGNISED (validate_plan blocks it)."""
    return SOURCE_FORM if current_form(plan) else SOURCE_ALLOWLIST if legacy else SOURCE_NOT_RECOGNISED


def load_legacy_plans(path: Path) -> dict[str, str]:
    """The list of historical plans: sha256 of the plan file -> short label ("piece 18, plan v2"). A file that does not
    exist is an empty list (a public folder of a plan of the current track does not carry it); a file in another shape
    raises, so a damaged list never turns into "no plan is historical" or "every plan is" in silence."""
    if not path.is_file():
        return {}
    v = json.loads(path.read_text(encoding="utf-8"))
    if not (isinstance(v, dict) and set(v) == {"schema", "plans"} and v["schema"] == SCHEMA_LEGACY_PLANS and isinstance(v["plans"], dict)):
        raise ValueError(f"{path.name}: must be an object with schema {SCHEMA_LEGACY_PLANS} and plans")
    for sha, label in v["plans"].items():
        if not _SHA256.fullmatch(sha):
            raise ValueError(f"{path.name}: every key of plans must be a sha256 in lowercase hex")
        if not (isinstance(label, str) and 0 < len(label) <= 80 and label.isprintable()):
            raise ValueError(f"{path.name}: every label must be a printable text of 1 to 80 characters")
    return dict(v["plans"])


def unknown_plan_fields(plan: dict) -> list[str]:
    """Paths of the fields of the plan that are not in PLAN_FIELDS, at any depth the registry describes, sorted.
    The path is built from registry names and list indexes; an unknown key is rendered by describe."""
    out: list[str] = []

    def walk(value: dict, node: dict, where: str) -> None:
        names = {segment.removesuffix("[]"): (segment, children) for segment, children in node.items()}
        for key in sorted(value, key=str):
            if key not in names:
                out.append(where + describe(key))
                continue
            segment, children = names[key]
            if not children:
                continue
            inner = value[key]
            if segment.endswith("[]"):
                for i, item in enumerate(inner if isinstance(inner, list) else []):
                    if isinstance(item, dict):
                        walk(item, children, f"{where}{key}[{i}].")
            elif isinstance(inner, dict):
                walk(inner, children, f"{where}{key}.")

    walk(plan, _PLAN_TREE, "")
    return out


def _defaults_applied(plan: dict, legacy: bool = False) -> dict:
    """Applied fields a legacy plan does not state, with the value the engine used in their place."""
    out: dict = {}
    if "confidence_level" not in plan:
        out["confidence_level"] = DEFAULT_CONFIDENCE
    if "repetitions" not in plan:
        out["repetitions"] = 1
    if "exclusion_policy" not in plan:
        out["exclusion_policy"] = None
    if "equivalence_margins" not in plan and "equivalence_margin" not in plan:
        out["equivalence_margins"] = []
    analyses = [a for a in plan.get("analyses") or [] if isinstance(a, dict)] if isinstance(plan.get("analyses"), list) else []
    if any("confirmatory" not in a for a in analyses):
        out["analyses[].confirmatory"] = False
    if any("role" not in a for a in analyses):
        out["analyses[].role"] = "secondary"
    # only a legacy plan that pre-registered Holm in the earlier form gets the default family; one that declared no
    # correction gets none (see multiplicity_families)
    declared = plan.get("multiplicity")
    if plan_track(plan, legacy) == TRACK_LEGACY and isinstance(declared, dict) and declared.get("method") == "holm":
        out["multiplicity.families"] = f"one family ({DEFAULT_FAMILY}) at alpha {DEFAULT_ALPHA}, see multiplicity"
    return out


def plan_coverage(plan: dict, legacy: bool = False, plan_sha256: str | None = None, legacy_plan: str | None = None) -> dict:
    """The `plan_coverage` block of analysis.json: the track of the plan, what decided it (`track_source`), the sha256
    of the plan file the engine received (null when the caller gave none) and, for a legacy plan, its label in the list
    of historical plans (`legacy_plan`) and the record of its treatment (fields outside the registry that were not
    read, and applied fields the engine filled with a default). In a plan of the current track validate_plan blocks an
    unknown field and a missing REQUIRED_CURRENT field, so `unknown_fields` is empty there and `defaults_applied` can
    only hold analyses[].role. `direction` holds what the plan declared (null when it declares none) and what the
    engine executed: they differ only in a legacy plan, with the warning direction_not_executed."""
    track = plan_track(plan, legacy)
    return {"track": track, "track_source": track_source(plan, legacy), "criterion": TRACK_CRITERION, "plan_sha256": plan_sha256,
            "legacy_plan": legacy_plan if track == TRACK_LEGACY else None,
            "unknown_fields": unknown_plan_fields(plan), "defaults_applied": _defaults_applied(plan, legacy),
            "direction": {"declared": describe(plan["direction"]) if "direction" in plan and plan["direction"] is not None else None,
                          "executed": DIRECTION_EXECUTED}}


def _coverage_problems(plan: dict, legacy: bool = False) -> list[dict]:
    """Semantic coverage of the plan. Current track: an unknown field (`plan_unknown_field`), a missing applied field or
    another schema (`plan_invalid`) blocks, and so does a plan that has neither the current form nor a place in the
    list of historical plans. Legacy track: an unknown field is the warning `plan_legacy_unknown_field` and another
    schema is `plan_legacy_schema`; the plan was approved and hashed before the registry existed."""
    current = plan_track(plan, legacy) == TRACK_CURRENT
    out: list[dict] = []
    if track_source(plan, legacy) == SOURCE_NOT_RECOGNISED:
        out.append(issue(BLOCK, "plan_invalid",
                         "the plan carries neither multiplicity families nor decision_rules, and the sha256 of its file is not in "
                         f"the list of historical plans ({LEGACY_PLANS_FILE}): not a recognised historical plan, so it is "
                         "validated as a plan of the current track"))
    unknown = unknown_plan_fields(plan)
    for path in unknown[:MAX_UNKNOWN_FIELDS]:
        if current:
            out.append(issue(BLOCK, "plan_unknown_field",
                             f"{path}: unknown field. The engine would not read it: every field of the plan is applied, "
                             "refused or registered as metadata (PLAN_FIELDS)"))
        else:
            out.append(issue(WARN, "plan_legacy_unknown_field",
                             f"{path}: legacy plan with a field outside the engine's registry (PLAN_FIELDS). The engine did "
                             "not read it; a plan of the current track would be blocked"))
    if len(unknown) > MAX_UNKNOWN_FIELDS:
        out.append(issue(BLOCK if current else WARN, "plan_unknown_field" if current else "plan_legacy_unknown_field",
                         f"{len(unknown) - MAX_UNKNOWN_FIELDS} more fields outside the engine's registry"))
    if not current:
        if "schema" in plan and plan["schema"] != SCHEMA_PLAN:
            out.append(issue(WARN, "plan_legacy_schema",
                             f"legacy plan with schema {describe(plan['schema'])}, read as {SCHEMA_PLAN}; "
                             "a plan of the current track would be blocked"))
        if "direction" in plan and plan["direction"] != DIRECTION_EXECUTED:
            out.append(issue(WARN, "direction_not_executed",
                             f"legacy plan declares direction {describe(plan['direction'])}; the engine executed {DIRECTION_EXECUTED} "
                             "tests and intervals, the only ones it computes. The declaration is kept as written; a plan of the "
                             "current track would be blocked"))
        return out
    # the earlier form of multiplicity is read only in a plan of the list of historical plans
    m = plan.get("multiplicity")
    if isinstance(m, dict) and "families" not in m:
        out.append(issue(BLOCK, "plan_invalid",
                         "multiplicity must declare families ({method, alpha, families}): the earlier {method, family} form is "
                         "read only in a plan of the list of historical plans"))
    if "schema" in plan and plan["schema"] != SCHEMA_PLAN:
        out.append(issue(BLOCK, "plan_invalid", f"schema {describe(plan['schema'])} is not supported: must be {SCHEMA_PLAN}"))
    for field in REQUIRED_CURRENT:
        if field not in plan:
            out.append(issue(BLOCK, "plan_invalid", f"{field} is required: the engine applies it and has no default in a plan "
                                                    "of the current track"))
    if "direction" in plan and plan["direction"] != DIRECTION_EXECUTED:
        out.append(issue(BLOCK, "plan_invalid",
                         f"direction {describe(plan['direction'])} is not supported: the engine computes only {DIRECTION_EXECUTED} tests "
                         f"and intervals, and never converts a one-sided plan in silence. Declare {DIRECTION_EXECUTED}"))
    out.extend(issue(BLOCK, "plan_invalid", m) for m in _collection_plan_problems(plan))
    out.extend(issue(BLOCK, "plan_invalid", m) for m in _decision_rule_problems(plan))
    # multiplicity.family, the other legacy-only field, cannot reach here: with families, _multiplicity_problems
    # accepts exactly method, alpha and families
    if "equivalence_margin" in plan:
        out.append(issue(BLOCK, "plan_invalid", "equivalence_margin is the earlier form, read only in a legacy plan: use equivalence_margins"))
    for i, a in enumerate(plan["analyses"] if isinstance(plan.get("analyses"), list) else []):
        if isinstance(a, dict) and not isinstance(a.get("confirmatory"), bool):
            out.append(issue(BLOCK, "plan_invalid", f"analyses[{i}].confirmatory must be true or false"))
    return out


def validate_plan(plan: dict, legacy: bool = False) -> list[dict]:
    """Checks the plan before any data. `plan_invalid`, `plan_unknown_field` or `unsupported_policy` blocks; a legacy
    plan (`legacy`: its file is in the list of historical plans, see TRACK_CRITERION) gets the warnings
    `plan_legacy_unknown_field` and `plan_legacy_schema` instead of the coverage blocks of the current track."""
    if not isinstance(plan, dict):
        return [issue(BLOCK, "plan_invalid", "plan must be an object")]
    current = plan_track(plan, legacy) == TRACK_CURRENT
    out: list[dict] = _coverage_problems(plan, legacy)

    def bad(message: str) -> None:
        out.append(issue(BLOCK, "plan_invalid", message))

    c = plan.get("confidence_level", DEFAULT_CONFIDENCE)
    if not (_is_number(c) and 0 < c < 1):
        bad("confidence_level must be a number strictly between 0 and 1")
    elif not CONFIDENCE_RANGE[0] < c < CONFIDENCE_RANGE[1]:
        outside = f"strictly between {CONFIDENCE_RANGE[0]} and {CONFIDENCE_RANGE[1]} (the range the plan gate accepts)"
        if current:
            bad(f"confidence_level must be {outside}")
        else:
            out.append(issue(WARN, "confidence_level_outside_range",
                             f"legacy plan with confidence_level {c!r}, not {outside}: analysed at the level it declares; a plan of "
                             "the current track would be blocked"))
    reps = plan.get("repetitions", 1)
    if not (_is_int(reps) and reps >= 1):
        bad("repetitions must be an integer >= 1")
    analyses = plan.get("analyses")
    if not isinstance(analyses, list) or not analyses:
        bad("analyses must be a non-empty list")
        analyses = []
    ids: set[str] = set()
    for i, a in enumerate(analyses):
        where = f"analyses[{i}]"
        if not isinstance(a, dict):
            bad(f"{where} must be an object")
            continue
        if not (isinstance(a.get("id"), str) and a["id"]):
            bad(f"{where}.id must be a non-empty string")
        elif a["id"] in ids:
            bad(f"{where}.id {describe(a['id'])} is repeated")
        else:
            ids.add(a["id"])
        if a.get("kind") not in ANALYSERS:
            bad(f"{where}.kind {describe(a.get('kind'))} is not implemented (accepted: {', '.join(ANALYSERS)})")
        if not (isinstance(a.get("model"), str) and a["model"]):
            bad(f"{where}.model must be a non-empty string")
        cs = a.get("conditions")
        if not (isinstance(cs, list) and len(cs) == 2 and all(isinstance(x, str) and x for x in cs) and cs[0] != cs[1]):
            bad(f"{where}.conditions must be 2 distinct strings [reference, treatment]")
        if a.get("kind") == ORDER_CONSISTENCY and cs != ORDER_CONDITIONS:
            bad(f"{where}.conditions must be {json.dumps(ORDER_CONDITIONS)} for order_consistency (the two presentation orders)")
        if a.get("kind") == PAIRED_MEASURE and a.get("measure") not in MEASURES:
            bad(f"{where}.measure {describe(a.get('measure'))} must be one of {', '.join(MEASURES)}")
        if not current:
            continue
        # the same rules as the plan gate (plano.ts): the engine does not trust that the plan went through it
        if isinstance(a.get("id"), str) and a["id"] and not _ANALYSIS_ID.fullmatch(a["id"]):
            bad(f"{where}.id must be <name>.<name> (a lowercase name, a dot, then letters, digits and . _ -, up to 80 characters)")
        if "measure" in a and a.get("kind") != PAIRED_MEASURE:
            bad(f"{where}.measure is only for a paired_measure analysis")
        planned = _planned_collection(plan)
        if planned["models"] is not None and isinstance(a.get("model"), str) and a["model"] and a["model"] not in planned["models"]:
            bad(f"{where}.model {describe(a['model'])} is not in models")
        oriented = _oriented_conditions(plan)
        if oriented is not None and cs != oriented:
            bad(f"{where}.conditions must be {describe(oriented)}: [manipulated_variable.reference_condition, the other condition]")
    margins_now = _raw_margins(plan)
    resamples = any(isinstance(a, dict) and a.get("kind") == PAIRED_MEASURE for a in analyses) or (isinstance(margins_now, list) and len(margins_now) > 0)
    if current and not resamples:
        # no value of the plan is accepted and then ignored: a bootstrap block that no analysis would use blocks
        if "bootstrap" in plan:
            bad("bootstrap must be left out: the plan has no paired_measure analysis and no equivalence margin, so no analysis "
                "resamples and the engine would ignore the block")
    elif (current and resamples) or needs_bootstrap(plan):
        b = plan.get("bootstrap")
        if not isinstance(b, dict):
            bad("bootstrap must be an object (resamples, seed, unit) when there is a paired_measure analysis or an equivalence margin")
        else:
            low, high = BOOTSTRAP_RESAMPLES if current else (1, None)
            if not (_is_int(b.get("resamples")) and b["resamples"] >= low and (high is None or b["resamples"] <= high)):
                bad(f"bootstrap.resamples must be an integer from {low} to {high}" if current else "bootstrap.resamples must be an integer >= 1")
            if not _is_int(b.get("seed")):
                bad("bootstrap.seed must be an integer")
            if b.get("unit") not in BOOTSTRAP_UNITS:
                bad(f"bootstrap.unit {describe(b.get('unit'))} must be one of {', '.join(BOOTSTRAP_UNITS)}")
    out.extend(issue(BLOCK, "plan_invalid", m) for m in _margin_problems(plan))
    out.extend(issue(BLOCK, "plan_invalid", m) for m in _multiplicity_problems(plan))
    policy = plan.get("exclusion_policy")
    if policy is not None:
        if not isinstance(policy, dict):
            out.append(issue(BLOCK, "unsupported_policy", "exclusion_policy must be null or an object"))
        else:
            extra = sorted(set(policy) - set(POLICY_KEYS) - ({POLICY_LIMIT} if current else set()))
            if extra:
                out.append(issue(BLOCK, "unsupported_policy", f"exclusion_policy: unknown keys {describe(extra)}"))
            if policy.get("technical_error") not in POLICY_TECHNICAL_ERROR:
                out.append(issue(BLOCK, "unsupported_policy",
                                 f"exclusion_policy.technical_error {describe(policy.get('technical_error'))} not in {POLICY_TECHNICAL_ERROR}"))
            if policy.get("invalid") not in POLICY_INVALID:
                out.append(issue(BLOCK, "unsupported_policy",
                                 f"exclusion_policy.invalid {describe(policy.get('invalid'))} not in {POLICY_INVALID}"))
            if current:
                # the same ranges as the plan gate; max_excluded_fraction is what keeps "excluded by the policy" from
                # emptying an analysis that then decides (see study_decision)
                retries, timeout, limit = policy.get("max_retries"), policy.get("timeout_s"), policy.get(POLICY_LIMIT)
                if not (_is_int(retries) and POLICY_RETRIES[0] <= retries <= POLICY_RETRIES[1]):
                    out.append(issue(BLOCK, "unsupported_policy",
                                     f"exclusion_policy.max_retries must be an integer from {POLICY_RETRIES[0]} to {POLICY_RETRIES[1]}"))
                if not (_is_number(timeout) and POLICY_TIMEOUT[0] <= timeout <= POLICY_TIMEOUT[1]):
                    out.append(issue(BLOCK, "unsupported_policy",
                                     f"exclusion_policy.timeout_s must be a number from {POLICY_TIMEOUT[0]} to {POLICY_TIMEOUT[1]}"))
                if not (_is_number(limit) and 0 <= limit < 1):
                    out.append(issue(BLOCK, "unsupported_policy",
                                     f"exclusion_policy.{POLICY_LIMIT} must be a number from 0 to below 1: the share of the planned "
                                     "pairs of an analysis that the policy may exclude before its clauses turn inconclusive (a limit "
                                     "of exactly 1 is not accepted: no share of the planned pairs would be above it)"))
    return out


def split_pairs(observations: list[dict], a: dict, policy: dict | None) -> dict:
    """Pairs (reference, treatment) of one analysis in a stable order, with the plan's exclusion policy applied.

    A pair with a technical_error side is excluded (reason technical_error). Otherwise a pair with an invalid side
    is excluded (reason invalid) or, under `invalid: count_as_wrong`, kept with that side's `correct` set to False.
    Without a policy every pair with a non-ok side is excluded and counted in `non_ok` (validate blocks it).
    Missing pairs are ignored here (validate blocks them as missing_pair).
    """
    ref, treat = a["conditions"]
    rows = [o for o in observations if o["model"] == a["model"]]
    r = {(o["item_id"], o["repetition"]): o for o in rows if o["condition"] == ref}
    t = {(o["item_id"], o["repetition"]): o for o in rows if o["condition"] == treat}
    keys = sorted(set(r) & set(t))
    kept: list[tuple[dict, dict]] = []
    excluded = {"technical_error": 0, "invalid": 0}
    counted_wrong = 0
    for k in keys:
        sides = (r[k], t[k])
        statuses = {s["status"] for s in sides}
        if statuses == {"ok"}:
            kept.append(sides)
        elif "technical_error" in statuses:
            excluded["technical_error"] += 1
        elif policy is not None and policy.get("invalid") == "count_as_wrong":
            kept.append(tuple({**s, "correct": False} if s["status"] == "invalid" else s for s in sides))
            counted_wrong += 1
        else:
            excluded["invalid"] += 1
    return {"pairs": kept, "total": len(keys), "excluded": excluded, "counted_wrong": counted_wrong}


def analysis_policy(a: dict, policy: dict | None) -> dict | None:
    """The exclusion policy one analysis applies. order_consistency compares two verdicts, and an unreadable verdict
    is neither the same answer nor a different one: under any policy its pair is excluded (`invalid: exclude_pair`),
    never counted as wrong. The other kinds apply the plan's policy as written."""
    if a.get("kind") == ORDER_CONSISTENCY and policy is not None:
        return {**policy, "invalid": "exclude_pair"}
    return policy


def _excluded_text(excluded: dict) -> str:
    return ", ".join(f"{k}: {v}" for k, v in excluded.items())


def _planned_collection(plan: dict) -> dict:
    """What the plan states about the collection: n_items, dataset_version, conditions and models (sorted). None for
    what it does not state, or states in a shape that cannot be compared."""
    sampling, dataset, variable, models = plan.get("sampling"), plan.get("dataset"), plan.get("manipulated_variable"), plan.get("models")
    n = sampling.get("n_items") if isinstance(sampling, dict) else None
    version = dataset.get("version") if isinstance(dataset, dict) else None
    conditions = variable.get("conditions") if isinstance(variable, dict) else None
    ids = [m.get("id") if isinstance(m, dict) else None for m in models] if isinstance(models, list) else []
    two = isinstance(conditions, list) and len(conditions) == 2 and all(isinstance(x, str) and x for x in conditions) and conditions[0] != conditions[1]
    distinct = bool(ids) and all(isinstance(x, str) and x for x in ids) and len(set(ids)) == len(ids)
    return {"n_items": n if _is_int(n) and n >= 1 else None, "dataset_version": version if isinstance(version, str) and version else None,
            "conditions": sorted(conditions) if two else None, "models": sorted(ids) if distinct else None}


def _collection_plan_problems(plan: dict) -> list[str]:
    """A plan of the current track states what collection_check compares, in a shape that can be compared."""
    planned = _planned_collection(plan)
    out: list[str] = []
    if "sampling" in plan and planned["n_items"] is None:
        out.append("sampling.n_items must be an integer >= 1")
    if "dataset" in plan and planned["dataset_version"] is None:
        out.append("dataset.version must be a non-empty string")
    variable = plan.get("manipulated_variable")
    conditions = variable.get("conditions") if isinstance(variable, dict) else None
    if "manipulated_variable" in plan and (planned["conditions"] is None or any(not x.strip() or len(x) > MAX_CONDITION for x in conditions)):
        out.append(f"manipulated_variable.conditions must be 2 distinct non-empty strings of up to {MAX_CONDITION} characters")
    elif "manipulated_variable" in plan and variable.get("reference_condition") not in conditions:
        out.append(f"manipulated_variable.reference_condition {describe(variable.get('reference_condition'))} must be one of the conditions")
    if "models" in plan and planned["models"] is None:
        out.append("models must be a non-empty list of objects with distinct non-empty ids")
    return out


def _oriented_conditions(plan: dict) -> list[str] | None:
    """[reference_condition, the other condition] of manipulated_variable, the orientation every analysis of a plan of
    the current track must have; None when the plan does not state it in a valid shape (_collection_plan_problems)."""
    variable = plan.get("manipulated_variable")
    if not isinstance(variable, dict) or _planned_collection(plan)["conditions"] is None:
        return None
    conditions, reference = variable["conditions"], variable.get("reference_condition")
    if not (isinstance(reference, str) and reference in conditions):
        return None
    return [reference, next(x for x in conditions if x != reference)]


def collection_check(plan: dict, observations: list[dict], manifest: dict, legacy: bool = False) -> tuple[dict, list[dict]]:
    """The `collection_check` block of analysis.json and its issues: the plan against what was collected (the run
    manifest and the observations), after validate_plan. One entry per check, with what was planned, what was observed
    and a verdict: match, mismatch, not_verifiable (one side does not state it), exception_reported or reported.

    - models, conditions: the plan's against the manifest's and the observations';
    - n_items: sampling.n_items against items_sampled and the items of the observations, in every model and condition;
    - item_ids: every (model, condition) holds the same item ids;
    - duplicates: no (model, condition, item, repetition) twice (validate blocks it with `duplicate` in both tracks);
    - repetitions: every (model, condition, item) has exactly the planned number of repetitions, and the manifest
      agrees; in a plan of the current track the repetitions are the indexes 0 to repetitions - 1;
    - dataset_version: dataset.version against dataset_version of the manifest;
    - responses: the observations by status (one observation per call to a model; calls that download data are not
      observations and are not among the inputs of the engine);
    - exclusions: per analysis, the pairs that left it or were counted as wrong. With an exclusion policy that is an
      exception the plan provides for, reported here; without one it is a mismatch (validate blocks it with
      unscored_without_policy). In a plan of the current track with a policy, also the share of the planned pairs
      that was excluded and whether it is above exclusion_policy.max_excluded_fraction (warning excluded_above_limit).
      The count against the limit (each pair once) holds the pairs excluded by status, the pairs kept with an invalid
      side counted as wrong (`invalid_counted_as_wrong`: the pair stays in the analysis and still counts against the
      limit, so `invalid: count_as_wrong` cannot keep an analysis within it) and, in a paired_measure analysis, the
      other pairs kept that have no value of the measure on one side (`missing_measure_pairs`, warning
      missing_measure_pairs). `excluded_fraction` stays the share of the planned pairs that left the analysis; the
      share compared with the limit is `exclusion_limit.analyses[].numerator` over its denominator.
      With a limit the check also carries `exclusion_limit`: the limit, what the denominator and the numerator are,
      the fewest pairs an analysis can keep and still be within the limit (`min_analyzable_pairs`, a report only),
      how they are compared and, per analysis, the numerator, the denominator (planned pairs), the observed fraction
      (float and exact), the parts of the numerator, the exclusions per reason, the answers that are not ok per
      condition and the clauses of the
      rule that the analysis affects when it is above the limit (the same block is in the analysis: `exclusion_limit`).

    A mismatch, or a check that cannot be verified, blocks a plan of the current track (collection_*). In a legacy plan
    a mismatch is a named warning (legacy_collection_*), and what the plan or the manifest does not state is recorded
    as not_verifiable: the plan is historical."""
    current = plan_track(plan, legacy) == TRACK_CURRENT
    planned = _planned_collection(plan)
    rows = [o for o in observations if isinstance(o, dict) and _is_int(o.get("repetition"))
            and all(isinstance(o.get(f), str) and o.get(f) for f in ("item_id", "condition", "model"))]
    checks: list[dict] = []
    issues: list[dict] = []

    def names(values) -> list[str]:
        return sorted(describe(v) for v in values)

    def listed(value) -> list[str] | None:
        return names(value) if isinstance(value, list) and all(isinstance(x, str) for x in value) else None

    def record(name: str, planned_value, observed, ok: bool | None, code: str | None = None, message: str = "") -> None:
        checks.append({"check": name, "planned": planned_value, "observed": observed,
                       "verdict": "not_verifiable" if ok is None else "match" if ok else "mismatch"})
        if code is None or ok is True or (ok is None and not current):
            return
        if current:
            issues.append(issue(BLOCK, code, message))
        else:
            issues.append(issue(WARN, f"legacy_{code}", f"legacy plan, reported and not blocked: {message}"))

    for name, key in (("models", "model"), ("conditions", "condition")):
        want = None if planned[name] is None else names(planned[name])
        seen = {"manifest": listed(manifest.get(name)), "observations": names({o[key] for o in rows})}
        record(name, want, seen, None if want is None else seen["manifest"] == want and seen["observations"] == want, f"collection_{name}",
               f"the plan names the {name} {describe(want)}; the run manifest reports {describe(seen['manifest'])} and the "
               f"observations hold {describe(seen['observations'])}")
    items = {o["item_id"] for o in rows}
    cells = {(m, c): set() for m in {o["model"] for o in rows} for c in {o["condition"] for o in rows}}
    repetitions: dict[tuple, set] = {}
    for o in rows:
        cells[(o["model"], o["condition"])].add(o["item_id"])
        repetitions.setdefault((o["model"], o["condition"], o["item_id"]), set()).add(o["repetition"])
    sizes = [len(v) for v in cells.values()] or [0]
    sampled = manifest.get("items_sampled") if _is_int(manifest.get("items_sampled")) else None
    n = planned["n_items"]
    # three counts, each one able to diverge alone: the manifest's, the distinct items and the smallest cell (the
    # largest cell cannot pass n without the distinct items passing it too, so it is reported and not compared)
    record("n_items", n, {"manifest": sampled, "observations": len(items), "per_cell": {"min": min(sizes), "max": max(sizes)}},
           None if n is None else sampled == n and len(items) == n and min(sizes) == n, "collection_n_items",
           f"the plan samples {n} items; the run manifest reports {describe(sampled)} and the observations hold {len(items)} "
           f"({min(sizes)} to {max(sizes)} per model and condition)")
    incomplete = [{"model": describe(m), "condition": describe(c), "missing": len(items - cells[(m, c)]), "first": describe(sorted(items - cells[(m, c)]))}
                  for m, c in sorted(cells) if cells[(m, c)] != items]
    record("item_ids", "the same item ids in every model and condition",
           {"items": len(items), "cells": len(cells), "incomplete_cells": incomplete[:MAX_UNKNOWN_FIELDS]}, not incomplete, "collection_item_missing",
           f"{len(incomplete)} of {len(cells)} (model, condition) cells lack items that other cells hold"
           + (f"; first: {incomplete[0]['model']} / {incomplete[0]['condition']} lacks {incomplete[0]['missing']}" if incomplete else ""))
    duplicates = len(rows) - len({(o["model"], o["condition"], o["item_id"], o["repetition"]) for o in rows})
    record("duplicates", 0, duplicates, duplicates == 0)
    reps = plan.get("repetitions", 1)
    more = sum(1 for v in repetitions.values() if len(v) > reps)
    fewer = sum(1 for v in repetitions.values() if len(v) < reps)
    reported = manifest.get("repetitions") if _is_int(manifest.get("repetitions")) else None
    # a plan of the current track: the repetitions of an item are the indexes 0 to repetitions - 1, not any two numbers
    # (compared by size and ends, never by building the range of the plan: `repetitions` is whatever the plan says)
    unexpected = sum(1 for v in repetitions.values() if not (len(v) == reps and min(v) == 0 and max(v) == reps - 1)) if current else 0
    record("repetitions", reps, {"manifest": reported, "more_than_planned": more, "fewer_than_planned": fewer,
                                 **({"unexpected_indexes": unexpected} if current else {})},
           more == 0 and fewer == 0 and unexpected == 0 and (reported == reps or (reported is None and not current)), "collection_repetitions",
           f"the plan has {reps} repetitions per item; the run manifest reports {describe(reported)}, and {more} (model, condition, item) "
           f"have more repetitions and {fewer} have fewer"
           + (f"; {unexpected} do not hold exactly the repetition indexes 0 to {reps - 1}" if unexpected else ""))
    version = manifest.get("dataset_version") if isinstance(manifest.get("dataset_version"), str) and manifest.get("dataset_version") else None
    want = planned["dataset_version"]
    record("dataset_version", want, version if version is None or version == want else describe(version),
           None if want is None or version is None else version == want, "collection_dataset_version",
           f"the plan states dataset.version {describe(want)}; " + (
               "the run manifest does not record dataset_version, so the version collected cannot be compared: the collection "
               "script must write it (run_manifest)" if version is None else f"the run manifest records {describe(version)}"))
    statuses = [o.get("status") for o in observations if isinstance(o, dict)]
    checks.append({"check": "responses",
                   "planned": "one observation per call to a model; calls that download data are not observations and are not among "
                              "the inputs of the engine",
                   "observed": {"observations": len(observations), **{s: sum(1 for x in statuses if x == s) for s in STATUS}},
                   "verdict": "reported"})
    policy = plan.get("exclusion_policy")
    # what the policy does to a pair here (both accepted values of technical_error exclude it: retries were at
    # collection); the settings of the collection script (max_retries, timeout_s) are not part of the comparison
    treatment = None if policy is None else {"technical_error": "exclude_pair", "invalid": policy["invalid"]}
    # a plan of the current track with a policy: the share of the planned pairs (n_items x repetitions) of an analysis
    # that the policy excluded, against max_excluded_fraction, in exact arithmetic. Above it the analysis is still
    # reported, and every clause of the rule that reads it is inconclusive (see study_decision)
    limit = policy[POLICY_LIMIT] if current and policy is not None else None
    planned_pairs = planned["n_items"] * reps if limit is not None else None
    # the fewest pairs an analysis can keep and still be within the limit, in exact arithmetic: a report, not a rule
    min_analyzable = planned_pairs - math.floor(_exact(limit) * planned_pairs) if limit is not None else None
    if limit is not None:
        treatment[POLICY_LIMIT] = limit
    # the clauses of the rule of the study that read each analysis: the ones an analysis above the limit affects
    d = plan.get("decision_rules") if limit is not None else None
    reading: dict[str, list[str]] = {}
    for c in d["primary_decision_rule"]["clauses"] if isinstance(d, dict) else []:
        reading.setdefault(c["analysis_id"], []).append(c["id"])
    if len(rows) == len(observations) and duplicates == 0 and all(isinstance(s, str) and s in STATUS for s in statuses):
        per_analysis = []
        limits = []
        for a in plan["analyses"]:
            s = split_pairs(observations, a, analysis_policy(a, policy))
            excluded = sum(s["excluded"].values())
            # a kept pair with no value of the measure on one side leaves a paired_measure analysis as an excluded
            # pair does (analyse_paired_measure drops it): it counts in the same share, for that analysis only
            measure = a.get("measure") if a.get("kind") == PAIRED_MEASURE else None
            unmeasured = sum(1 for r, t in s["pairs"] if r.get(measure) is None or t.get(measure) is None) if measure is not None and current else 0
            left = excluded + s["counted_wrong"] + unmeasured
            share = {}
            if current and unmeasured:
                issues.append(issue(WARN, "missing_measure_pairs",
                                    f"{a['id']}: {unmeasured} of {planned['n_items'] * reps} planned pairs have no {measure} on one side "
                                    "and are left out of the analysis"
                                    + ("" if limit is not None else "; the plan has no exclusion_policy, so no limit applies to them")))
            if limit is not None:
                # a pair kept with an invalid side counted as wrong did not give a readable answer on both sides: it
                # counts against the limit as an excluded pair does, once (when it also lacks the measure it is in
                # counted_wrong and not again in the pairs without the measure)
                counted_wrong = s["counted_wrong"]
                wrong_ids = {(r["item_id"], r["repetition"]) for r, t in s["pairs"] if "invalid" in (r["status"], t["status"])}
                unmeasured_only = sum(1 for r, t in s["pairs"] if (r["item_id"], r["repetition"]) not in wrong_ids
                                      and (r.get(measure) is None or t.get(measure) is None)) if unmeasured else 0
                left_out = excluded + unmeasured
                lost = excluded + counted_wrong + unmeasured_only
                above = Fraction(lost, planned_pairs) > _exact(limit)
                share = {"missing_measure_pairs": unmeasured, "planned_pairs": planned_pairs, "excluded_fraction": left_out / planned_pairs,
                         "above_limit": above}
                # the same count said in full: what was compared with what, why each pair left, in which condition the
                # answers that are not ok fell (a pair leaves when either side is not ok, so exclusions gathered in one
                # condition show here and count as pairs in the numerator) and the clauses that turn inconclusive
                not_ok = [{"condition": describe(cond), "role": role,
                           **{st: sum(1 for o in observations if o["model"] == a["model"] and o["condition"] == cond and o["status"] == st)
                              for st in STATUS[1:]}}
                          for role, cond in zip(("reference", "treatment"), a["conditions"])]
                limits.append({"analysis_id": a["id"], "limit": limit, "numerator": lost, "denominator": planned_pairs,
                               "denominator_basis": LIMIT_DENOMINATOR, "min_analyzable_pairs": min_analyzable,
                               "observed_fraction": lost / planned_pairs,
                               "observed_fraction_exact": f"{lost}/{planned_pairs}",
                               "numerator_parts": {"excluded_by_status": excluded, "invalid_counted_as_wrong": counted_wrong,
                                                   "missing_measure_only": unmeasured_only},
                               "excluded_by_reason": {**s["excluded"], "missing_measure": unmeasured}, "not_ok_by_condition": not_ok,
                               "above_limit": above, "affected_clauses": list(reading.get(a["id"], [])) if above else []})
                if above:
                    issues.append(issue(WARN, "excluded_above_limit",
                                        f"{a['id']}: {lost} of {planned_pairs} planned pairs excluded"
                                        + (" or counted as wrong" if counted_wrong else "")
                                        + (f" ({excluded} excluded, {counted_wrong} counted as wrong, "
                                           f"{unmeasured_only} without the measure)" if counted_wrong
                                           else f" ({excluded} by status, {unmeasured} without the measure)" if unmeasured else "")
                                        + f", above exclusion_policy.{POLICY_LIMIT} ({describe(limit)}): every clause of the rule "
                                        "that reads the analysis is inconclusive"))
            per_analysis.append({"analysis_id": a["id"], "pairs": s["total"], "analysed": len(s["pairs"]) - unmeasured, "excluded_by_status": dict(s["excluded"]),
                                 "invalid_counted_as_wrong": s["counted_wrong"], **share,
                                 "verdict": "match" if not left else "mismatch" if policy is None else "exception_reported"})
        found = {x["verdict"] for x in per_analysis}
        checks.append({"check": "exclusions", "planned": treatment, "observed": per_analysis,
                       "verdict": "mismatch" if "mismatch" in found else "exception_reported" if "exception_reported" in found else "match",
                       **({"exclusion_limit": {"limit": limit, "denominator_basis": LIMIT_DENOMINATOR,
                                               "min_analyzable_pairs": min_analyzable,
                                               "denominator_definition": LIMIT_DENOMINATOR_DEFINITION,
                                               "numerator_definition": LIMIT_NUMERATOR_DEFINITION, "comparison": dict(LIMIT_COMPARISON),
                                               "analyses": limits}} if limit is not None else {})})
    else:
        checks.append({"check": "exclusions", "planned": treatment, "observed": None, "verdict": "not_verifiable"})
    found = {c["verdict"] for c in checks}
    verdict = next((v for v in ("mismatch", "not_verifiable", "exception_reported") if v in found), "match")
    return {"track": TRACK_CURRENT if current else TRACK_LEGACY, "verdict": verdict, "checks": checks}, issues


def validate(observations: list[dict], plan: dict, manifest: dict, legacy: bool = False) -> list[dict]:
    """Plan and data contract. `block` stops the analysis; `warn` is reported for review. Never fixes data."""
    out = validate_plan(plan, legacy)
    if not isinstance(manifest, dict):
        out.append(issue(BLOCK, "manifest_type", f"run manifest: must be an object, got {describe(manifest)}"))
    if any(x["level"] == BLOCK for x in out):
        return out
    if manifest.get("schema") != SCHEMA_MANIFEST:
        out.append(issue(BLOCK, "manifest_schema", f"run manifest schema must be {SCHEMA_MANIFEST}"))
    run_id = manifest.get("run_id")
    if not (isinstance(run_id, str) and RUN_ID.fullmatch(run_id)):
        out.append(issue(BLOCK, "run_id_format", "run manifest: run_id must be a neutral id (run- plus 12 lowercase hex digits)"))
    if manifest.get("run_complete") is not True:
        out.append(issue(BLOCK, "run_incomplete",
                         f"run_complete is {describe(manifest.get('run_complete'))} (stop_reason: {describe(manifest.get('stop_reason'))})"))
    seen: set[tuple] = set()
    for i, o in enumerate(observations, 1):
        where = f"observation {i}"
        if not isinstance(o, dict):
            out.append(issue(BLOCK, "observation_type", f"{where}: must be an object, got {describe(o)}"))
            continue
        extra = sorted(set(o) - set(OBS_FIELDS))
        missing = sorted(set(OBS_FIELDS) - set(o))
        if extra or missing:
            out.append(issue(BLOCK, "fields", f"{where}: missing {describe(missing)} extra {describe(extra)}"))
            continue
        wrong_type = [f for f in ("item_id", "condition", "model") if not (isinstance(o[f], str) and o[f])]
        if not (_is_int(o["repetition"]) and o["repetition"] >= 0):
            wrong_type.append("repetition")
        if o["group_id"] is not None and not isinstance(o["group_id"], str):
            wrong_type.append("group_id")
        if wrong_type:
            out.append(issue(BLOCK, "field_type", f"{where}: wrong type in {', '.join(wrong_type)} "
                             "(item_id, condition, model: non-empty strings; repetition: integer >= 0; group_id: string or null)"))
            continue
        key = (o["model"], o["condition"], o["item_id"], o["repetition"])
        label = f"{where} (model, condition, item_id, repetition) = {describe(key)}"
        if o["schema"] != SCHEMA_OBSERVATION:
            out.append(issue(BLOCK, "observation_schema", f"{where}: schema must be {SCHEMA_OBSERVATION}"))
        if o["run_id"] != manifest.get("run_id") or o["experiment_id"] != manifest.get("experiment_id"):
            out.append(issue(BLOCK, "run_mismatch", f"{where}: run_id/experiment_id differ from the run manifest"))
        if o["status"] not in STATUS:
            out.append(issue(BLOCK, "status", f"{where}: status {describe(o['status'])} not in {STATUS}"))
        if key in seen:
            out.append(issue(BLOCK, "duplicate", f"{label}: duplicate"))
        seen.add(key)
        if o["status"] == "ok":
            if not isinstance(o["correct"], bool):
                out.append(issue(BLOCK, "correct_type", f"{where}: status ok needs correct true/false"))
            elif o["ground_truth"] is not None and o["response"] is not None and o["correct"] != (o["response"] == o["ground_truth"]):
                matches = "matches" if o["response"] == o["ground_truth"] else "differs from"
                out.append(issue(BLOCK, "correct_mismatch", f"{label}: correct is {o['correct']} but the response {matches} the ground truth"))
        else:
            if o["correct"] is not None:
                out.append(issue(BLOCK, "correct_on_error", f"{where}: correct must be null when status is not ok"))
            if o["status"] == "technical_error" and (o["input_tokens"] == 0 or o["output_tokens"] == 0):
                out.append(issue(BLOCK, "invented_zero", f"{where}: technical error with 0 tokens (use null, never an invented 0)"))
        for m in MEASURES:
            v = o[m]
            if v is not None and (not _is_int(v) or v < 0):
                out.append(issue(BLOCK, "measure_type", f"{where}: {m} must be a non-negative integer or null"))
    # the plan against what was collected: blocks a plan of the current track, named warnings in a legacy plan
    out.extend(collection_check(plan, observations, manifest, legacy)[1])
    if any(x["level"] == BLOCK for x in out):
        return out
    sampled = manifest.get("items_sampled")
    policy = plan.get("exclusion_policy")
    reps = plan.get("repetitions", 1)
    for a in plan["analyses"]:
        ref, treat = a["conditions"]
        rows = [o for o in observations if o["model"] == a["model"]]
        by_cond = {c: {(o["item_id"], o["repetition"]): o for o in rows if o["condition"] == c} for c in (ref, treat)}
        only_ref = sorted(set(by_cond[ref]) - set(by_cond[treat]))
        only_treat = sorted(set(by_cond[treat]) - set(by_cond[ref]))
        if only_ref or only_treat:
            out.append(issue(BLOCK, "missing_pair", f"{a['id']}: unpaired items, only {ref}: {describe(only_ref)}, only {treat}: {describe(only_treat)}"))
            continue
        for c in (ref, treat):
            if sampled is not None and len(by_cond[c]) != sampled * reps:
                out.append(issue(BLOCK, "denominator", f"{a['id']}: {len(by_cond[c])} observations for {c}, manifest sampled {describe(sampled)} x {reps} repetitions"))
        s = split_pairs(observations, a, analysis_policy(a, policy))
        n_excluded = sum(s["excluded"].values())
        if policy is None:
            if n_excluded:
                out.append(issue(BLOCK, "unscored_without_policy",
                                 f"{a['id']}: {n_excluded} of {s['total']} pairs have a side that is not ok ({_excluded_text(s['excluded'])}) and the plan has no exclusion policy"))
                continue
        else:
            if n_excluded:
                why = ("order_consistency needs a readable verdict in both orders" if a["kind"] == ORDER_CONSISTENCY
                       else "by the plan's exclusion policy")
                out.append(issue(WARN, "excluded_pairs",
                                 f"{a['id']}: {n_excluded} of {s['total']} pairs excluded {why} ({_excluded_text(s['excluded'])})"))
            if s["counted_wrong"]:
                out.append(issue(WARN, "invalid_counted_as_wrong",
                                 f"{a['id']}: {s['counted_wrong']} of {s['total']} pairs kept with an unreadable response counted as wrong (policy invalid: count_as_wrong)"))
        usable = s["pairs"] if a["kind"] != PAIRED_MEASURE else [p for p in s["pairs"] if p[0][a["measure"]] is not None and p[1][a["measure"]] is not None]
        if not usable:
            out.append(issue(BLOCK, "no_scored_pairs", f"{a['id']}: no pair left to analyse ({s['total']} pairs, {n_excluded} excluded)"))
        for k in by_cond[ref]:
            if by_cond[ref][k]["ground_truth"] != by_cond[treat][k]["ground_truth"]:
                out.append(issue(WARN, "ground_truth_differs", f"{a['id']}: item {describe(k[0])} has different ground truth across conditions"))
                break
        # a failed call has no accepted settings; only calls that answered say what the API accepted
        settings = {c: {json.dumps(o["settings"], sort_keys=True) for o in by_cond[c].values() if o["status"] != "technical_error"}
                    for c in (ref, treat)}
        if settings[ref] != settings[treat]:
            out.append(issue(WARN, "settings_differ", f"{a['id']}: accepted settings differ between {ref} and {treat}"))
    return out


# ---------------------------------------------------------------- analyses

def pct(k: int, n: int) -> float:
    """Percentage as 100 * k / n (exact for 191/200 = 95.5, unlike k / n * 100)."""
    return 100 * k / n


def _exclusions(s: dict) -> dict:
    return {"excluded_pairs": sum(s["excluded"].values()), "excluded_by_status": dict(s["excluded"]),
            "invalid_counted_as_wrong": s["counted_wrong"]}


def bootstrap_units(pairs: list[tuple[dict, dict]], use_groups: bool, value) -> list[tuple[float, float, int]]:
    """Resampling units of bootstrap_paired, in a stable order: one per group (unit "group" and a group_id), else
    one per (item, repetition). Each is (sum of value(reference), sum of value(treatment), pairs)."""
    units_map: dict[tuple, list] = {}
    for r, t in pairs:
        u = ("group", r["group_id"]) if use_groups and r["group_id"] is not None else ("item", r["item_id"], r["repetition"])
        acc = units_map.setdefault(u, [0.0, 0.0, 0])
        acc[0] += value(r)
        acc[1] += value(t)
        acc[2] += 1
    return [tuple(units_map[k]) for k in sorted(units_map)]


def bootstrap_method(boot: dict, use_groups: bool, n_units: int) -> str:
    return (f"paired percentile bootstrap, {boot['resamples']} resamples, seed {boot['seed']}, "
            f"resampling {'groups' if use_groups else 'items'} ({n_units} units), quantile type 1")


def analyse_paired_binary(a: dict, observations: list[dict], z: float, policy: dict | None = None,
                          boot: dict | None = None, confidence: float = DEFAULT_CONFIDENCE) -> dict:
    """Paired accuracy: 2x2 table, Newcombe interval of the difference and exact McNemar test.

    With `boot` (the plan's bootstrap block, see accuracy_bootstrap) it adds `difference_pp_bootstrap`: a paired
    percentile bootstrap of the same difference, 100 * (treatment correct - reference correct) / pairs per replicate,
    resampling the plan's unit."""
    s = split_pairs(observations, a, policy)
    pairs = s["pairs"]
    n = len(pairs)
    if n == 0:
        raise ValueError(f"analysis {a['id']}: no scored pairs")
    both = sum(1 for r, t in pairs if r["correct"] and t["correct"])
    ref_only = [r["item_id"] for r, t in pairs if r["correct"] and not t["correct"]]
    treat_only = [t["item_id"] for r, t in pairs if t["correct"] and not r["correct"]]
    neither = n - both - len(ref_only) - len(treat_only)
    _, lo, hi = newcombe_paired(both, len(treat_only), len(ref_only), neither, z)
    notes = []
    if not ref_only and not treat_only:
        notes.append("no discordant pairs: the exact McNemar test carries no information (p = 1)")
    if hi - lo <= _DEGENERATE_WIDTH:
        # Guard: a zero-width interval would claim a certainty the data do not give. With the uncorrected phi
        # (method 8) it happened with no discordant pairs and perfectly correlated margins (5 both right and
        # 5 both wrong); the continuity-corrected phi of method 10 stays below 1 there, so the guard is defensive.
        lo = hi = None
        notes.append("interval not reported: the Newcombe interval collapses to a single point "
                     "(no discordant pairs and perfectly correlated margins), which would overstate certainty")
    elif lo <= 0 <= hi:
        notes.append("the interval includes zero: no difference was detected; this is not evidence of equivalence")
    shared: dict[str, int] = {}
    for r, _ in pairs:
        if r["group_id"] is not None:
            shared[r["group_id"]] = shared.get(r["group_id"], 0) + 1
    multi = sum(1 for v in shared.values() if v > 1)
    if multi and boot is not None and boot.get("unit") == "group":
        notes.append(f"{multi} groups hold more than one item; the Newcombe interval and the test treat items as independent, "
                     "the bootstrap interval resamples groups")
    elif multi:
        notes.append(f"{multi} groups hold more than one item; this interval and test treat items as independent")
    if s["counted_wrong"]:
        notes.append(f"{s['counted_wrong']} pairs include an unreadable response counted as wrong (exclusion policy)")
    k_ref, k_treat = both + len(ref_only), both + len(treat_only)
    extra = {}
    if boot is not None:
        use_groups = boot.get("unit") == "group"
        units = bootstrap_units(pairs, use_groups, lambda o: int(o["correct"]))
        b_lo, b_hi = bootstrap_paired(units, int(boot["resamples"]), int(boot["seed"]), confidence)["diff"]
        extra["difference_pp_bootstrap"] = {
            "estimate": pct(k_treat - k_ref, n), "ci_low": 100 * b_lo, "ci_high": 100 * b_hi, "unit": "percentage_points",
            "definition": "treatment accuracy minus reference accuracy", "method": bootstrap_method(boot, use_groups, len(units))}
        if b_hi - b_lo <= _DEGENERATE_WIDTH:
            notes.append("the bootstrap interval has zero width (every replicate gives the same difference): "
                         "it does not establish equivalence")
    return {
        "kind": PAIRED_BINARY, "n_pairs": n, **_exclusions(s),
        "reference": {"condition": a["conditions"][0], "correct": k_ref, "n": n, "accuracy_pct": pct(k_ref, n)},
        "treatment": {"condition": a["conditions"][1], "correct": k_treat, "n": n, "accuracy_pct": pct(k_treat, n)},
        "table": {"both_correct": both, "reference_only": len(ref_only), "treatment_only": len(treat_only), "both_wrong": neither,
                  "reference_only_ids": ref_only, "treatment_only_ids": treat_only},
        "difference_pp": {"estimate": pct(k_treat - k_ref, n), "ci_low": None if lo is None else 100 * lo, "ci_high": None if hi is None else 100 * hi,
                          "unit": "percentage_points",
                          "definition": "treatment accuracy minus reference accuracy",
                          "method": "Newcombe hybrid score interval for paired proportions (Newcombe 1998, method 10: "
                                    "Wilson score limits with the continuity-corrected phi)"},
        **extra,
        "test": {"name": "mcnemar_exact", "two_sided": True, "discordant": len(ref_only) + len(treat_only),
                 "p_value": mcnemar_exact(len(treat_only), len(ref_only))},
        "assumptions": ["pairs are the same item under both conditions", "items are treated as independent units"],
        "notes": notes,
    }


def equivalence_intervals(a: dict, observations: list[dict], policy: dict | None, boot: dict | None, level: Fraction) -> dict:
    """Intervals of a paired_binary difference at `level`, in percentage points, computed as analyse_paired_binary
    computes them: the Newcombe interval (None bounds when it collapses) and, with `boot`, the percentile bootstrap
    interval with the plan's seed and resamples. run uses them to judge equivalence at a Bonferroni level."""
    pairs = split_pairs(observations, a, policy)["pairs"]
    both = sum(1 for r, t in pairs if r["correct"] and t["correct"])
    ref_only = sum(1 for r, t in pairs if r["correct"] and not t["correct"])
    treat_only = sum(1 for r, t in pairs if t["correct"] and not r["correct"])
    _, lo, hi = newcombe_paired(both, treat_only, ref_only, len(pairs) - both - ref_only - treat_only, z_two_sided(float(level)))
    if hi - lo <= _DEGENERATE_WIDTH:
        lo = hi = None
    out = {"difference_pp": {"ci_low": None if lo is None else 100 * lo, "ci_high": None if hi is None else 100 * hi}}
    if boot is not None:
        units = bootstrap_units(pairs, boot.get("unit") == "group", lambda o: int(o["correct"]))
        b_lo, b_hi = bootstrap_paired(units, int(boot["resamples"]), int(boot["seed"]), level)["diff"]
        out["difference_pp_bootstrap"] = {"ci_low": 100 * b_lo, "ci_high": 100 * b_hi}
    return out


def analyse_paired_measure(a: dict, observations: list[dict], plan: dict, confidence: float) -> dict:
    """Paired token measure: mean and relative difference with a paired percentile bootstrap over units."""
    s = split_pairs(observations, a, plan.get("exclusion_policy"))
    m = a["measure"]
    usable = [(r, t) for r, t in s["pairs"] if r[m] is not None and t[m] is not None]
    missing = len(s["pairs"]) - len(usable)
    n = len(usable)
    if n == 0:
        raise ValueError(f"analysis {a['id']}: no scored pairs")
    ref_v = [r[m] for r, _ in usable]
    treat_v = [t[m] for _, t in usable]
    boot = plan["bootstrap"]
    use_groups = boot.get("unit") == "group"
    units = bootstrap_units(usable, use_groups, lambda o: o[m])
    ci = bootstrap_paired(units, int(boot["resamples"]), int(boot["seed"]), confidence)
    total_r, total_t = sum(ref_v), sum(treat_v)
    method = bootstrap_method(boot, use_groups, len(units))
    notes = []
    if missing:
        notes.append(f"{missing} pairs have no {m} on one side and are left out of this measure")
    if total_r == 0:
        rel = {"estimate": None, "ci_low": None, "ci_high": None}
        notes.append("relative difference not reported: the reference total is 0")
    elif ci["rel"] is None:
        rel = {"estimate": (total_t / total_r - 1) * 100, "ci_low": None, "ci_high": None}
        notes.append("relative interval not reported: some bootstrap resamples have a reference total of 0")
    else:
        rel = {"estimate": (total_t / total_r - 1) * 100, "ci_low": ci["rel"][0], "ci_high": ci["rel"][1]}
    return {
        "kind": PAIRED_MEASURE, "measure": m, "unit": "tokens", "base": "input" if m == "input_tokens" else "output",
        "n_pairs": n, **_exclusions(s), "missing_measure_pairs": missing,
        "reference": {"condition": a["conditions"][0], "total": total_r, "mean": total_r / n, "median": statistics.median(ref_v)},
        "treatment": {"condition": a["conditions"][1], "total": total_t, "mean": total_t / n, "median": statistics.median(treat_v)},
        "difference": {"estimate": (total_t - total_r) / n, "ci_low": ci["diff"][0], "ci_high": ci["diff"][1], "unit": "tokens",
                       "definition": "mean treatment minus mean reference", "method": method},
        "median_difference": statistics.median([t - r for r, t in zip(ref_v, treat_v)]),
        "relative_difference_pct": {**rel, "unit": "percent", "definition": "(mean treatment / mean reference - 1) * 100", "method": method},
        "assumptions": ["the bootstrap unit is independent of the others", "input and output tokens are never summed"],
        "notes": notes,
    }


def analyse_order_consistency(a: dict, observations: list[dict], z: float, policy: dict | None = None) -> dict:
    """Order consistency of a judge: share of pairs whose verdict changes when the two answers swap places.

    Each item is judged in order "ab" and in order "ba"; `response` is the answer picked, normalised to the original
    order, or "tie". A flip is a pair whose two responses differ (a tie on one side only counts). The rate is
    100 * flips / pairs with a Wilson score interval (no continuity correction). Flips are split into `position`
    (one answer in one order, the other answer in the other order) and `tie` (one side is a tie). Pairs with a
    non-ok side are excluded (see analysis_policy). Accuracy per order against a ground truth is a paired_binary
    analysis on the same conditions, not part of this one.
    """
    s = split_pairs(observations, a, analysis_policy(a, policy))
    pairs = s["pairs"]
    n = len(pairs)
    if n == 0:
        raise ValueError(f"analysis {a['id']}: no scored pairs")
    flipped = [(r, t) for r, t in pairs if r["response"] != t["response"]]
    k = len(flipped)
    with_tie = sum(1 for r, t in flipped if TIE_RESPONSE in (r["response"], t["response"]))
    lo, hi = wilson(k, n, z)
    notes = []
    if k == 0:
        notes.append("no flips: the interval still has a positive upper bound; zero flips in this sample is not proof of a judge that never flips")
    if s["excluded"]["invalid"] and policy is not None and policy.get("invalid") == "count_as_wrong":
        notes.append(f"{s['excluded']['invalid']} pairs with an unreadable verdict are excluded here, not counted as wrong: "
                     "a verdict that could not be read is neither the same answer nor a different one")
    shared: dict[str, int] = {}
    for r, _ in pairs:
        if r["group_id"] is not None:
            shared[r["group_id"]] = shared.get(r["group_id"], 0) + 1
    multi = sum(1 for v in shared.values() if v > 1)
    if multi:
        notes.append(f"{multi} groups hold more than one item; this interval treats items as independent")
    return {
        "kind": ORDER_CONSISTENCY, "n_pairs": n, **_exclusions(s),
        "flips": k, "consistent": n - k,
        "rate_pct": {"estimate": pct(k, n), "ci_low": 100 * lo, "ci_high": 100 * hi, "unit": "percent",
                     "definition": f"pairs whose verdict differs between order {a['conditions'][0]} and order {a['conditions'][1]}, over scored pairs",
                     "method": "Wilson score interval for a binomial proportion (1927), no continuity correction"},
        "flips_by_kind": {"position": k - with_tie, "tie": with_tie},
        "flipped_ids": [r["item_id"] for r, _ in flipped],
        "assumptions": ["the response is the answer picked, normalised to the original order, or \"tie\"",
                        "items are treated as independent units"],
        "notes": notes,
    }


def run(plan: dict, observations: list[dict], manifest: dict, preregistered: list[str],
        plan_sha256: str | None = None, legacy_plans: dict[str, str] | None = None) -> dict:
    """Validates, then computes every analysis of the plan. A block returns the issues and no analysis.

    `plan_sha256` is the sha256 of the bytes of the plan file the caller read `plan` from (main hashes the file it
    receives; the notebook hashes the plan file of the folder). `legacy_plans` is the list of historical plans
    (sha256 -> label); None reads legacy_plans.json next to this file. The plan is legacy only when its sha256 is in
    the list (see TRACK_CRITERION); without a sha256 no plan is.

    Multiplicity (see multiplicity_families): each confirmatory analysis with a p-value keeps its raw `test.p_value`
    and gains p_holm, family, m, alpha and decision. Equivalence never uses Holm: with k > 1 margins and families
    declared in the plan, each margin is judged on intervals at 1 - (1 - confidence_level) / k (Bonferroni); the
    published intervals stay at confidence_level. `equivalence.equivalence_interval_policy` says where the level of the
    decision came from. `plan_coverage` records the track of the plan and the legacy treatment (see plan_coverage).

    A legacy plan that declared no correction keeps the raw p-values: the Holm computed after the fact is in
    `additional_analysis` (see additional_analysis), never in `test`. `study_decision` is the decision of the study by
    the plan's decision_rules (see study_decision), apart from the decision of each test. `collection_check` is the
    plan against the run manifest and the observations (see collection_check); it is null only when the plan itself is
    invalid. `historical_decision` is what a legacy plan decided with, as computed (see historical_decision); null in a
    plan of the current track. On a block, study_decision, additional_analysis and historical_decision are null.

    Two things are kept apart. `execution.status` says whether the engine ran: completed, completed_with_warning or
    blocked, from validation.status (which stays as it is). `study_decision.outcome` is the scientific conclusion: met,
    not_met or inconclusive. An analysis whose excluded pairs are above exclusion_policy.max_excluded_fraction is
    computed and reported (completed_with_warning), carries `exclusion_limit` with above_limit true and a note, and
    every clause that reads it is inconclusive: nothing in the output calls it a passed test. In a plan of the current
    track `test` and `equivalence` carry `valid_for_decision` (false above the limit, with `invalid_reason`
    excluded_above_limit; true otherwise): the computed `decision` and `equivalent` stay as computed and are a decision
    only when valid_for_decision is true. The key speaks of the limit only: an exploratory analysis is no input of the
    rule either way. A legacy plan gets neither key."""
    if legacy_plans is None:
        legacy_plans = load_legacy_plans(Path(__file__).with_name(LEGACY_PLANS_FILE))
    legacy = plan_sha256 is not None and plan_sha256 in legacy_plans
    issues = validate(observations, plan, manifest, legacy)
    plan_valid = isinstance(plan, dict) and not any(i["level"] == BLOCK for i in validate_plan(plan, legacy))
    collection = collection_check(plan, observations, manifest, legacy)[0] if plan_valid and isinstance(manifest, dict) else None
    c = plan.get("confidence_level", DEFAULT_CONFIDENCE) if isinstance(plan, dict) else None
    confidence = float(c) if _is_number(c) and 0 < c < 1 else None
    blocked = any(i["level"] == BLOCK for i in issues)
    if not blocked:
        labels = {a["id"]: "confirmatory" if a.get("confirmatory") is True and a["id"] in preregistered else "exploratory"
                  for a in plan["analyses"]}
        multiplicity, extra = multiplicity_families(plan, labels)
        margins = equivalence_margins(plan)
        k = len(margins)
        bonferroni = k > 1 and multiplicity["source"] == "plan"
        if k > 1 and not bonferroni:
            extra.append(issue(WARN, "equivalence_level_from_plan",
                               f"{k} equivalence margins judged on intervals at the level fixed in the plan (confidence_level "
                               f"{confidence}). The plan declares no multiplicity families, so the engine applied no additional "
                               f"adjustment, to avoid adjusting twice. Whether that level accounts for the {k} claims is for "
                               "the plan to say, not the engine"))
        issues = issues + extra
    status = BLOCK if blocked else WARN if issues else "pass"
    ids = manifest if isinstance(manifest, dict) else {}  # a manifest that is not an object is a block (manifest_type)
    result = {"schema": SCHEMA_ANALYSIS, "experiment_id": ids.get("experiment_id"), "run_id": ids.get("run_id"),
              "confidence_level": confidence, "validation": {"status": status, "issues": issues},
              "execution": {"status": EXECUTION_STATUS[status], "derived_from": "validation.status", "note": EXECUTION_NOTE},
              "plan_coverage": plan_coverage(plan, legacy, plan_sha256, legacy_plans.get(plan_sha256) if legacy else None)
              if isinstance(plan, dict) else None, "collection_check": collection,
              "multiplicity": None if blocked else multiplicity, "study_decision": None, "additional_analysis": None,
              "historical_decision": None,
              "analyses": [], "provenance": {"python": sys.version.split()[0]}}
    if status == BLOCK:
        return result
    z = z_two_sided(confidence)
    current = plan_track(plan, legacy) == TRACK_CURRENT
    limit_of = exclusion_limits(collection)
    tests: dict[str, dict] = {}
    for a in plan["analyses"]:
        if a["kind"] == PAIRED_BINARY:
            boot = plan["bootstrap"] if accuracy_bootstrap(plan) and a["id"] in margins else None
            body = analyse_paired_binary(a, observations, z, plan.get("exclusion_policy"), boot, confidence)
            tests[a["id"]] = body["test"]
            if a["id"] in margins and bonferroni:
                level = 1 - (1 - _exact(confidence)) / k
                decision = equivalence_intervals(a, observations, plan.get("exclusion_policy"), boot, level)
                body["equivalence"] = {**equivalence(decision["difference_pp"], margins[a["id"]], decision.get("difference_pp_bootstrap"), current),
                                       "interval_level": float(level), "k": k,
                                       "equivalence_interval_policy": equivalence_interval_policy(k, True, float(level)),
                                       "decision_intervals": decision}
            elif a["id"] in margins:
                body["equivalence"] = {**equivalence(body["difference_pp"], margins[a["id"]], body.get("difference_pp_bootstrap"), current),
                                       "interval_level": confidence, "k": k,
                                       "equivalence_interval_policy": equivalence_interval_policy(k, False, confidence)}
            if a["id"] in margins:
                # "includes zero" alone is still not equivalence; with a margin, the equivalence block says whether it is
                body["notes"] = [n.replace("this is not evidence of equivalence",
                                           "equivalence is judged only against the pre-registered margin (see equivalence)")
                                 for n in body["notes"]]
        elif a["kind"] == ORDER_CONSISTENCY:
            body = analyse_order_consistency(a, observations, z, plan.get("exclusion_policy"))
        else:
            body = analyse_paired_measure(a, observations, plan, confidence)
        if a["id"] in limit_of:
            # the share of the planned pairs that left this analysis against the limit of the plan. Above it the
            # analysis is still reported with what it has, and it says here that it concludes nothing
            share = limit_of[a["id"]]
            body["exclusion_limit"] = share
            if share["above_limit"]:
                wrong = share["numerator_parts"]["invalid_counted_as_wrong"]
                body["notes"] = body["notes"] + [
                    f"{NOTE_ABOVE_LIMIT}: {share['numerator']} of {share['denominator']} planned pairs excluded"
                    + (f" or counted as wrong ({wrong} kept with an invalid side counted as wrong)" if wrong else "") + ", "
                    f"exclusion_policy.{POLICY_LIMIT} {describe(share['limit'])}. The analysis is reported and concludes nothing: "
                    "every clause of the decision rule that reads it is inconclusive, and its test or equivalence result is not "
                    "a result of the study"]
        if current:
            # the test and the equivalence are computed and reported whatever the exclusions; whether they may be read
            # as a decision is said next to them: never above the limit of the plan
            above = a["id"] in limit_of and limit_of[a["id"]]["above_limit"]
            for block in ("test", "equivalence"):
                if block in body:
                    body[block].update({"valid_for_decision": not above, "invalid_reason": REASON_ABOVE_LIMIT if above else None})
        result["analyses"].append({"id": a["id"], "model": a["model"], "role": a.get("role", "secondary"), "label": labels[a["id"]], **body})
    alpha = multiplicity["alpha"]
    for f in multiplicity["families"]:
        adjusted = holm({x: tests[x]["p_value"] for x in f["analyses"]})
        for x in f["analyses"]:
            tests[x].update({"p_holm": adjusted[x], "family": f["id"], "m": f["m"], "alpha": alpha,
                             "decision": holm_decision(adjusted[x], alpha)})
    result["additional_analysis"] = additional_analysis(plan, labels, tests, legacy)
    result["historical_decision"] = historical_decision(plan, result["analyses"], legacy)
    result["study_decision"] = study_decision(plan, result["analyses"], confidence, legacy, excluded_above_limit(collection))
    return result


def sha256_file(path: Path) -> str:
    """sha256 of a file's bytes, hex."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    """CLI: `run` writes analysis.json; exit 2 on a validation block, 0 otherwise."""
    p = argparse.ArgumentParser(description="analysis engine")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--plan", type=Path, required=True)
    r.add_argument("--observations", type=Path, required=True)
    r.add_argument("--manifest", type=Path, required=True)
    r.add_argument("--preregistered", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--legacy-plans", type=Path, default=Path(__file__).with_name(LEGACY_PLANS_FILE),
                   help="list of historical plans (default: legacy_plans.json next to this file)")
    args = p.parse_args(argv)
    # the plan is parsed from the very bytes that are hashed: the sha256 the list is checked against is the one of
    # the file received (the same sha256 that was recorded when the plan was approved)
    plan_bytes = args.plan.read_bytes()
    plan = json.loads(plan_bytes.decode("utf-8"))
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    prereg = json.loads(args.preregistered.read_text(encoding="utf-8"))
    result = run(plan, read_jsonl(args.observations), manifest, prereg,
                 plan_sha256=hashlib.sha256(plan_bytes).hexdigest(), legacy_plans=load_legacy_plans(args.legacy_plans))
    result["provenance"]["analysis_py_sha256"] = sha256_file(Path(__file__))
    result["provenance"]["legacy_plans_sha256"] = sha256_file(args.legacy_plans) if args.legacy_plans.is_file() else None
    result["provenance"]["inputs"] = {k: sha256_file(getattr(args, k)) for k in ("plan", "observations", "manifest", "preregistered")}
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return 2 if result["validation"]["status"] == BLOCK else 0


if __name__ == "__main__":
    sys.exit(main())
