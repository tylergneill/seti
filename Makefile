# SETI: matching the master against the Pandit Project.
#
#   make pandit-copy                # bring in Pāṇḍitya's current cleaned extract
#   make add-muktabodha LOCAL_DATA_PATH=~/muktalib-v2-data   # a basic row for each Muktabodha item not yet in the master (DRY=1 to preview)
#   make check-ids-exist            # the copy is current, and every master ID exists in it as the right kind
#   make match                     # mechanical matcher, open slots only
#   make match SCOPE=all            # mechanical matcher, every row
#   make research-prep LIMIT=50     # cut rows into batches for the LLM pass
#   make research-prep OFFSET=100 LIMIT=100   # rows 101-200 only: one reviewable chunk
#   make research-prep COLLECTION="Muktabodha" LOCAL_DATA_PATH=~/muktalib-v2-data   # e-texts from a local copy
#   make research-prep READ=1 COLLECTION=... LOCAL_DATA_PATH=...   # sub-agents read each row's e-text
#   make research RUN=<run>         # Claude sub-agents research the batches
#   make research RUN=<run> NO_APPLY=1   # ... and stop before applying them
#   make research-apply RUN=<run>   # write their findings into the master
#   make master-date                # date the master in VERSION from its last commit (CI checks this)
#
# Both matchers edit data/seti-master.csv in place and write what they were
# less sure of to reports/. Review the master as a diff.
#
# COLLECTION=<name> limits a command to one collection, by its name in the
# master's Collection column.
#
# LOCAL_DATA_PATH=<dir> points at a local copy of COLLECTION's data, so the
# sub-agents read each e-text from disk; the master keeps its links. It needs
# COLLECTION, because where the files sit differs by collection: see
# scripts/local_texts.py, which knows the layouts it supports.
#
# READ=1 has the sub-agents read every selected row's e-text (top, bottom,
# colophons), not just judge by names, and report further works it contains
# (a base text, a root text carried by its commentary), which research-apply
# adds as new Work ID slots. SCOPE=all READ=1 covers rows whose slots are
# already filled.
#
# SCOPE=open (default) touches only '...' slots. SCOPE=all re-identifies
# every row, '—' (no author) slots included, and may replace IDs already
# there. THRESHOLD (default 0.9) is the confidence at which a finding is
# written rather than noted.

PYTHON ?= python3
SCOPE ?= open
THRESHOLD ?= 0.9
BATCH ?= 10

collection_flag = $(if $(COLLECTION),--collection "$(COLLECTION)")
limit_flag = $(if $(LIMIT),--limit $(LIMIT))
offset_flag = $(if $(OFFSET),--offset $(OFFSET))
run_flag = $(if $(RUN),--run $(RUN))
local_flag = $(if $(LOCAL_DATA_PATH),--local-data "$(LOCAL_DATA_PATH)")
read_flag = $(if $(READ),--read)
dry_flag = $(if $(DRY),--dry-run)
workers_words = $(if $(WORKERS), Keep up to $(WORKERS) sub-agents in flight at a time.)
# By default the research session applies its run when done; NO_APPLY=1 leaves
# that to you (make research-apply RUN=<run> DRY=1, then without DRY).
apply_on = When the run is done, even with failed batches, run make research-apply RUN=$(RUN).
apply_off = Do not apply the run: skip step 5's research_apply.py. When the run is done, tell the user which batches finished or failed, and that they will run make research-apply RUN=$(RUN) themselves.
apply_words = $(if $(NO_APPLY), $(apply_off), $(apply_on))

.PHONY: pandit-copy add-muktabodha check-ids-exist match research-prep research research-apply master-date

master-date:
	$(PYTHON) scripts/master_date.py

add-muktabodha:
	@test -n "$(LOCAL_DATA_PATH)" || (echo "add-muktabodha needs LOCAL_DATA_PATH=<muktalib-v2-data checkout>" && exit 1)
	$(PYTHON) scripts/add_muktabodha.py "$(LOCAL_DATA_PATH)" $(dry_flag)

pandit-copy:
	$(PYTHON) scripts/pandit_copy.py

check-ids-exist:
	$(PYTHON) scripts/check_ids_exist.py

match:
	$(PYTHON) scripts/match.py --scope $(SCOPE) --threshold $(THRESHOLD) $(collection_flag) $(dry_flag)

research-prep:
	@test -z "$(LOCAL_DATA_PATH)" -o -n "$(COLLECTION)" || (echo "LOCAL_DATA_PATH needs COLLECTION=<name>" && exit 1)
	$(PYTHON) scripts/research_prep.py --scope $(SCOPE) --batch-size $(BATCH) $(collection_flag) $(offset_flag) $(limit_flag) $(run_flag) $(local_flag) $(read_flag)

research:
	@test -n "$(RUN)" || (echo "RUN=<run> is required; research-prep prints the name" && exit 1)
	claude "Research the pending batches using subagents, following agents/dispatcher.md, for the run $(RUN). Use a workflow.$(workers_words)$(apply_words)"

research-apply:
	@test -n "$(RUN)" || (echo "RUN=<run> is required" && exit 1)
	$(PYTHON) scripts/research_apply.py --run $(RUN) --threshold $(THRESHOLD) $(dry_flag)

# Grouping the Atlases into titles and persons (grouping-spec.md).
#
#   make group-prep COLLECTION=g RUN=<run>              # shards
#   make group-read COLLECTION=g RUN=<run> WORKERS=10   # pass 1, Claude sub-agents
#   make group-read ... ONLY=p1-title-003               # one shard, as a trial
#   make group-read ... LIMIT=4                         # the first four still pending
#   make group-validate COLLECTION=g RUN=<run> STEP=read
#   make group-consolidate COLLECTION=g RUN=<run> WORKERS=10   # pass 2, all steps
#   make group-eval                                     # GRETIL's registry against SETI
#   make group-keep COLLECTION=g RUN=<run>              # copy what the agents wrote to data/grouping/runs
#   make group-link RUN=<run> WORKERS=10                # pass 3 over all five registries, IDs, outputs
#
# COLLECTION is an Atlas code: g, j, e, w or d.

only_flags = $(foreach b,$(ONLY),--only $(b))
only_words = $(if $(ONLY), Dispatch only these batches: $(ONLY).)
part_words = $(if $(LIMIT), Dispatch only the first $(LIMIT) pending batches, once, and stop there.)
group_args = --run $(RUN) --collection $(COLLECTION)

.PHONY: group-check-args group-prep group-read group-validate group-consolidate group-eval group-keep group-link

group-check-args:
	@test -n "$(RUN)" || (echo "RUN=<run> is required" && exit 1)
	@test -n "$(COLLECTION)" || (echo "COLLECTION=<code> is required" && exit 1)

group-prep: group-check-args
	$(PYTHON) scripts/grouping_prep.py $(group_args)

group-read: group-check-args
	claude "Run the step 'read' of the grouping job for the run $(RUN) and the collection $(COLLECTION) using subagents, following agents/grouping/dispatcher.md. Use a workflow.$(workers_words)$(only_words)$(part_words) When the step is done, even with failed batches, run make group-validate RUN=$(RUN) COLLECTION=$(COLLECTION) STEP=read."

group-validate: group-check-args
	@test -n "$(STEP)" || (echo "STEP=<step> is required" && exit 1)
	$(PYTHON) scripts/grouping_validate.py $(group_args) --step $(STEP)

group-consolidate: group-check-args
	claude "Run pass 2 of the grouping job for the run $(RUN) and the collection $(COLLECTION) using subagents, following agents/grouping/dispatcher.md and its section 'Pass 2 as a whole'. Use a workflow for each fan-out step.$(workers_words) Finish every step even with failed batches."

group-eval:
	$(PYTHON) scripts/grouping_eval.py

group-keep: group-check-args
	$(PYTHON) scripts/grouping_keep.py $(group_args)

group-link:
	@test -n "$(RUN)" || (echo "RUN=<run> is required" && exit 1)
	claude "Run pass 3 of the grouping job for the run $(RUN) using subagents, following agents/grouping/dispatcher.md and its section 'Pass 3 as a whole'. Use a workflow for each fan-out step.$(workers_words) Finish every step even with failed batches."
