# Pre-registrations

One line per approved experiment plan, added when the plan was approved and before the data collection that used
it: the UTC date of the approval and the SHA-256 of the plan file (`experiment-plan.json`). No topic is written
here, so a plan can be anchored before its experiment is announced. The commit that adds a line is the public proof
of its date; the folder README cites it.

To check a folder: `sha256sum NNN-slug/experiment-plan.json` must match a line below, and that line must come from a
commit older than the first commit of the folder.

What a line proves: that this plan existed, with these bytes, on that date. What it does not prove: that no model
had answered before the plan was approved, or that the study is confirmatory. Each folder records its earlier
collection attempts and the number of model answers each one received in `preregistration.json`. A folder of a
study that ran under earlier rules also publishes there its current methodological assessment, next to the labels
recorded when the study ran, and its README opens with that assessment. A study whose plan was never anchored here
says "registered internally" in its README.

