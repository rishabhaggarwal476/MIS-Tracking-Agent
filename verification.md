# Verification results, version 1.2

**Release status: ready for use with manual and Claude-mediated connections. Direct Artifact-to-Artifact exchange is untested between live Artifacts.**

Sample-based checks used fictional or synthetic files. Browser checks used stand-ins for the page database and for Claude's embedding, so they are not live connector tests.

| Test | Expected | Actual | Status | Limitation |
|---|---|---|---|---|
| Calculation engine and workflow | 56 checks | 56 passed | Passed | Synthetic files |
| Dashboard and Claude engine agree | Same records from the same files | 18 of 18 cases identical | Passed | |
| Upload and company management in the page | 24 checks | 24 passed | Passed | Stand-in database |
| Dashboard screens and exports | 21 checks | 21 passed | Passed | |
| First use, demo and connections | 27 checks | 27 passed | Passed | Stand-in database and embedding |
| Verify in five minutes | Matches separate arithmetic from the workbook | 8 of 8 figures match | Passed | |
| Change a threshold for a month already reviewed | December becomes a warning; history kept | As expected | Passed | A defect found here was fixed |
| Next month, then the same file again | Added once, then recognised | As expected | Passed | Synthetic January |
| Restated, missing, mis-scaled and other-currency files | Flagged, not guessed | As expected | Passed | |
| Demo kept apart from own records | Nothing written to the portfolio | As expected | Passed | |
| Link that cannot answer | Reference only; nothing private sent | As expected | Passed | Stand-in embedding |
| Missing permission, paused, failed refresh | Clear status and remedy; review continues | As expected | Passed | Stand-in embedding |
| Conflicting record, repeated sync | Shown side by side; no duplicates | As expected | Passed | Stand-in embedding |
| Sending a record | Only after approval, once, never over a person's edit | As expected | Passed | Stand-in embedding |
| Claude writes to and reads from another Artifact | One disposable record written, read back, deleted | As expected | Passed | Live, one sample Artifact |
| Direct exchange between two live Artifacts | Read, then write a test record | | Not tested | Needs a person to open the dashboard and choose Test Connection |
| Dashboard page in Claude's own page viewer, emulated | Opens, saves, reloads | As expected | Passed | Emulator, not another account |
| Skill ZIP extracted to a clean folder | Runs with no link to the original workspace | As expected | Passed | |
| Install in a second Claude account | Skill appears and responds to the prompt | | Not tested | No second account |
| Google Sheets, Drive, Notion | Write and read back | | Not tested | Not connected |
| Weekly or monthly sync | | | Not tested | Not offered in the product |

To repeat the automated checks, open `source/mis-to-insights/tests/`. The browser checks need Playwright.
