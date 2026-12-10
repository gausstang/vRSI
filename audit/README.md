# Change audit data

`baseline.json` is the audited starting state of the project and `changes/` holds one record per change since
then. Do not edit these files by hand: `tools/change_audit/change_audit.py` writes them, and `check` finds edits.
How it works and what it proves: [docs/engineering.md](../docs/engineering.md), section 5.

**Names.** On 2026-12-10, before the first publication, the personal name of the reviewer was replaced in every
record by the role ("project owner") at that person's request, and the review hashes were computed again for the
changed text. On the same day the author of every record was replaced by the role ("maintainer") and the review
notes were reworded to name that role, again with the review hashes computed again. Nothing else in the records was
changed. The maintainer is the party that prepared a change; the project owner is the person who owns the
repository and decides on it. A change is never approved by the party that prepared it.
