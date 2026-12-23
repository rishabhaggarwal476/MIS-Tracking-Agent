# MIS-to-Insights skill folder

`SKILL.md` tells Claude how to run it. Users do not need to open anything here.

- `scripts/` calculation engine and workflow, started through `run.py`
- `config/` metric formulas, sector KPIs, default thresholds and scenario assumptions, editable without code
- `templates/` Word styles, blank tracker and formula-only calculator
- `assets/` the dashboard page, its calculation engine (`engine.js`), MIS workflow (`workflow.js`), Artifact connection module (`connect.js`), a sample Artifact to connect, and the NeuroLens demo (`demo.json`). `engine.js` and `workflow.js` mirror the Python scripts, so change both together and run the parity tests
- `references/` methodology, writing rules, connections
- `tests/` sample files and automated checks. The browser checks need Playwright

Contains only fictional demonstration and synthetic test data.
