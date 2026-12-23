# Troubleshooting

| What you see | What to do |
|---|---|
| Claude does not use the Skill | Open **Plugins** ([claude.ai/plugins](https://claude.ai/plugins)), or **Customize > Skills** in the older layout. Check MIS-to-Insights is switched on, then paste the prompt from [START-HERE.md](../START-HERE.md) in a new chat |
| Skill upload is refused | Upload `MIS-to-Insights-Claude-Skill.zip` itself, still zipped, not GitHub's **Code > Download ZIP**. If it is the right file, code execution may be off, or your organisation may not allow people to upload Skills. Ask its owner |
| There is no **Upload plugin** | Accounts on the older layout use **Customize > Skills > + > + Create skill > Upload a skill** |
| GitHub opens a page instead of downloading | Choose **View raw** or the **Download raw file** arrow |
| You cannot find the demo again | **Explore Demo** is at the top right of every page, on the dark bar. An older dashboard gets it when you ask Claude to update the dashboard to the installed version |
| You are in the demo and want your companies | Choose **Return to My Portfolio**. **Reset Demo** never affects them |
| "In this browser only" under the page | The page has no database. Ask Claude to recreate the Artifact with its database and downloads switched on |
| The page asks for a current snapshot | Ask Claude to rebuild the dashboard from your tracker |
| A label was read wrongly | In the upload window, open "Check how each line was read" and correct it. The choice is remembered |
| Wrong units or currency | Correct them in the upload window before processing |
| "Already imported" | The same file was processed before. Nothing changed |
| A metric says "Not enough data" | The MIS lacks an input. Metric details list what is needed |
| A PDF or scan is not read | Choose Hand to Claude, then ask "Process the files waiting in my dashboard" |
| Connection says Reference only | The link opened but that Artifact cannot answer. Ask Claude to read it, or transfer a file |
| Connection says Permission required | Check you can open it yourself. If you own it, ask Claude to add your dashboard's ID, shown by the test, to its allowed list. Do not make it public |
| "May be out of date" on evidence | The last refresh failed, was paused, or is over 45 days old. The MIS review is not affected |
