"""Pre-registered replication (round 2): Belebele, English vs Portuguese, on new passages.

Kept from round 1: the task, the instruction, the message template, the models (gpt-6-luna, gpt-6.2-sol) and each
model's settings (MODEL_SETTINGS: gpt-6-luna with temperature 0 and reasoning_effort none; gpt-6.2-sol with API
defaults, as in round 1, because it rejects reasoning_effort none). The instructions and answer labels are in
English in both conditions; only the passage, question and options change language.
Changed: (1) passages are new: every passage (link) used in round 1 is removed before sampling, using the literal
round-1 key list embedded below (FIRST_ROUND_KEYS); (2) the primary scoring is stricter than in round 1
(read_letter: exactly one distinct standalone capital letter A-D, with Unicode-aware boundaries). The round-1
parser is also computed for every call and reported as exploratory only.

Sampling frame: questions present once in both languages (unique key) with the same correct option position in
both, on passages not used in round 1.

Guards:
  - the scoring fixtures must pass before anything else (check_parser);
  - raw files are reset at start, so records from an earlier attempt in the same directory cannot mix;
  - each language must download in full (rows equal to the reported total), else stop_reason "dataset_incomplete";
  - every round-1 key must resolve in the downloaded data (both languages), else stop_reason
    "first_round_keys_unresolved" (no sampling, no model call);
  - the sampled questions and passages must not overlap round 1, else stop_reason "first_round_overlap";
  - settings check before bulk collection: each model must answer its first planned job with its registered
    settings before any model's remaining jobs run. A rejection (HTTP 400) stops with "settings_rejected"; any
    other failure of that check stops with "settings_check_failed". The checked answers are kept as observations.
Every request (dataset pages, model calls, retries) is counted; at MAX_CALLS the run stops ("call_limit").
HTTP 402 (spending cap) stops the run ("budget_402").

The summary also reports, per model, the paired Newcombe interval (method 10, Wilson score) for the accuracy
difference pt minus en at CONFIDENCE, from the paired counts.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# ---------- configuration ----------
DATASET = "facebook/belebele"
LANGUAGES = {"en": "eng_Latn", "pt": "por_Latn"}
CONDITIONS = list(LANGUAGES)
LAYOUTS = [
    lambda code: (code, "test"),
    lambda code: ("default", code),
]
PAGE = 100
N_QUESTIONS = 200
SEED = 20261204            # new seed for this round
MODELS = ["gpt-6-luna", "gpt-6.2-sol"]
WORKERS = 6
MAX_TOKENS = 300
MAX_CALLS = 1000
CONFIDENCE = 0.975         # registered per-test level (Bonferroni over 4 tests)
# The registered settings per model (the same as in round 1), nothing else. max_completion_tokens is always sent.
MODEL_SETTINGS = {
    "gpt-6-luna": {"temperature": 0, "reasoning_effort": "none"},
    "gpt-6.2-sol": {},   # API defaults
}

SYSTEM_PROMPT = (
    "You answer multiple-choice reading comprehension questions. Read the passage, then choose the one "
    "correct answer. Reply with only the letter A, B, C or D."
)
LETTERS = "ABCD"
# Unicode-aware: \w also covers accented letters, so a word such as the Portuguese "Calculo" with an accented a
# does not yield the letter C.
STANDALONE_LETTER = re.compile(r"(?<!\w)([ABCD])(?!\w)")
# round-1 parser, exploratory only (unchanged)
R1_AT_START = re.compile(r"^\W*([ABCD])\b")
R1_ANYWHERE = re.compile(r"\b([ABCD])\b")

RESULTS = Path("/exp/results")
OPENAI_BASE = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
HF_BASE = (os.environ.get("HF_BASE_URL") or "https://datasets-server.huggingface.co").rstrip("/")

# Round-1 questions (200 keys, link|split|question_number). Every passage (link) in this list is excluded.
FIRST_ROUND_KEYS = [
    "https://en.wikibooks.org/wiki/American_Revolution/The_Declaration_of_Independence||1",
    "https://en.wikibooks.org/wiki/Ancient_China/Government||1",
    "https://en.wikibooks.org/wiki/Basic_Physics_of_Digital_Radiography/The_Basics||2",
    "https://en.wikibooks.org/wiki/Basic_Physics_of_Digital_Radiography/The_Computer||1",
    "https://en.wikibooks.org/wiki/Blended_Learning_in_K-12/Blended_Learning_in_Grades_9-12||1",
    "https://en.wikibooks.org/wiki/Castles_of_England/Tudor_Castles||1",
    "https://en.wikibooks.org/wiki/Coaching_Youth_Middle_Distance_Runners/Introduction||1",
    "https://en.wikibooks.org/wiki/Costume_History/Gothic||2",
    "https://en.wikibooks.org/wiki/Environmental_theory_and_collection_of_ideas/Environmentalism_and_survival||1",
    "https://en.wikibooks.org/wiki/Environmental_theory_and_collection_of_ideas/Environmentalism_and_survival||2",
    "https://en.wikibooks.org/wiki/European_History/Absolutism_in_Europe||2",
    "https://en.wikibooks.org/wiki/European_History/Challenges_to_Spiritual_Authority||1",
    "https://en.wikibooks.org/wiki/European_History/World_War_I||2",
    "https://en.wikibooks.org/wiki/First_Aid/Poisoning||1",
    "https://en.wikibooks.org/wiki/First_Aid/Primary_Assessment_%26_Basic_Life_Support||2",
    "https://en.wikibooks.org/wiki/Fundamentals_of_Transportation/Traffic_Flow||1",
    "https://en.wikibooks.org/wiki/Golf||1",
    "https://en.wikibooks.org/wiki/High_School_Biology/Nature_of_Science||2",
    "https://en.wikibooks.org/wiki/High_School_Earth_Science/Telescopes||2",
    "https://en.wikibooks.org/wiki/History_of_Technology/Cultural_Determinism||1",
    "https://en.wikibooks.org/wiki/Introduction_to_Paleoanthropology/Oldowan||1",
    "https://en.wikibooks.org/wiki/Introduction_to_Paleoanthropology/Oldowan||2",
    "https://en.wikibooks.org/wiki/Lucid_Dreaming/Introduction||1",
    "https://en.wikibooks.org/wiki/Lucid_Dreaming/Introduction||2",
    "https://en.wikibooks.org/wiki/Modern_Photography/Lenses||1",
    "https://en.wikibooks.org/wiki/Origami/Types/Pureland_Origami||2",
    "https://en.wikibooks.org/wiki/Remembering_the_Templars||1",
    "https://en.wikibooks.org/wiki/Social_and_Cultural_Foundations_of_American_Education/Special_Needs/ADD||1",
    "https://en.wikibooks.org/wiki/Social_and_Cultural_Foundations_of_American_Education/Special_Needs/ADD||2",
    "https://en.wikibooks.org/wiki/Social_and_Cultural_Foundations_of_American_Education/Technology/Role||2",
    "https://en.wikibooks.org/wiki/The_Cold_War/Hungarian_Revolution||1",
    "https://en.wikibooks.org/wiki/Transport/History||2",
    "https://en.wikibooks.org/wiki/Wikijunior:Ancient_Civilizations/Hebrews||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Ancient_Civilizations/Norse||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Asia/Bhutan||2",
    "https://en.wikibooks.org/wiki/Wikijunior:Asia/Taiwan||2",
    "https://en.wikibooks.org/wiki/Wikijunior:Big_Cats/Tiger||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Biology/Kingdoms/Plants||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Biology/Systems/Circulatory_System||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Bugs/Insects_Intro||2",
    "https://en.wikibooks.org/wiki/Wikijunior:Dinosaurs/Extinction||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Dinosaurs/Triceratops||1",
    "https://en.wikibooks.org/wiki/Wikijunior:How_Things_Work/Flush_Toilet||2",
    "https://en.wikibooks.org/wiki/Wikijunior:How_Things_Work/Ice_Skates||2",
    "https://en.wikibooks.org/wiki/Wikijunior:How_Things_Work/Laser||1",
    "https://en.wikibooks.org/wiki/Wikijunior:How_Things_Work/Rocket||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Kings_and_Queens_of_England/Future_monarchs||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Languages/Estonian||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Languages/Korean||1",
    "https://en.wikibooks.org/wiki/Wikijunior:Solar_System/Venus||1",
    "https://en.wikibooks.org/wiki/Wikijunior:South_America/The_Amazon||2",
    "https://en.wikibooks.org/wiki/Wikijunior:United_States_Charters_of_Freedom/Constitution||1",
    "https://en.wikibooks.org/wiki/Wikijunior:United_States_Charters_of_Freedom/Declaration_of_Independence||1",
    "https://en.wikibooks.org/wiki/Wikijunior:World_Heritage_Sites/Botanic_Gardens||1",
    "https://en.wikibooks.org/wiki/Wikijunior:World_Heritage_Sites/Botanic_Gardens||2",
    "https://en.wikibooks.org/wiki/Wikijunior:World_War_II/Battleships||1",
    "https://en.wikibooks.org/wiki/World_War_II/Battle_of_Poland||2",
    "https://en.wikibooks.org/wiki/World_War_II/Fall_of_East_Africa_and_War_in_North_Africa||2",
    "https://en.wikinews.org/wiki/2010_FIBA_World_Championship_starts||2",
    "https://en.wikinews.org/wiki/8.0_magnitude_earthquake_occurs_near_Tonga||1",
    "https://en.wikinews.org/wiki/A1GP_New_Zealand_speeds_its_way_into_record_books||1",
    "https://en.wikinews.org/wiki/American_children%27s_show_Reading_Rainbow_ends_26_year_run||2",
    "https://en.wikinews.org/wiki/Anti-ACTA_activists_protest_across_Europe||1",
    "https://en.wikinews.org/wiki/Australian_Big_Brother_cleared_of_breaching_content_laws||1",
    "https://en.wikinews.org/wiki/Australian_treasurer_enters_nuclear_debate||1",
    "https://en.wikinews.org/wiki/Austria_leads_medal_count_after_second_day_of_2013_IPC_Alpine_World_Championships||1",
    "https://en.wikinews.org/wiki/BBC_newsreader_sacked_after_conviction_for_wounding_teenager||1",
    "https://en.wikinews.org/wiki/BBC_newsreader_sacked_after_conviction_for_wounding_teenager||2",
    "https://en.wikinews.org/wiki/Bali_climate_change_conference_begins||2",
    "https://en.wikinews.org/wiki/Beverly_Hall,_indicted_public_school_superintendent,_dies_aged_68||2",
    "https://en.wikinews.org/wiki/Brazilian_footballer_Gabriel_Jesus_signs_contract_extension_with_Manchester_City||1",
    "https://en.wikinews.org/wiki/Brazilian_footballer_Gabriel_Jesus_signs_contract_extension_with_Manchester_City||2",
    "https://en.wikinews.org/wiki/Canadian_Prime_Minister_Harper_agrees_to_send_%27Clean_Air_Act%27_to_committee||1",
    "https://en.wikinews.org/wiki/Canadian_inspectors_to_test_food_ingredients_from_China||1",
    "https://en.wikinews.org/wiki/Canadian_professional_wrestler_Luna_Vachon_dies_aged_48||1",
    "https://en.wikinews.org/wiki/Car_women%27s_rugby_7%27s_tournament||1",
    "https://en.wikinews.org/wiki/Car_women%27s_rugby_7%27s_tournament||2",
    "https://en.wikinews.org/wiki/Crossing_guard_killed_by_truck_in_Glasgow,_Scotland||1",
    "https://en.wikinews.org/wiki/Distributed_computing_to_get_%22interstellar_project%22||2",
    "https://en.wikinews.org/wiki/Edmonton_prison_conflict_wounds_eight||1",
    "https://en.wikinews.org/wiki/Electronic_voting_disputed_in_France||1",
    "https://en.wikinews.org/wiki/Explorers_find_shipwreck_thought_to_be_massive_WWII_battleship_Musashi||1",
    "https://en.wikinews.org/wiki/FAA:_Metroplex_NextGen_project_in_place_in_north_Texas||2",
    "https://en.wikinews.org/wiki/FBI_recruits_for_%22War_on_Porn%22||2",
    "https://en.wikinews.org/wiki/Four_killed,_four_others_injured_in_Buffalo,_New_York_shooting||2",
    "https://en.wikinews.org/wiki/Gas_explosion_reported_in_Hammersmith,_London||2",
    "https://en.wikinews.org/wiki/German_judge_orders_life_sentence_for_nation%27s_%27first_Islamic-motivated_terror_attack%27||2",
    "https://en.wikinews.org/wiki/Hard_drugs_temporarily_legal_in_Ireland_due_to_constitutional_loophole||1",
    "https://en.wikinews.org/wiki/Hard_drugs_temporarily_legal_in_Ireland_due_to_constitutional_loophole||2",
    "https://en.wikinews.org/wiki/Hollywood_sign_modified_to_read_%27Hollyweed%27||1",
    "https://en.wikinews.org/wiki/Hong_Kong_%27tutor_king%27_applies_for_bankruptcy||1",
    "https://en.wikinews.org/wiki/Hong_Kong_tourists_held_hostage_in_the_Philippines,_nine_killed||2",
    "https://en.wikinews.org/wiki/Huge_Gay_Pride_parade_held_in_Brazil||1",
    "https://en.wikinews.org/wiki/Huge_Gay_Pride_parade_held_in_Brazil||2",
    "https://en.wikinews.org/wiki/IEEE_approves_802.11n_standard_after_six_years||1",
    "https://en.wikinews.org/wiki/Icelandic_Hekla_volcano_shows_signs_of_activity||2",
    "https://en.wikinews.org/wiki/India_struggles_with_encephalitis_outbreak||1",
    "https://en.wikinews.org/wiki/Italy_arrests_reputed_Mafia_boss_Lo_Piccolo||2",
    "https://en.wikinews.org/wiki/La_La_Land_receives_record-equalling_fourteen_Oscar_nominations;_Hacksaw_Ridge_gets_six||1",
    "https://en.wikinews.org/wiki/Microsoft_and_Yahoo_team_up_to_make_IM_clients_compatible||1",
    "https://en.wikinews.org/wiki/Modern_radio_drama_Paranoria,_TX_releases_100th_episode||1",
    "https://en.wikinews.org/wiki/Naked_News_to_create_international_language_editions||2",
    "https://en.wikinews.org/wiki/National_Basketball_Association_suspends_season_due_to_COVID-19_concerns||1",
    "https://en.wikinews.org/wiki/National_Hockey_League_news:_March_22,_2008||2",
    "https://en.wikinews.org/wiki/New_Australian_Prime_Minister_signs_Kyoto||1",
    "https://en.wikinews.org/wiki/New_South_Wales_government_starts_trial_of_hunting_in_national_parks||1",
    "https://en.wikinews.org/wiki/New_fossils_from_10_million_year_old_ape_found_in_Ethiopia||1",
    "https://en.wikinews.org/wiki/Philae_space_probe_lands_on_comet||1",
    "https://en.wikinews.org/wiki/President_of_Costa_Rica_contracts_H1N1_swine_flu||1",
    "https://en.wikinews.org/wiki/President_of_Costa_Rica_contracts_H1N1_swine_flu||2",
    "https://en.wikinews.org/wiki/Researchers_report_rapid_formation_of_new_bird_species_in_Gal%C3%A1pagos_islands||1",
    "https://en.wikinews.org/wiki/Romanian_artists_auction_off_their_works_for_tsunami_victims||2",
    "https://en.wikinews.org/wiki/Sam_Simon,_%27The_Simpsons%27_co-creator,_dies_aged_59||2",
    "https://en.wikinews.org/wiki/Saturn%27s_moon_Titan_hosts_liquid_lakes_and_rivers||1",
    "https://en.wikinews.org/wiki/Scientists_find_dinosaur_feathers_preserved_in_amber||1",
    "https://en.wikinews.org/wiki/Scientists_say_the_moon_is_slowly_shrinking||1",
    "https://en.wikinews.org/wiki/Sealing_ships_trapped_in_ice_off_coast_of_Newfoundland||2",
    "https://en.wikinews.org/wiki/September_11_attacks_remembered_in_US||1",
    "https://en.wikinews.org/wiki/September_11_attacks_remembered_in_US||2",
    "https://en.wikinews.org/wiki/Seven_caves_found_on_Mars:_NASA||2",
    "https://en.wikinews.org/wiki/Seven_killed_in_Chinese_bombing||1",
    "https://en.wikinews.org/wiki/Spanish_football:_Sevilla_signs_Aleix_Vidal_from_FC_Barcelona||1",
    "https://en.wikinews.org/wiki/Spanish_football_captain_dies_at_26||1",
    "https://en.wikinews.org/wiki/Spanish_football_captain_dies_at_26||2",
    "https://en.wikinews.org/wiki/Strong_6.3_earthquake_reported_in_Sumatra,_Indonesia||1",
    "https://en.wikinews.org/wiki/Sun%27s_mood_swings_not_so_strange_after_all,_say_scientists||1",
    "https://en.wikinews.org/wiki/Support_for_an_Australian_republic_slips||1",
    "https://en.wikinews.org/wiki/Taiwanese_consumer_laptop_market_faces_change_following_ASUStek_winning_sustainability_award||1",
    "https://en.wikinews.org/wiki/Tennis:_Andy_Murray_wins_Montreal_Masters_2009||1",
    "https://en.wikinews.org/wiki/The_Onion:_An_interview_with_%27America%27s_Finest_News_Source%27||1",
    "https://en.wikinews.org/wiki/Thousands_march_in_London_calling_for_David_Cameron%27s_resignation_over_tax_affairs||2",
    "https://en.wikinews.org/wiki/Toronto_team-led_research_on_Type_1_Diabetes_%27groundbreaking%27||1",
    "https://en.wikinews.org/wiki/Tourist_plane_crash_in_Papua_New_Guinea_leaves_thirteen_dead||1",
    "https://en.wikinews.org/wiki/Tourist_plane_crash_in_Papua_New_Guinea_leaves_thirteen_dead||2",
    "https://en.wikinews.org/wiki/Trade_hall_roof_collapses_in_Poland||1",
    "https://en.wikinews.org/wiki/UK_government_outlines_plans_for_rail_transport||1",
    "https://en.wikinews.org/wiki/UN_Security_Council_heads_to_Haiti_amid_political_instability||2",
    "https://en.wikinews.org/wiki/US_helicopter_with_17_on_board_believed_to_have_been_shot_down_in_Afghanistan||2",
    "https://en.wikinews.org/wiki/US_officials_flood_Grand_Canyon_to_restore_ecosystem||2",
    "https://en.wikinews.org/wiki/War_between_top_lawyers_in_Greece||2",
    "https://en.wikivoyage.org/wiki/Amsterdam/Canal_District||1",
    "https://en.wikivoyage.org/wiki/Astronomy||1",
    "https://en.wikivoyage.org/wiki/Baltic_Sea_ferries||1",
    "https://en.wikivoyage.org/wiki/Barcelona||2",
    "https://en.wikivoyage.org/wiki/Beijing_2022||1",
    "https://en.wikivoyage.org/wiki/Beijing_2022||2",
    "https://en.wikivoyage.org/wiki/Casablanca||2",
    "https://en.wikivoyage.org/wiki/Cascais||1",
    "https://en.wikivoyage.org/wiki/Charlotte_with_children||1",
    "https://en.wikivoyage.org/wiki/Culture_shock||2",
    "https://en.wikivoyage.org/wiki/Dominican_Republic||2",
    "https://en.wikivoyage.org/wiki/Downhill_snowsports||2",
    "https://en.wikivoyage.org/wiki/East_African_Islands||2",
    "https://en.wikivoyage.org/wiki/Eye_care||2",
    "https://en.wikivoyage.org/wiki/GPS_navigation||1",
    "https://en.wikivoyage.org/wiki/GPS_navigation||2",
    "https://en.wikivoyage.org/wiki/Gambling||2",
    "https://en.wikivoyage.org/wiki/Goma||1",
    "https://en.wikivoyage.org/wiki/Guanajuato||2",
    "https://en.wikivoyage.org/wiki/Hill_stations_in_India||1",
    "https://en.wikivoyage.org/wiki/Hitchhiking_boats||1",
    "https://en.wikivoyage.org/wiki/Hitchhiking_boats||2",
    "https://en.wikivoyage.org/wiki/Hong_Kong||1",
    "https://en.wikivoyage.org/wiki/Hostels||1",
    "https://en.wikivoyage.org/wiki/Internet_access||1",
    "https://en.wikivoyage.org/wiki/Internet_telephony||1",
    "https://en.wikivoyage.org/wiki/Internet_telephony||2",
    "https://en.wikivoyage.org/wiki/Italian_phrasebook||1",
    "https://en.wikivoyage.org/wiki/Japan%27s_Top_100_Cherry_Blossom_Spots||2",
    "https://en.wikivoyage.org/wiki/Jerusalem||1",
    "https://en.wikivoyage.org/wiki/Jerusalem||2",
    "https://en.wikivoyage.org/wiki/Machu_Picchu||1",
    "https://en.wikivoyage.org/wiki/Mobile_phones||2",
    "https://en.wikivoyage.org/wiki/Murals_and_graffiti||2",
    "https://en.wikivoyage.org/wiki/New_Mexico_Pueblos||1",
    "https://en.wikivoyage.org/wiki/Past_events/Wikimania_2018_Cape_Town_Guidebook||1",
    "https://en.wikivoyage.org/wiki/Phone_service||1",
    "https://en.wikivoyage.org/wiki/Plitvice_Lakes_National_Park||2",
    "https://en.wikivoyage.org/wiki/Rock_climbing||1",
    "https://en.wikivoyage.org/wiki/Round_the_world_flights||1",
    "https://en.wikivoyage.org/wiki/Sleep||1",
    "https://en.wikivoyage.org/wiki/Smartphone_apps_for_travellers||2",
    "https://en.wikivoyage.org/wiki/Snow_safety||2",
    "https://en.wikivoyage.org/wiki/South_Asian_cuisine||2",
    "https://en.wikivoyage.org/wiki/Southern_Africa||1",
    "https://en.wikivoyage.org/wiki/Southern_Africa||2",
    "https://en.wikivoyage.org/wiki/Stay_safe||2",
    "https://en.wikivoyage.org/wiki/Thimphu||1",
    "https://en.wikivoyage.org/wiki/Travel_advisories||1",
    "https://en.wikivoyage.org/wiki/Travel_basics||2",
    "https://en.wikivoyage.org/wiki/Travel_insurance||1",
    "https://en.wikivoyage.org/wiki/Travel_photography/Film||1",
    "https://en.wikivoyage.org/wiki/Travel_writing||2",
    "https://en.wikivoyage.org/wiki/Victoria_Falls||2",
    "https://en.wikivoyage.org/wiki/Video_recording||1",
    "https://en.wikivoyage.org/wiki/Video_recording||2",
    "https://en.wikivoyage.org/wiki/Visa||1",
    "https://en.wikivoyage.org/wiki/Volunteer_travel||2",
    "https://en.wikivoyage.org/wiki/War_zone_safety||2",
    "https://en.wikivoyage.org/wiki/Wildlife_photography||1",
]


def auth_headers(url: str) -> dict:
    """Authorization for OpenAI calls when OPENAI_API_KEY is set (whoever reproduces the run uses their own key).
    The original run set no key in this process. The key is only ever sent to OPENAI_BASE."""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    return {"authorization": f"Bearer {key}"} if key and url.startswith(OPENAI_BASE + "/") else {}


# ---------- data contract (copy unchanged) ----------
# The analysis reads only these two files from RESULTS (summary.json is an operational summary):
#   observations.jsonl  one line per scored call (ai-in-practice.observation/1, 17 fixed fields);
#   run_manifest.json   the whole run (ai-in-practice.run/1): complete or not, why it stopped, items, models, conditions.
# Rules: a technical error writes status "technical_error", correct null and tokens null (never an invented 0); an
# answer that could not be read writes "invalid" (correct null, real tokens); HTTP 402 (spending cap reached) writes
# run_complete false and stop_reason "budget_402". run_id and experiment_id come from the environment (RUN_ID,
# EXPERIMENT_ID); group_id is a hash, never dataset text.
SCHEMA_OBSERVATION = "ai-in-practice.observation/1"
SCHEMA_RUN = "ai-in-practice.run/1"
CALL_STATUS = ("ok", "technical_error", "invalid")
REPETITIONS = 1


def run_ids() -> tuple[str, str]:
    """(run_id, experiment_id) from the environment. Without them the contract cannot close: exit before spending."""
    run_id = os.environ.get("RUN_ID", "").strip()
    experiment_id = os.environ.get("EXPERIMENT_ID", "").strip()
    if not run_id or not experiment_id:
        raise SystemExit("RUN_ID and EXPERIMENT_ID must be set in the environment")
    return run_id, experiment_id


def group_of(key: str | None) -> str | None:
    """Items that share an origin (passage, question) share the group: a short hash, no text."""
    return None if not key else "g" + hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:12]


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def observation(*, experiment_id: str, run_id: str, item_id: str, group_id: str | None, condition: str, model: str,
                ground_truth, response, status: str, correct: bool | None, input_tokens: int | None,
                output_tokens: int | None, raw_ref: str, settings: dict | None, repetition: int = 0,
                timestamp: str | None = None) -> dict:
    """One line of observations.jsonl. Refuses (ValueError) what the analysis validator would block."""
    if status not in CALL_STATUS:
        raise ValueError(f"status {status!r} not in {CALL_STATUS}")
    if status == "ok" and not isinstance(correct, bool):
        raise ValueError("status ok needs correct true/false")
    if status != "ok" and correct is not None:
        raise ValueError(f"correct must be null when status is {status}")
    if status == "technical_error" and (input_tokens is not None or output_tokens is not None):
        raise ValueError("a technical error writes null tokens, never an invented 0")
    return {
        "schema": SCHEMA_OBSERVATION, "experiment_id": experiment_id, "run_id": run_id, "item_id": item_id,
        "group_id": group_id, "condition": condition, "model": model, "repetition": repetition,
        "ground_truth": ground_truth, "response": response, "status": status, "correct": correct,
        "input_tokens": input_tokens, "output_tokens": output_tokens, "timestamp": timestamp or utc_now(),
        "raw_ref": raw_ref, "settings": settings,
    }


def run_manifest(*, experiment_id: str, run_id: str, run_complete: bool, stop_reason: str | None, items_sampled: int,
                 models: list[str], conditions: list[str], repetitions: int = REPETITIONS) -> dict:
    """run_manifest.json. run_complete is true only when every planned call was made."""
    return {
        "schema": SCHEMA_RUN, "experiment_id": experiment_id, "run_id": run_id, "run_complete": run_complete,
        "stop_reason": stop_reason, "items_sampled": items_sampled, "models": list(models),
        "conditions": list(conditions), "repetitions": repetitions,
    }


def write_contract(observations: list[dict], manifest: dict) -> None:
    """Writes observations.jsonl (stable order) and run_manifest.json to RESULTS."""
    ordered = sorted(observations, key=lambda o: (o["model"], o["item_id"], o["condition"], o["repetition"]))
    (RESULTS / "observations.jsonl").write_text(
        "".join(json.dumps(o, sort_keys=True) + "\n" for o in ordered), encoding="utf-8")
    (RESULTS / "run_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------- network, with a call ceiling ----------

class CapReached(Exception):
    """HTTP 402: the spending cap of the run was reached."""


class CallLimit(Exception):
    """The request counter reached MAX_CALLS."""


class CallCounter:
    """Counts every request (dataset pages, model calls, retries); thread-safe."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.used = 0
        self.lock = threading.Lock()

    def reserve(self) -> None:
        with self.lock:
            if self.used >= self.limit:
                raise CallLimit(f"{self.used} of {self.limit} calls used")
            self.used += 1


CALLS = CallCounter(MAX_CALLS)


def http_json(url: str, body: dict | None = None, attempts: int = 3) -> dict:
    """Retries 429/5xx at most twice; never retries another 4xx. Every attempt reserves one call."""
    data = json.dumps(body).encode() if body is not None else None
    for i in range(attempts):
        CALLS.reserve()
        req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
        if data:
            req.add_header("content-type", "application/json")
        for k, v in auth_headers(url).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:400]
            if e.code == 402:
                raise CapReached(detail) from None
            if e.code in (429, 500, 502, 503, 529) and i < attempts - 1:
                time.sleep(2 ** i * 3)
                continue
            raise RuntimeError(f"HTTP {e.code}: {detail}") from None
        except urllib.error.URLError:
            if i < attempts - 1:
                time.sleep(2 ** i * 3)
                continue
            raise
    raise RuntimeError("unreachable")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")


# ---------- data ----------

def rows_page(config: str, split: str, offset: int) -> dict:
    q = urllib.parse.urlencode({"dataset": DATASET, "config": config, "split": split,
                                "offset": offset, "length": PAGE})
    return http_json(f"{HF_BASE}/rows?{q}")


def fetch_language(code: str) -> tuple[list[dict], dict]:
    """Downloads a whole language. 'complete' is true only if the rows add up to the reported total."""
    last = ""
    for layout in LAYOUTS:
        config, split = layout(code)
        try:
            d = rows_page(config, split, 0)
        except RuntimeError as e:
            last = str(e)
            if str(e).startswith("HTTP 4"):
                continue
            raise
        total = int(d.get("num_rows_total", 0))
        rows = [r["row"] for r in d.get("rows", [])]
        offset = len(rows)
        while rows and offset < total:
            batch = [r["row"] for r in rows_page(config, split, offset).get("rows", [])]
            if not batch:
                break   # empty page before the total: marked incomplete below
            rows.extend(batch)
            offset += len(batch)
        complete = total > 0 and len(rows) == total
        print(f"{code}: {len(rows)} of {total} rows (config={config}, split={split}, complete={complete})")
        return rows, {"config": config, "split": split, "num_rows_total": total,
                      "rows_downloaded": len(rows), "complete": complete}
    raise RuntimeError(f"{code}: no layout accepted; last error: {last}")


def key_of(r: dict) -> str:
    return f"{r.get('link', '')}|{r.get('split', '')}|{r.get('question_number', '')}"


def parts(k: str) -> tuple[str, str, str]:
    link, split, qn = k.rsplit("|", 2)
    return link, split, qn


def item(r: dict) -> dict:
    return {
        "passage": r["flores_passage"], "question": r["question"],
        "answers": [r["mc_answer1"], r["mc_answer2"], r["mc_answer3"], r["mc_answer4"]],
        "correct": LETTERS[int(r["correct_answer_num"]) - 1], "dialect": r.get("dialect", ""),
    }


def list_hash(keys: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(set(keys))).encode("utf-8")).hexdigest()


def index_languages(by_language: dict[str, list[dict]]) -> tuple[dict, set[str]]:
    indexes: dict[str, dict[str, dict]] = {}
    duplicates: set[str] = set()
    for lang, rows in by_language.items():
        idx: dict[str, dict] = {}
        for r in rows:
            k = key_of(r)
            if k in idx:
                duplicates.add(k)
            idx[k] = r
        indexes[lang] = idx
    return indexes, duplicates


def sample(indexes: dict, duplicates: set[str]) -> tuple[list[dict], dict]:
    ref, treat = CONDITIONS
    common = sorted(set(indexes[ref]) & set(indexes[treat]) - duplicates)
    matched = [k for k in common
               if str(indexes[ref][k]["correct_answer_num"]) == str(indexes[treat][k]["correct_answer_num"])]

    first_round = sorted(set(FIRST_ROUND_KEYS))
    first_round_links = {parts(k)[0] for k in first_round}
    # whole passages from round 1 are excluded, not only its questions
    eligible = [k for k in matched if parts(k)[0] not in first_round_links]
    chosen = sorted(random.Random(SEED).sample(eligible, min(N_QUESTIONS, len(eligible))))

    questions = []
    for i, k in enumerate(chosen):
        link, split, qn = parts(k)
        questions.append({"qid": f"r2q{i:03d}", "link": link, "split": split, "question_number": qn,
                          **{c: item(indexes[c][k]) for c in CONDITIONS}})
    meta = {
        "matched_questions": len(common), "same_correct_answer": len(matched),
        "duplicate_keys": len(duplicates), "sampled": len(questions), "seed": SEED,
        "eligible_questions_after_exclusion": len(eligible),
        "sampled_passages": len({parts(k)[0] for k in chosen}),
        "first_round_overlap_questions": len(set(chosen) & set(first_round)),
        "first_round_overlap_passages": len({parts(k)[0] for k in chosen} & first_round_links),
    }
    print(json.dumps(meta))
    return questions, meta


def build_message(it: dict) -> str:
    a = it["answers"]
    return (f"Passage:\n{it['passage']}\n\nQuestion:\n{it['question']}\n\n"
            f"A) {a[0]}\nB) {a[1]}\nC) {a[2]}\nD) {a[3]}\n\nAnswer with one letter.")


def read_letter(text: str) -> str | None:
    """Primary (confirmatory) scoring: valid only with exactly one distinct standalone capital letter A-D.
    Standalone means not adjacent to any Unicode letter, digit or underscore."""
    letters = {m.group(1) for m in STANDALONE_LETTER.finditer(text or "")}
    return letters.pop() if len(letters) == 1 else None


def read_letter_round1(text: str) -> str | None:
    """Round-1 parser (first letter found). Exploratory only."""
    t = (text or "").strip()
    m = R1_AT_START.match(t) or R1_ANYWHERE.search(t)
    return m.group(1) if m else None


# Fixtures for the primary parser: (reply, expected letter or None).
PARSER_FIXTURES = [
    ("B", "B"),
    ("B.", "B"),
    ("(C)", "C"),
    ("Answer: D", "D"),
    ("Cálculo", None),           # Portuguese word starting with C: no option letter
    ("Cálculo: B", "B"),
    ("A or B", None),                 # two options: invalid
    ("", None),
]


def check_parser() -> None:
    """Stops the run before any request if the primary parser fails a fixture."""
    for text, expected in PARSER_FIXTURES:
        got = read_letter(text)
        if got != expected:
            raise SystemExit(f"parser fixture failed: {text!r} -> {got!r}, expected {expected!r}")


# ---------- paired Newcombe interval ----------

def wilson(x: int, n: int, z: float) -> tuple[float, float]:
    p = x / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return centre - half, centre + half


def newcombe_paired(both: int, only_ref: int, only_treat: int, neither: int,
                    confidence: float = CONFIDENCE) -> list[float] | None:
    """Newcombe (1998) method 10 for the paired difference p_treat - p_ref, in percentage points.
    None when there are no pairs."""
    n = both + only_ref + only_treat + neither
    if n == 0:
        return None
    z = statistics.NormalDist().inv_cdf(1 - (1 - confidence) / 2)
    x_treat, x_ref = both + only_treat, both + only_ref
    p_treat, p_ref = x_treat / n, x_ref / n
    l_treat, u_treat = wilson(x_treat, n, z)
    l_ref, u_ref = wilson(x_ref, n, z)
    # phi with the continuity adjustment of method 10
    a, b, c, d = both, only_ref, only_treat, neither   # a: both right, d: both wrong
    den = (a + b) * (c + d) * (a + c) * (b + d)
    num = a * d - b * c
    if den == 0:
        phi = 0.0
    else:
        adj = max(num - n / 2, 0) if num > 0 else num
        phi = adj / math.sqrt(den)
    diff = p_treat - p_ref
    lower = diff - math.sqrt(max((p_treat - l_treat) ** 2 - 2 * phi * (p_treat - l_treat) * (u_ref - p_ref)
                                 + (u_ref - p_ref) ** 2, 0.0))
    upper = diff + math.sqrt(max((u_treat - p_treat) ** 2 - 2 * phi * (u_treat - p_treat) * (p_ref - l_ref)
                                 + (p_ref - l_ref) ** 2, 0.0))
    return [round(100 * lower, 2), round(100 * upper, 2)]


# ---------- model ----------

def call_model(name: str, msg: str) -> dict:
    body = {
        "model": name,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": msg}],
        "max_completion_tokens": MAX_TOKENS,
        **MODEL_SETTINGS[name],
    }
    d = http_json(f"{OPENAI_BASE}/chat/completions", body)
    u = d.get("usage") or {}
    ch = d["choices"][0]
    return {"text": ch["message"].get("content") or "", "finish_reason": ch.get("finish_reason"),
            "input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"),
            "model_reported": d.get("model", "")}


class Runner:
    """All planned jobs of one model. The first job is the settings check; the rest is bulk collection."""

    def __init__(self, name: str, questions: list[dict], run_id: str, experiment_id: str,
                 observations: list[dict], raw_rows: list[dict], lock: threading.Lock) -> None:
        self.name = name
        self.settings = MODEL_SETTINGS[name]
        self.run_id = run_id
        self.experiment_id = experiment_id
        self.observations = observations
        self.raw_rows = raw_rows
        self.lock = lock
        self.raw_file = f"raw_{name}.jsonl"
        self.out = RESULTS / self.raw_file
        self.out.write_text("", encoding="utf-8")   # fresh raw file: no records from an earlier attempt
        self.lines = 0
        self.last_error = ""
        self.jobs = [(q, c) for q in questions for c in CONDITIONS]

    def run_job(self, t: tuple[dict, str], stop: threading.Event, stop_with) -> bool:
        """Runs one job. Returns True if the model answered (with or without a readable letter)."""
        if stop.is_set():
            return False
        q, c = t
        it = q[c]
        rec = {"qid": q["qid"], "model": self.name, "lang": c, "correct": it["correct"]}
        answered = False
        try:
            r = call_model(self.name, build_message(it))
            letter = read_letter(r["text"])
            rec.update({"answer": letter if letter else "invalid", "is_correct": letter == it["correct"],
                        "answer_round1_parser": read_letter_round1(r["text"]),
                        "raw": r["text"], "finish_reason": r["finish_reason"], "input_tokens": r["input_tokens"],
                        "output_tokens": r["output_tokens"], "model_reported": r["model_reported"],
                        "settings": self.settings, "max_completion_tokens": MAX_TOKENS})
            fields = {"response": letter, "status": "ok" if letter else "invalid",
                      "correct": (letter == it["correct"]) if letter else None,
                      "input_tokens": r["input_tokens"], "output_tokens": r["output_tokens"],
                      "settings": self.settings}
            answered = True
        except CapReached:
            stop_with("budget_402")
            return False
        except CallLimit:
            stop_with("call_limit")
            return False
        except Exception as e:  # per-call error: record and continue
            self.last_error = str(e)
            rec.update({"answer": "error", "is_correct": False, "error": str(e)[:300],
                        "input_tokens": None, "output_tokens": None})
            fields = {"response": None, "status": "technical_error", "correct": None,
                      "input_tokens": None, "output_tokens": None, "settings": self.settings}
        with self.lock, self.out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.lines += 1
            self.raw_rows.append(rec)
            self.observations.append(observation(
                experiment_id=self.experiment_id, run_id=self.run_id, item_id=q["qid"],
                group_id=group_of(q["link"]), condition=c, model=self.name, ground_truth=it["correct"],
                raw_ref=f"{self.raw_file}#L{self.lines}", **fields))
        return answered


def collect(questions: list[dict], run_id: str, experiment_id: str,
            observations: list[dict], raw_rows: list[dict]) -> str | None:
    """Settings check for every model first, then bulk collection. Returns None or the stop reason."""
    lock = threading.Lock()
    stop = threading.Event()
    reason: list[str | None] = [None]

    def stop_with(r: str) -> None:
        with lock:
            if reason[0] is None:
                reason[0] = r
        stop.set()

    runners = [Runner(n, questions, run_id, experiment_id, observations, raw_rows, lock) for n in MODELS]
    # check before bulk collection: one answer per model with its registered settings
    for rn in runners:
        if not rn.jobs:
            continue
        if not rn.run_job(rn.jobs[0], stop, stop_with):
            if not stop.is_set():
                stop_with("settings_rejected" if rn.last_error.startswith("HTTP 400") else "settings_check_failed")
            return reason[0]
    for rn in runners:
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            list(ex.map(lambda t, rn=rn: rn.run_job(t, stop, stop_with), rn.jobs[1:]))
        print(f"{rn.name}: {reason[0] or 'complete'} -> {rn.out.name}")
        if stop.is_set():
            break
    return reason[0]


# ---------- operational summary (the official statistics come from the analysis step) ----------

def pct(a: int, n: int) -> float | None:
    return round(100 * a / n, 1) if n else None


def count(obs: list[dict], cond: str, status: str) -> int:
    return sum(1 for o in obs if o["condition"] == cond and o["status"] == status)


def summarize(observations: list[dict], raw_rows: list[dict], meta: dict) -> list[dict]:
    """Descriptive. Plan rule: invalid counts as wrong (pair stays); a technical error drops the pair."""
    ref, treat = CONDITIONS
    out = []
    for name in MODELS:
        obs = [o for o in observations if o["model"] == name]
        by_q: dict[str, dict] = {}
        for o in obs:
            by_q.setdefault(o["item_id"], {})[o["condition"]] = o
        valid = {q: v for q, v in by_q.items() if ref in v and treat in v
                 and v[ref]["status"] != "technical_error" and v[treat]["status"] != "technical_error"}
        both = only_ref = only_treat = neither = 0
        tin = {ref: 0, treat: 0}
        token_pairs = 0
        token_groups: set[str] = set()
        discordant_groups: set[str] = set()
        for q in sorted(valid):
            a, b = valid[q][ref]["correct"] is True, valid[q][treat]["correct"] is True
            t_ref, t_treat = valid[q][ref]["input_tokens"], valid[q][treat]["input_tokens"]
            gid = valid[q][ref]["group_id"]
            if t_ref is not None and t_treat is not None:
                tin[ref] += t_ref
                tin[treat] += t_treat
                token_pairs += 1
                if gid:
                    token_groups.add(gid)
            if a != b and gid:
                discordant_groups.add(gid)
            if a and b:
                both += 1
            elif a:
                only_ref += 1
            elif b:
                only_treat += 1
            else:
                neither += 1
        n = len(valid)
        # exploratory: same pairs scored with the round-1 parser
        r1 = {(r["qid"], r["lang"]): r.get("answer_round1_parser") == r["correct"]
              for r in raw_rows if r["model"] == name and "answer_round1_parser" in r}
        r1_ref = sum(1 for q in valid if r1.get((q, ref)))
        r1_treat = sum(1 for q in valid if r1.get((q, treat)))
        increase = round(100 * (tin[treat] / tin[ref] - 1), 1) if token_pairs and tin[ref] else None
        reported = sorted({r.get("model_reported", "") for r in raw_rows
                           if r["model"] == name and r.get("model_reported")})
        out.append({
            "model": name, "calls": len(obs), "pairs_scored": n,
            f"correct_{ref}": both + only_ref, f"correct_{treat}": both + only_treat,
            f"accuracy_{ref}_pct": pct(both + only_ref, n), f"accuracy_{treat}_pct": pct(both + only_treat, n),
            f"diff_{treat}_minus_{ref}_questions": only_treat - only_ref,
            "both_right": both, f"only_{ref}_right": only_ref, f"only_{treat}_right": only_treat,
            "both_wrong": neither, "discordant_pairs": only_ref + only_treat,
            "discordant_passages": len(discordant_groups),
            f"newcombe_{treat}_minus_{ref}_pp": newcombe_paired(both, only_ref, only_treat, neither),
            "newcombe_confidence": CONFIDENCE,
            f"invalid_{ref}": count(obs, ref, "invalid"), f"invalid_{treat}": count(obs, treat, "invalid"),
            f"technical_error_{ref}": count(obs, ref, "technical_error"),
            f"technical_error_{treat}": count(obs, treat, "technical_error"),
            "exploratory_round1_parser": {
                f"correct_{ref}": r1_ref, f"correct_{treat}": r1_treat,
                f"accuracy_{ref}_pct": pct(r1_ref, n), f"accuracy_{treat}_pct": pct(r1_treat, n),
            },
            "token_pairs": token_pairs, "token_pair_passages": len(token_groups),
            "missing_token_pairs": n - token_pairs,
            f"input_tokens_{ref}": tin[ref], f"input_tokens_{treat}": tin[treat],
            f"mean_input_tokens_{ref}": round(tin[ref] / token_pairs, 1) if token_pairs else None,
            f"mean_input_tokens_{treat}": round(tin[treat] / token_pairs, 1) if token_pairs else None,
            f"input_tokens_{treat}_increase_over_{ref}_pct": increase,
            "output_tokens": sum(o["output_tokens"] for o in obs if o["output_tokens"] is not None),
            "calls_missing_output_tokens": sum(1 for o in obs if o["output_tokens"] is None),
            "settings": MODEL_SETTINGS[name], "model_reported": reported, "max_completion_tokens": MAX_TOKENS,
            "dataset": DATASET, "dialects": LANGUAGES, "seed": meta.get("seed"),
            "questions_sampled": meta.get("sampled"), "sampled_passages": meta.get("sampled_passages"),
            "first_round_overlap_questions": meta.get("first_round_overlap_questions"),
            "first_round_overlap_passages": meta.get("first_round_overlap_passages"),
        })
    return out


def main() -> int:
    check_parser()
    run_id, experiment_id = run_ids()
    RESULTS.mkdir(parents=True, exist_ok=True)
    by_language, layouts = {}, {}
    for c, code in LANGUAGES.items():
        by_language[c], layouts[c] = fetch_language(code)
    dataset_complete = all(x["complete"] for x in layouts.values())

    first_round = sorted(set(FIRST_ROUND_KEYS))
    meta: dict = {
        "seed": SEED, "sampled": 0,
        "first_round_questions": len(first_round),
        "first_round_passages": len({parts(k)[0] for k in first_round}),
        "first_round_keys_sha256": list_hash(first_round),
    }
    observations: list[dict] = []
    raw_rows: list[dict] = []
    questions: list[dict] = []
    reason: str | None = None
    if not dataset_complete:
        reason = "dataset_incomplete"
    else:
        indexes, duplicates = index_languages(by_language)
        # every round-1 key must still resolve, once, in both languages
        resolved = [k for k in first_round
                    if k in indexes[CONDITIONS[0]] and k in indexes[CONDITIONS[1]] and k not in duplicates]
        meta["first_round_keys_resolved"] = len(resolved)
        meta["first_round_keys_unresolved"] = sorted(set(first_round) - set(resolved))
        if len(resolved) != len(first_round):
            reason = "first_round_keys_unresolved"
        else:
            questions, sampled_meta = sample(indexes, duplicates)
            meta.update(sampled_meta)
            write_jsonl(RESULTS / "questions.jsonl", questions)
            if meta["first_round_overlap_questions"] or meta["first_round_overlap_passages"]:
                reason = "first_round_overlap"
            elif len(questions) != N_QUESTIONS:
                reason = "not_enough_eligible_questions"
            else:
                reason = collect(questions, run_id, experiment_id, observations, raw_rows)
    meta["hf_layout"] = layouts
    meta["dataset_complete"] = dataset_complete
    (RESULTS / "sampling.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    complete = reason is None

    manifest = run_manifest(
        experiment_id=experiment_id, run_id=run_id, run_complete=complete, stop_reason=reason,
        items_sampled=len(questions), models=MODELS, conditions=CONDITIONS)
    manifest.update({
        "seed": SEED, "calls_used": CALLS.used, "max_calls": MAX_CALLS, "dataset_complete": dataset_complete,
        "model_settings": MODEL_SETTINGS,
        "first_round_questions": meta.get("first_round_questions"),
        "first_round_passages": meta.get("first_round_passages"),
        "first_round_keys_sha256": meta.get("first_round_keys_sha256"),
        "first_round_keys_resolved": meta.get("first_round_keys_resolved"),
        "first_round_overlap_questions": meta.get("first_round_overlap_questions"),
        "first_round_overlap_passages": meta.get("first_round_overlap_passages"),
    })
    write_contract(observations, manifest)
    summary = summarize(observations, raw_rows, meta)
    for row in summary:
        row["run_complete"] = complete
        row["stop_reason"] = reason
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"complete": complete, "stop_reason": reason, "calls_used": CALLS.used}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
