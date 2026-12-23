# Verification results, version 1.4

Checked on 23 December 2026. **Ready to use. Three checks still need a live account or a published repository, listed at the end.**

## Fixed in 1.4: company form dropdowns

**Cause.** Business Model and Investment Stage used a browser suggestion list. It draws an arrow, but depends on a browser popup that does not reliably appear in an embedded page, and it hides options that do not match text already in the field. Investment Stage is now a normal menu, like the others in the form. Business Model is a tick list.

| Requirement | Result |
|---|---|
| Both open when clicked | Passed, by mouse, touch and keyboard |
| All 18 business models and 13 stages visible, scrollable, selectable | Passed. Each option was selected or checked for being covered |
| Not hidden or clipped | Passed at 1366 x 800, 1366 x 520, 820 x 600 and 390 x 700 |
| Several business models, and Other with your own text | Passed |
| Saved, and kept after reopening and after two MIS uploads | Passed |
| Changed and cleared in Edit Company | Passed |
| Existing records unaffected | Passed. Earlier wording stays letter for letter |
| All other dropdowns in both forms | Passed after two fixes: the Team menu opened empty when no managers existed, and Assign failed when the form was opened from the ⋯ menu |

The page ran inside a restricted frame, with a stand-in database, in Chromium. The native menus were checked by selecting each option. Safari and Firefox were not tested.

## Reviewer feedback from 1.3

| Feedback | What changed | What was tested | Remaining limitation |
|---|---|---|---|
| 1. Installation steps | README, START-HERE, setup, troubleshooting and the Skill's own instructions now use **Plugins > Add > Upload plugin**, with the older Customize path as an alternative. They cover GitHub's file preview, which ZIP to use, and permissions | Compared with Anthropic's [Use Skills in Claude](https://support.claude.com/en/articles/12512180-use-skills-in-claude) and [How to create custom Skills](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills). The ZIP holds one folder, `mis-to-insights/`, named like the Skill, with `SKILL.md` inside. The name and description are within the limits. It ran from a clean folder | A documentation and structure check. It has not been installed in a second Claude account |
| 2. Return to the demo | **Explore Demo** is in the header of every page. Demo Mode shows its label, **Return to My Portfolio** and **Reset Demo**, which asks first. Company, month, filters and unsaved work are kept | First launch, demo, exit, re-enter, change a threshold, return, reopen, re-enter. Records and settings were identical before and after. Also: someone who skipped the demo, a slow-loading portfolio, a failed save, and a blocked attempt to reach another Artifact | Tested with a stand-in for the page database, and in an emulator of Claude's page viewer |
| 3. Links | README.md is at the top level of the package. Every link was checked from its own file against the extracted ZIP, with exact capitals and heading anchors | Counts below. The previous package had no broken links when extracted, so earlier 404s probably came from an extra top-level folder or files left out of the upload | The live repository was not accessible, so its rendered links are not checked |
| 4. Palette | Only the seven supplied colours are used, in both views. Critical, Warning and On track have a word, an icon and a chart marker. The automatic dark theme was removed | Every colour and text contrast measured on 16 screens and dialogs. Keyboard focus visible on light and dark areas. No sideways scrolling at 390, 768 and 1024 pixels | White on the supplied green measures 4.36 to 1. Guidelines ask 4.5 for small text. This affects the green buttons only. Every other pair is 8.5 or higher |

## Links

| Result | Count | Detail |
|---|---|---|
| Passed | 37 | 33 inside the repository (files, images, headings, named files) and 4 external links to Anthropic's help centre, opened and read |
| Repaired | 0 | No link was broken in the previous package when extracted. The install links were rewritten, and README.md moved to the top level |
| Unresolved | 0 | |
| Unverified | 3 | `https://claude.ai/plugins` in README.md, START-HERE.md and docs/troubleshooting.md. The address opens Claude, but the page needs a signed-in account |

## Automated checks

| Test | Result | Note |
|---|---|---|
| Calculation engine and workflow | 56 of 56 passed | Synthetic files |
| Dashboard and Claude engine give the same records | 18 of 18 passed | |
| Upload, reporting months, companies and managers in the page | 24 of 24 passed | Stand-in database |
| Company form dropdowns | 14 of 14 passed | Stand-in database |
| Dashboard filters, screens and exports | 21 of 21 passed | |
| First use, demo, setup and connections | 34 of 34 passed | Stand-in database and embedding |
| NeuroLens outputs against version 1.3 | Identical | The calculation files are unchanged |
| Verify in five minutes | 8 of 8 figures match | Expected values worked out separately from the workbook |
| Private data, credentials, private links | None found | Both archives and the files inside them |

## Still to check with a live account or after publishing

1. Install the ZIP in a second Claude account and paste the starting prompt.
2. Open the README on GitHub while signed out and click its links.
3. Test Connection between two live Artifacts. Google Sheets, Drive and Notion are also untested live. Weekly and monthly sync are not offered.

To repeat the automated checks, open `source/mis-to-insights/tests/`. The browser checks need Playwright.
