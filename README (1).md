# MIS-to-Insights

Each month, portfolio companies send an MIS spreadsheet. This turns it into checked metrics, cash runway, a one-page review, questions for the founder and an updated portfolio dashboard, inside your own Claude account.

![Company review](screenshots/03-company-review.png)

- **Install:** [follow the five steps](#quick-start)
- **See the output first:** [sample monthly review (PDF)](samples/NeuroLens_Portfolio_Review_2026-12.pdf), [sample quarterly update (PDF)](samples/NeuroLens_Investor_Update_FY27_Q3.pdf)

## Quick Start

1. **Download the installer.** Open [MIS-to-Insights-Claude-Skill.zip](MIS-to-Insights-Claude-Skill.zip). If GitHub shows a file page instead of downloading, choose **View raw** or the **Download raw file** arrow at the top right. Keep the ZIP zipped. If your browser unzips it, download it again with automatic opening switched off.
2. **Open Plugins.** In Claude on the web, choose **Plugins** in the sidebar, or go to [claude.ai/plugins](https://claude.ai/plugins).
3. **Upload it.** Choose **Add**, then **Upload plugin**, and select the ZIP.
4. **Check it is on.** MIS-to-Insights should appear under **Your plugins** and be switched on.
5. **Start a new chat and paste this:**

```text
I have installed MIS-to-Insights. Use the bundled Artifact template to create my private portfolio dashboard. First offer Explore Demo or Set Up My Own Agent. Use recommended defaults. For the demo, open NeuroLens and show me how to verify a calculation and test next month’s MIS. For my own portfolio, help me add a company, upload an MIS, choose priority metrics and generate my first review. Offer Google Sheets, Drive, Notion and Connected Artifacts only as needed. Tell me what is saved and where.
```

Claude creates your private dashboard and offers **Explore Demo** or **Set Up My Own Agent**.

**Which ZIP?** Only `MIS-to-Insights-Claude-Skill.zip` installs. GitHub's **Code > Download ZIP** gives you the whole repository, which is not an installer.

**No Plugins in your sidebar?** Your account still has the older layout. Use **Customize > Skills > + > + Create skill > Upload a skill**.

**Option missing or upload refused?** Code execution must be on: **Settings > Capabilities > Code execution and file creation** (newer layout: **Create and edit files**). On Team and Enterprise plans an owner controls this, and whether people may upload their own Skills.

Menu names checked against Anthropic's [Use Skills in Claude](https://support.claude.com/en/articles/12512180-use-skills-in-claude) on 23 December 2026.

## Try the Demo

NeuroLens is a fictional company with six months of figures. **Explore Demo** is always at the top right of the dashboard, on the dark bar, so you can come back to it at any time. While you are in it, the bar shows **Demo Mode**, **Return to My Portfolio** and **Reset Demo**. Returning puts you back on the company, month and filters you left. Demo changes stay in the demo.

To look before installing, open [the demo page](demo/MIS-to-Insights_Dashboard.html). GitHub shows its code, so use **Download raw file**, then open the downloaded file in a browser.

Choose **Verify in five minutes**. Each expected result was worked out from the workbook's cells with separate arithmetic.

| Check | Expected |
|---|---|
| December cash burn | 353 − 280 = ₹73 lakh |
| December collections | 52 + 41 − 74 = ₹19 lakh, or 46.3% of revenue |
| Gross margin critical threshold moved from 50 to 45 | December changes from critical to warning |
| Runway, then with the largest customer paying 60 days late | 3.9 months, then 3.6 |
| January test file uploaded twice | Added once, then recognised |
| Sample board note about one customer's payment | Held as unverified, with a request for the customer ledger |

![Verify in five minutes](screenshots/04-verify-in-five-minutes.png)

## Everyday tasks

**Check a number.** Company > All Metrics > choose the metric. It shows the formula, each input by month, and the source cell.

![Trace a calculation](screenshots/05-trace-a-calculation.png)

**Change a threshold.** Company > Targets & Alerts > Configure monitoring. It shows what the rule would have triggered before you save. The old rule keeps its history.

**Upload next month.** + Upload MIS. Check the month, currency and units, then Process. Earlier months stay as issued. A corrected past figure is recorded as a restatement.

**Add your view.** Company > Reviews & History > an issue > Update. Your note, the owner and the due date stay with the issue.

**Connect another Artifact.** Settings > Connected Artifacts. Start with read only. See below for what truly exchanges records.

**Ask Claude.** "Which companies have under six months of runway?" "Prepare me for the NeuroLens meeting." "Process the files waiting in my dashboard."

## What is saved, and where

| Item | Where |
|---|---|
| Companies, figures, reviews, rules, connections | In the dashboard Artifact's own database, private to you. In a browser-only copy, in that browser |
| Reports (Word, Excel, PDF) | Wherever you download them. Claude can file them in Google Drive if you connect it |
| Second copy of everything | Reports > Download full tracker. It opens in Excel and Google Sheets |

**Restore history.** Reviews & History keeps every issued review and its revisions. Archived companies can be restored from Companies > Show archived. To recover a whole portfolio, give the last full tracker to Claude and ask it to rebuild the dashboard.

## Connections

Everything above works without any connection.

| Connection | What it does | Tested for this release |
|---|---|---|
| Another Artifact, direct | Reads or writes approved records when that Artifact has the connection module and allows your dashboard | Between two pages in a browser, not between two live Artifacts. Blocked in Demo Mode |
| Another Artifact, through Claude | You ask Claude in a chat. Labelled Manual sync | Live write and read of one disposable record |
| Any link without the module | Opens it. Labelled Reference only | Yes |
| Google Sheets, Google Drive, Notion | Claude reads or files records when you have connected them | Not tested live. Manual import works |
| Weekly or monthly automatic sync | Not offered | No |

Details: [Connected Artifacts](source/mis-to-insights/references/connected-artifacts.md) and [Sheets, Drive and Notion](source/mis-to-insights/references/connections.md).

**These always need your action:** saving incoming records, sending anything out, test writes, sharing the dashboard. Nothing is ever emailed to a company or an investor.

## Plans

| Part of an existing plan | Optional |
|---|---|
| Uploading a Skill, with code execution on. Anthropic lists Skills for Free, Pro, Max, Ultra, Team and Enterprise; on Team and Enterprise an owner may need to allow it | Google Drive, Google Sheets, Notion |
| Creating a private Artifact. Its database depends on your plan and organisation settings. Without it, work stays in one browser | A second Artifact to exchange records with |

No server, paid API or extra subscription is used. Limits and availability change, so check [Anthropic's help centre](https://support.claude.com).

## Privacy

Your files stay in your Claude account and browser. The scripts make no network calls. The page does not contact other sites. A manager filter is a view, not access control: anyone you share the dashboard with can see every company in it. Keep it private, and never make an Artifact public to connect it.

## Known limits

- Scanned PDFs and old `.xls` files need Claude in a chat. The page itself reads `.xlsx` and `.csv`.
- Collections are estimated from receivables unless the MIS reports them. The review says so.
- Default thresholds are starting points, not advice. Set your own.
- Nothing runs in the background. Reminders and alerts appear when a file is processed.
- Installation has been checked against Anthropic's documentation, not by installing in a second Claude account.
- The dashboard is always light. It has no dark theme.

## In this repository

| Folder | Contents |
|---|---|
| `samples/` | NeuroLens MIS, January test file, calculation workbook, tracker, reports |
| `demo/` | Dashboard page that works offline |
| `docs/` | [Setup](docs/setup.md), [verification results](docs/verification.md), [troubleshooting](docs/troubleshooting.md) |
| `source/` | The same Skill, uncompressed. [Methodology](source/mis-to-insights/references/financial_methodology.md) |
| `CHANGELOG.md` | Version history |

**Licence:** none chosen yet. See [LICENSE-NOTE.md](LICENSE-NOTE.md). All companies and figures here are fictional or synthetic.
