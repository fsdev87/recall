# How to verify the labels (about 2.5 hours each)

Every number in `eval/results/results.md` is only as good as the gold labels, and an AI drafted them. Each
of you checks the personas you did not write, in two spreadsheets, and a script applies your fixes and
regrades everything. No API calls are spent at any point.

| who | personas | main sheet | rows | overlap sheet |
|---|---|---|---|---|
| Mustafa | p1 to p4 | `verify/mustafa.xlsx` | 282 | `verify/overlap_mustafa.xlsx` |
| Aleena | p5 to p8 | `verify/aleena.xlsx` | 256 | `verify/overlap_aleena.xlsx` |

All files are in `eval/datasets/verify/`. Open them in Excel (or LibreOffice).

## Step 1: the blind overlap (about 45 minutes each, do it first)

Fill this **before** opening your main sheet, and don't look at each other's.

1. Open your `overlap_<name>.xlsx`. Each row is one entry or question and one field.
2. Read the text, then choose the `label` from the dropdown. Dates are typed as `YYYY-MM-DD`, or `none`.
   - Entries were recorded at the time shown.
   - Questions are asked on Monday 23 November 2026.
   - Where there are several facts, label the first one in the text.
3. Save, close, and tell the other person you are done.

When both are done, either of you runs:

```powershell
python eval/scripts/kappa.py
```

It prints the agreement and kappa per field, and every disagreement. Talk each one through and agree on the
right answer. If the agreed answer differs from the gold, note it for step 2.

## Step 2: your main sheet (about 1.5 to 2 hours each)

The sheet has tabs for Entries, Questions, Corrections and Screenshots. **Yellow rows were flagged** by
`eval/scripts/audit_labels.py` and come first. A flag is a hint, not a verdict. Some flags show a weakness of
the app rather than a wrong label: for example, "the app's date code reads ... as ...". Check every row anyway.

For each row:

- **Y** in `correct? (Y/N)` if the gold is right.
- **N** if it is wrong. Then write the whole corrected line in `fixed source line`. Use the same format as
  the `source line` column; the format is explained at the top of each file in `eval/generate/`. Write
  `DELETE` to drop the line.
- On an **entry** row (the `## ...` line), N means a fact is **missing** from the entry. Write the missing
  line, or several separated by `;;`, for example `W ali | a new phone cover`.
- Put anything you are unsure about in `note`, with N and no fix. The script lists those for you to discuss.

Save as you go. You can stop and come back.

## Step 3: apply (no API calls)

Run this, or let the daily run do it (`eval/scripts/resume_daily.ps1` runs it whenever a sheet has answers):

```powershell
python eval/scripts/apply_verification.py
```

It:

1. reports your progress;
2. changes each N line in `eval/generate/`;
3. runs `build.py`, which rebuilds the datasets and checks every date against its rule. If it refuses
   (usually a typo in your fixed line), **nothing is changed** and the message says which line;
4. regrades every component from the stored predictions (`rescore.py`), with zero API calls.

A fix is applied only once: `verify/applied.jsonl` remembers it, so running again is safe. To see your
progress without changing anything:

```powershell
python eval/scripts/apply_verification.py --check
```

A fixed label can mean a judged Q&A answer needs a new verdict. The next daily run asks for it (a handful of
requests, on the judge model).

## Remaking the sheets

```powershell
python eval/scripts/make_verify_sheets.py
```

It refuses to overwrite a sheet that already has answers. If you edited `eval/generate/` by hand after making
the sheets, `apply_verification.py` stops on the changed lines. Make new sheets with `--force` and copy your
answers across.
