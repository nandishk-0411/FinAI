# TimesFM: what comes next? The game and the live demos

**Left projector: the slides** (`Slides.pptx` in this folder, built from `slides.py`). **Right projector: the game in a browser, then the
Claude app, Code tab.**

**Time:** about 45 minutes. **Only 15 minutes?** Play the game, rounds 1 and 2, and show slides 17 to 19. It needs no installation.

**What was rehearsed, and how (16 December 2026, Windows laptop, no graphics card).**

| Part | What was really run |
|---|---|
| The forecasts | All of them, with TimesFM 2.5 on the laptop. The same numbers came out of package 2.0.2 and of package 3.0.2 |
| The game | All four rounds, played with a real mouse in a real browser |
| Claude's answers | A fresh helper Claude got the messages of Demo 2 and Demo 3 word for word. It ran `forecast.py` itself |

**Not tested:** Demo 1 as a message to Claude (the installation itself was run), the Claude app itself, touch screens, and everything on a Mac.
Go through it once yourself before class.

---

## Before class

1. **For the game (1 minute):** copy `rehearsed-copy/beat-the-machine.html` to your desktop. Share the same file with the students. It is one
   file, it works without internet, and it opens with a double-click.
2. **For the live demos (the evening before, about 20 minutes, 1.6 GB to download):** copy the folder `rehearsed-copy` to `C:\dev\forecast`
   (Mac: `dev/forecast` in your home folder), open it in the Claude app, Code tab, and do Demo 1. Then run Demo 2 once: the first
   forecast downloads the model. After that, no internet is needed.
3. Bring an envelope.

**To reset:** in the game, click **Start again**. For the demos there is nothing to reset: `forecast.py` only writes `result.html`.

---

## The game: Beat the machine (15 minutes · everybody · slides 8 to 13)

Open `beat-the-machine.html`. For each round: draw your guess in the blue area, click **Show TimesFM**, then **Show what really happened**.

| Round | Ask first | What to say afterwards |
|---|---|---|
| 1  UPI payments | Will it keep growing at the same speed? | TimesFM missed by 2.0% on average, the lazy guess by 7.4%. Real data, and months that it had never seen |
| 2  A cotton trader | When is the cotton season? | December +47% and March +88%: not a proof, a question |
| 3  A cash machine | Which days are busy, and why? | It missed salary days. It sees numbers, never a calendar |
| 4  A share price | Who is sure? | It was a coin. A flat line and a growing range mean: I do not know |

- **One student draws, the room advises.** Or everybody plays on their own laptop, and you compare the scores.
- **The students may win round 1:** a steady line is easy for people. Let them celebrate. Then ask who could do it for 500 borrowers.
- **Move the mouse over the chart** to read single values, or open **Show the numbers** at the bottom.
- **Fallback:** slides 9 to 13 show every round.

---

## Demo 1: Set it up, once (the evening before · instructor · slide 23)

In the Claude app, Code tab, folder `forecast`.
```text
Make a private Python for this folder, called .venv, and install exactly this into it:
pip install "timesfm[torch]==2.0.2"
Then run forecast.py with --help and show me the two examples. Install nothing else.
```
- **Why exactly 2.0.2?** That package holds only model 2.5, which is free for business use too. Newer packages also hold model 3.0, whose
  download is for non-commercial use only.
- About 760 MB for the programs. The model, 880 MB, comes with the first forecast, from Google's page on huggingface.co. No account needed.

## Demo 2: Which borrower, which months? (3 min · instructor types · slide 24)

```text
Run forecast.py on borrowers.csv for yavatmal_cotton with --hide 12, and then for wardha_steel the same way. Which borrower should a credit analyst look into first, and which months? Give me one worrying explanation and two innocent ones, and say which document would tell them apart. Under 120 words. Do not accuse anybody.
```
- **Before:** two lists of numbers. **After:** two flagged months, and one clear question for the borrower.
- In rehearsal both runs together took 17 seconds. Open `result.html` (double-click) to see the chart of the last run.
- **Point at:** the numbers come from TimesFM, the flag from one line of our own code (outside the range, and more than 20% away), the words
  from Claude, and the decision from a person.
- **Fallback:** slides 18 and 25.

## Demo 3: Seal the envelope (3 min · instructor types · slide 26)

```text
Run forecast.py on upi.csv for upi_payments_million with --next 6. The last month in the file is November 2026. Tell me what you expect for December 2026 and January 2027, with the range, in one sentence each, for a class that has never seen a forecast.
```
- **You should see** December 2026: about 26,200 million payments, between 23,500 and 29,800. January 2027: about 26,500, with a wider range.
- Let the room vote on its own number. Write both on paper, seal the envelope, and pin it to the wall.
- **Open it in January:** npci.org.in → UPI → Product Statistics. The December figure usually appears in the first days of the month.

---

## Good to know

- **Where the real data comes from.** `upi.csv`: NPCI, UPI product statistics, read on their website on 16 December 2026. `gst.csv`: gst.gov.in,
  the file Gross_Net_Tax_collection, line "Total Gross GST Revenue", April 2023 to December 2025.
- **Why the GST file stops in December 2025:** from 2026 the official total no longer includes the cess. Longer lists found elsewhere may mix
  the two.
- **What is made up:** both borrowers, the cash machine and the share price. Yavatmal's yearly sales match the Detective Agent case (1,200, then
  1,416); the split into months was invented for this deck, with the two jumps built in on purpose. Say so if a student asks.
- **What the four rounds do not prove.** They are four examples. On another series TimesFM may do worse than the lazy guess, as it did with GST.
- **The numbers stay on the laptop** when you use `forecast.py`. But what Claude reads is sent to Claude, as in every session: made-up data only.
- **Want to change the game?** Edit the list in `make_game.py` and run it with the Python in `.venv`.
- **Stars on 16 December 2026:** google-research/timesfm 36.4k. Google says that this open version is not an officially supported product.
- **Never for buying or selling shares.** Round 4 is there to show why.
