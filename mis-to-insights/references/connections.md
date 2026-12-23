# Connections and manual import

| Step | Connected | By hand |
|---|---|---|
| Read the tracker | Download the workbook from Drive | Attach the file (File > Download > Microsoft Excel) |
| Save the tracker | Upload a new version of the same Drive file, then read back a few rows | In Sheets: File > Import > Upload > Replace spreadsheet |
| Apply only changes | Write rows by ID, then verify | Paste from `Changed_Rows.xlsx`: add new rows at the bottom, replace updated rows by ID, skip formula columns |
| Archive files | Upload into the matching folder, then set `saved_to_drive` to Yes and add the link in Documents | Drag the `Portfolio Intelligence` folder into Drive |
| Bring in work done on the dashboard | Read the page's records, then `pull` | Reports > Download full tracker, then attach it or import it into Sheets |
| Dashboard | Republish with the new snapshot | Settings > Load a dashboard snapshot |
| Notion, optional | One page per company and month, with the revision and a Drive link | Skip |

Before replacing a live Sheet, check whether colleagues edited it since the copy you started from. If so, download the latest, run the review on that, and then replace.

Test each operation separately. Being able to read a file does not mean you can write to it, and access in chat does not mean the dashboard page has it.
