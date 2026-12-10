## What and why

## How it was tested

- [ ] `python -m pytest -q`
- [ ] `ruff check src tests scripts tools examples packages` and `mypy`
- [ ] `(cd npm && npm test)` if the format, store or bitsets changed
- [ ] conformance suite regenerated with no diff, or the change is intended and documented
- [ ] docs (EN + zh-CN) and `CHANGELOG.md` updated

## Checklist

- [ ] No network code, no telemetry, no new core dependency
- [ ] No stores, keys or payloads committed
