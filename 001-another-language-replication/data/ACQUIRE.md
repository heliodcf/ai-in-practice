# How to get the data

This folder does not redistribute the dataset. To rerun the experiment, the dataset has to be downloaded from its source. The items are selected by `run.py`, as described at the end of this file.

- Dataset: facebook/belebele
- Version: datasets-server rows, configs eng_Latn and por_Latn, split test (fallback: config default, split per language)
- URL: https://huggingface.co/datasets/facebook/belebele
- Configs: not recorded in the run manifest
- Split: not recorded in the run manifest
- Sampling: random
- Seed: 20261204
- Items: 200 items. The ids below are the `item_id` values of `results/observations.csv`, one per line, in the order used by the experiment.

Dataset, version, URL, sampling and seed are the values declared in the approved plan. Configs and split are the values that the collection recorded in `results/run_manifest.json`.

These ids (`r2q000` to `r2q199`) are sequence labels that `run.py` assigns to the items it draws. They are not dataset identifiers and do not locate the items in the dataset.

```text
r2q000
r2q001
r2q002
r2q003
r2q004
r2q005
r2q006
r2q007
r2q008
r2q009
r2q010
r2q011
r2q012
r2q013
r2q014
r2q015
r2q016
r2q017
r2q018
r2q019
r2q020
r2q021
r2q022
r2q023
r2q024
r2q025
r2q026
r2q027
r2q028
r2q029
r2q030
r2q031
r2q032
r2q033
r2q034
r2q035
r2q036
r2q037
r2q038
r2q039
r2q040
r2q041
r2q042
r2q043
r2q044
r2q045
r2q046
r2q047
r2q048
r2q049
r2q050
r2q051
r2q052
r2q053
r2q054
r2q055
r2q056
r2q057
r2q058
r2q059
r2q060
r2q061
r2q062
r2q063
r2q064
r2q065
r2q066
r2q067
r2q068
r2q069
r2q070
r2q071
r2q072
r2q073
r2q074
r2q075
r2q076
r2q077
r2q078
r2q079
r2q080
r2q081
r2q082
r2q083
r2q084
r2q085
r2q086
r2q087
r2q088
r2q089
r2q090
r2q091
r2q092
r2q093
r2q094
r2q095
r2q096
r2q097
r2q098
r2q099
r2q100
r2q101
r2q102
r2q103
r2q104
r2q105
r2q106
r2q107
r2q108
r2q109
r2q110
r2q111
r2q112
r2q113
r2q114
r2q115
r2q116
r2q117
r2q118
r2q119
r2q120
r2q121
r2q122
r2q123
r2q124
r2q125
r2q126
r2q127
r2q128
r2q129
r2q130
r2q131
r2q132
r2q133
r2q134
r2q135
r2q136
r2q137
r2q138
r2q139
r2q140
r2q141
r2q142
r2q143
r2q144
r2q145
r2q146
r2q147
r2q148
r2q149
r2q150
r2q151
r2q152
r2q153
r2q154
r2q155
r2q156
r2q157
r2q158
r2q159
r2q160
r2q161
r2q162
r2q163
r2q164
r2q165
r2q166
r2q167
r2q168
r2q169
r2q170
r2q171
r2q172
r2q173
r2q174
r2q175
r2q176
r2q177
r2q178
r2q179
r2q180
r2q181
r2q182
r2q183
r2q184
r2q185
r2q186
r2q187
r2q188
r2q189
r2q190
r2q191
r2q192
r2q193
r2q194
r2q195
r2q196
r2q197
r2q198
r2q199
```

## How to reproduce the selection

The selection is made by `run.py`, not from the list above:

1. `run.py` downloads the dataset from the source above.
2. It draws the items with the sampling of the approved plan (method: random; seed: 20261204). Any list of items to leave out is embedded in `run.py` itself.
3. It labels the drawn items and writes the results. `results/run_manifest.json` records the seed and the counts of the original run, so a new run can be compared with it.

Running the collection also queries the models: it needs your own API credentials and has a cost. Start it with `collect.py`, not with `run.py` (`python -I collect.py`): `collect.py` checks that `run.py` has the recorded SHA-256, runs it unchanged and refuses any redirect of a request that may carry your key. `run.py` is published as it was recorded: what its own comments say about where the API key is sent holds only when the collection is started from `collect.py`. See `README.md` at the top of this experiment folder.
