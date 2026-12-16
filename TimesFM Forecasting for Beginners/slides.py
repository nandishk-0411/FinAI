"""TimesFM for beginners: what comes next? Google's free forecasting model, in four finance settings.
A stand-alone deck, any session (the topic is Session 5's side quest).
Build with: python tools/slides/build_deck.py "Course Materials/TimesFM Forecasting for Beginners"

Every forecast on the slides was really run on 16 December 2026 with TimesFM 2.5 (google/timesfm-2.5-200m-pytorch) on a
laptop without a graphics card. UPI figures: NPCI product statistics. GST figures: gst.gov.in, gross collections. The
borrowers, the cash machine and the share price are made up. Demos.md says what was and was not tested.
"""
SESSION = None                      # not tied to one session: the footer shows only the title
TITLE = "TimesFM: what comes next?"

DESK = "In the Claude app, Code tab, folder forecast (the instructor types)"


def show(n, title, where, prompt, watch, expect, notes, **k):
    return {"kind": "demo", "demo": str(n), "title": title, "where": where, "type": prompt, "watch": watch, "expect": expect,
            "notes": f"Demo {n} in Demos.md. {notes}", **k}


def T(x, y, w, h, text, **k):
    return {"t": "text", "x": x, "y": y, "w": w, "h": h, "text": text, **k}


def B(x, y, w, h, **k):
    return {"t": "box", "x": x, "y": y, "w": w, "h": h, **k}


def P(x, y, w, file):
    return {"t": "pic", "x": x, "y": y, "w": w, "file": file}


def C(x, y, text, **k):
    return {"t": "chip", "x": x, "y": y, "text": text, "font": "sans", **k}


def L(x1, y1, x2, y2, **k):
    return {"t": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "color": "mist", "width": 2, **k}


def box(x, y, w, h, text, fill="white", line="mist", size=17, color="ink", **k):
    """A box with centred text in it."""
    return [B(x, y, w, h, fill=fill, line=line, radius=0.08),
            T(x + 0.08, y, w - 0.16, h, text, size=size, color=color, align="c", anchor="middle", space=3, **k)]


def window(x, y, w, h, title, lines, size=15):
    return [B(x, y, w, h, fill="ink", radius=0.04),
            T(x + 0.25, y + 0.14, w - 0.5, 0.3, title.upper(), size=12, bold=True, color="amber"),
            T(x + 0.25, y + 0.55, w - 0.5, h - 0.65, lines, size=size, font="mono", color="paper", space=3)]


def chart(title, chip, file, caption, notes):
    """A full-width chart from the game, with one line below it."""
    return {"kind": "canvas", "title": title, "thread": None, "notes": notes, "caption": caption,
            "parts": [C(0.6, 0.4, chip, fill="amber", color="ink", size=13, h=0.36), P(0.95, 1.75, 11.4, file)]}


GAP = {"title": "Sales are 88% above the forecast. What do you do?",
       "options": ["Cancel the loan today", "Ask why, and look at the invoices", "Raise the limit: business is booming",
                   "Change the forecast until it fits"]}
VER = {"title": "A forecast in a product you sell. Which model?",
       "options": ["TimesFM 3.0, downloaded: it is newer", "TimesFM 2.5, downloaded: its licence allows it",
                   "Either one, if nobody finds out", "Neither: AI is never allowed"]}

SLIDES = [
    # ------------------------------------------------------------------ opening
    {"kind": "title", "title": "TimesFM: what comes next?",
     "subtitle": "Google's free forecasting model, and what a lender,\na bank branch and a payments company can do with it",
     "notes": "About 45 minutes. Left screen: these slides. Right screen: the game Beat the machine, then the Claude app, Code tab. Every "
              "forecast was really run on 16 December 2026; Demos.md says exactly what was and was not tested. TimesFM stands for Time "
              "Series Foundation Model."},

    {"kind": "compare", "title": "What you will have by the end", "thread": "",
     "left": ("Understand", ["What a forecast is, and why it needs a range", "Why a surprise is a question, not a proof",
                             "When a forecast is no use at all"], "plain"),
     "right_col": ("Do", ["Beat Google's machine, or lose to it", "Spot two strange months in a borrower's sales",
                          "Seal a forecast today, and check it next month"], "good"),
     "notes": "No coding and no statistics. If a student can read a line chart, they can follow everything."},

    # ------------------------------------------------------------------ 1 the idea
    {"kind": "section", "thread": "Concept", "title": "The idea", "minutes": 7, "subtitle": "You have been doing this all your life"},

    {"kind": "canvas", "title": "How many boxes of sweets for next Diwali?",
     "parts": box(0.6, 2.1, 3.55, 1.5, ["Last three Diwalis", "200, 230, 260 boxes"], fill="tint", line="line", size=19) +
              [L(4.25, 2.85, 4.8, 2.85, color="amber_dk", width=3, arrow=True)] +
              box(4.9, 2.1, 3.55, 1.5, ["The shopkeeper", "“About 290.”"], fill="amber", line="amber", size=19) +
              [L(8.55, 2.85, 9.1, 2.85, color="amber_dk", width=3, arrow=True)] +
              box(9.2, 2.1, 3.53, 1.5, ["And a careful one", "“Between 270 and 320.”"], fill="green_tint", line="green", size=19) +
              [T(0.6, 4.1, 12.1, 1.7, ["No formula: the shopkeeper saw a pattern, and carried it forward.",
                                       "That is a forecast. The second answer is better: it admits that it may be wrong.",
                                       "If somebody orders 600 boxes, the shopkeeper stops and asks: who is this?"], size=19, bullets=True,
                 space=9)],
     "caption": "Pattern, range, surprise. These three words are the whole talk.",
     "notes": "Ask for the next number before you show it: 200, 230, 260… Everybody says 290. Then ask how sure they are. The order for 600 "
              "boxes is the borrower whose sales suddenly jump: keep it in mind."},

    {"kind": "compare", "title": "Claude finishes sentences. TimesFM finishes charts",
     "left": ("Claude", ["Has read a huge amount of text", "You give it words; it predicts the next words",
                         "Ask it anything"], "plain"),
     "right_col": ("TimesFM", ["Has seen a huge number of number series", "You give it numbers; it predicts the next numbers",
                               "It does nothing else. It cannot chat"], "good"),
     "caption": "No training needed: give it a series that it has never seen, and it answers at once.",
     "notes": "Both are built in a similar way and trained on very many examples. A series is a list of numbers in order of time: sales each "
              "month, cash each day. TimesFM is small: about 900 MB, and it runs on an ordinary laptop. Google also offers it inside "
              "BigQuery and, through it, in Google Sheets."},

    {"kind": "table", "title": "Every answer has two parts",
     "header": ["", "The shopkeeper", "The weather report", "TimesFM"], "widths": [2.6, 3.0, 3.3, 3.5], "row_h": 0.85, "size": 17,
     "rows": [["The expected number", "About 290 boxes", "31 degrees tomorrow", "One number for each month"],
              ["The range", "270 to 320", "29 to 33 degrees", "Low and high: right about 8 times in 10"]],
     "caption": "8 in 10 means that 2 in 10 fall outside, even when nothing is wrong. Remember that later.",
     "notes": "The range is the important half. A wide range means: I am not sure. Ask: would you rather have a colleague who always sounds "
              "certain, or one who tells you how sure they are?"},

    # ------------------------------------------------------------------ 2 the game
    {"kind": "section", "thread": "Tools", "title": "Beat the machine", "minutes": 15, "subtitle": "Four rounds. You draw first"},

    {"kind": "canvas", "title": "How to play", "thread": None,
     "parts": [C(0.6, 0.4, "Let's play", fill="amber", color="ink", size=13, h=0.36), P(0.6, 1.9, 6.7, "game.png"),
               T(7.7, 1.9, 5.05, 4.1, [("Open beat-the-machine.html in a browser", "amber_dk"),
                                       "1.  Look at the past: the dark line.",
                                       "2.  Draw what comes next in the blue area.",
                                       "3.  Show TimesFM. Its line is orange.",
                                       "4.  Show what really happened.",
                                       ("The score", "amber_dk"), "The average miss, in per cent. Small is good. The lazy guess plays too."],
                 size=19, space=9)],
     "caption": "It works on every laptop, without internet and without installing anything.",
     "notes": "One student comes to the front and draws with the mouse; the room shouts advice. Or share the file, and everybody plays on "
              "their own. The answers of TimesFM were calculated beforehand and stored in the page. The lazy guess is there to keep the "
              "machine honest: if a clever model cannot beat a simple rule, use the simple rule."},

    chart("Round 1: UPI payments in India", "Round 1  ·  draw first", "upi-guess.png",
          "Real figures, million payments a month. The machine was built in 2025: it has never seen this last year.",
          "Data: NPCI, UPI product statistics, April 2021 to November 2026. TimesFM 2.5 was published in September 2025, and we showed it the "
          "figures up to November 2025 only. So it cannot have learned the answers. The blue line is an example of a guess."),

    chart("It had never seen these months", "Round 1  ·  the answer", "upi-reality.png",
          "All twelve months landed inside the orange range. Average miss: 2.0%.",
          "Read out the score. Lazy guess, last year plus the usual growth: 7.4%. Same month last year, without growth: 19.5%. The blue guess in "
          "this picture was also very good, 2.1%: a steady line is easy for people as well. Look at February: it has fewer days, and even "
          "TimesFM missed that dip a little."),

    chart("Round 2: a cotton trader", "Round 2  ·  the answer", "trader.png",
          "December: 47% above the forecast. March: 88% above. Both are the last month of a quarter.",
          "Made-up borrower: Yavatmal Cotton Traders, from the Detective Agent case. Play it live before you show this picture. TimesFM learned "
          "the cotton season by itself from four quiet years. Then come two months that the past does not explain. We come back to "
          "them in the next part. Do not say fraud: say, I have a question."),

    chart("Round 3: a cash machine", "Round 3  ·  the answer", "cash.png",
          "It missed the 1st and the 2nd of December. Why? Those are salary days.",
          "Made-up bank branch, Rs thousand a day. TimesFM found the weekly rhythm (quiet Sundays) and knew that a busy time comes round every "
          "month, but it guessed the wrong days. It sees a list of numbers, never a calendar: months have different lengths. Its average miss "
          "is 9.9%, the lazy guess 12.4%. If you fill this machine by the forecast alone, it runs empty on salary day. So a person adds "
          "what the machine cannot know. A branch would also load the top of the range, not the middle: running out is worse than having "
          "some left over."),

    chart("Round 4: a share price", "Round 4  ·  the answer", "share.png",
          "A nearly flat line, and a range that grows and grows. It is saying: I do not know.",
          "We made this price by tossing a coin 300 times, up or down. Nobody can forecast a coin, and TimesFM does not pretend to: the lazy guess, "
          "today's price, is even a little better (1.2% against 1.4%). Real share prices are not exactly coins, but they are close enough to "
          "ruin many clever people. Never use this, or any tool in this course, to decide what to buy or sell."),

    {"kind": "table", "title": "What the four rounds taught us",
     "header": ["Round", "Average miss", "Lazy guess", "The lesson"], "widths": [3.0, 2.0, 2.0, 5.2], "row_h": 0.72, "size": 17,
     "rows": [["1  UPI payments", "2.0%", "7.4%", "Steady patterns: excellent"],
              ["2  Cotton trader", "9.0%", "10.7%", "A surprise is worth more than the average"],
              ["3  Cash machine", "9.9%", "12.4%", "It knows numbers, not salary days"],
              ["4  Share price", "1.4%", "1.2%", "No pattern: nobody knows"]],
     "caption": "Always ask: does it beat the lazy guess? If not, be lazy.",
     "notes": "You cannot compare the rounds with each other: a share moves about 1% a day, so a 1.4% miss is not good there. Compare across "
              "each row. These are four examples, not a scientific test."},

    # ------------------------------------------------------------------ 3 at work
    {"kind": "section", "thread": "Founder's Corner", "title": "At work in finance", "minutes": 10,
     "subtitle": "The forecast is not the product. The question it raises is"},

    {"kind": "table", "title": "Who needs to know what comes next?",
     "header": ["Who", "They forecast", "So that they can"], "widths": [3.1, 4.3, 4.8], "row_h": 0.55, "size": 17,
     "rows": [["A lender", "A borrower's monthly sales", "Notice trouble before the loan goes bad"],
              ["A bank branch", "Cash taken out each day", "Fill the machine, but not too full"],
              ["A payments company", "Payments each hour", "Have enough computers on a festival day"],
              ["An insurer", "Claims each month", "Keep enough money ready"],
              ["A small shop", "Sales in the festival season", "Order stock, and borrow enough"],
              ["A finance ministry", "Tax collections", "Plan what it can spend"]],
     "caption": "Which one is closest to your team's product?",
     "notes": "Give teams one minute to find their own row, or to add a seventh. A good forecast question has three parts: what number, how "
              "far ahead, and what will somebody do differently because of it?"},

    {"kind": "canvas", "title": "How a lender uses it: four steps",
     "parts": [x for i, (who, head, body, fill) in enumerate((
                   ("TimesFM", "Expect", "What should sales be, if business goes on as usual?", "amber"),
                   ("Code", "Compare", "Outside the range, and more than 20% away?", "green"),
                   ("Claude", "Ask", "What could explain it? Which paper would show it?", "blue"),
                   ("A person", "Decide", "Call the borrower. Look at the invoices.", "ink")))
               for x in ([B(0.6 + i * 3.13, 2.0, 2.74, 3.3, fill="tint"),
                          T(0.85 + i * 3.13, 2.15, 0.8, 0.8, str(i + 1), size=40, font="head", color="amber_dk"),
                          C(1.72 + i * 3.13, 2.32, who, fill=fill, color="ink" if fill in ("amber", "green") else "white", size=14, w=1.4, h=0.42),
                          T(0.85 + i * 3.13, 3.1, 2.35, 0.5, head, size=24, font="head"),
                          T(0.85 + i * 3.13, 3.65, 2.35, 1.6, body, size=18, color="slate")] +
                         ([L(3.38 + i * 3.13, 3.6, 3.7 + i * 3.13, 3.6, color="amber_dk", width=3, arrow=True)] if i < 3 else []))],
     "caption": "Each does what it is good at: numbers, rules, words, judgement.",
     "notes": "The rule in step 2 is ours, and it is plain code: outside the range AND more than 20% away. Why both? Wardha Steel Works, our "
              "healthy borrower, had three months just outside the range, but never more than 10% away. With only the range, we would have "
              "bothered a good customer three times. TimesFM could also be one more tool behind an MCP plug."},

    {"kind": "code", "title": "What the analyst sees",
     "code": "Yavatmal Cotton Traders, sales in Rs lakh\n"
             "\n"
             "   when     expected   range (8 in 10)      real\n"
             "2025-10        133.2    120.5 - 144.7      134.8\n"
             "2025-11        142.5    128.5 - 158.5      145.7\n"
             "2025-12        138.3    127.7 - 151.6      203.1   LOOK INTO THIS (+47%)\n"
             "2026-01        125.6    114.0 - 136.8      111.0\n"
             "2026-02        110.8    103.8 - 119.1      112.4\n"
             "2026-03        103.0     94.7 - 113.0      193.6   LOOK INTO THIS (+88%)",
     "size": 19,
     "notes": "Real output of forecast.py, the last six of twelve months. Ask the room: January is also outside the range, below it. Why no flag? "
              "Because it is only 12% away. And why might January be low, right after a very high December? Goods that came back. That is what "
              "the GST e-invoices said in the Detective Agent case."},

    {"kind": "canvas", "title": "A real surprise, with a boring reason",
     "parts": [B(0.6, 1.95, 5.85, 3.95, fill="tint"), B(6.88, 1.95, 5.85, 3.95, fill="green_tint"),
               C(0.9, 2.15, "The surprise", fill="slate", size=14, h=0.4), C(7.18, 2.15, "The reason", fill="green", color="ink", size=14, h=0.4),
               T(0.9, 2.75, 5.3, 3.0, ["GST collected in November 2025, for the whole of India, in Rs crore:",
                                       ("1,87,968 expected", "amber_dk"), ("1,75,032 real", "ink"),
                                       "Below the range. Is the economy in trouble?"], size=21, space=10),
               T(7.18, 2.75, 5.3, 3.0, ["One part of GST, called cess, was being phased out:", ("13,253 in November 2024", "amber_dk"),
                                        ("4,756 in November 2025", "ink"), "About 8,500 crore less. That is most of the gap."],
                 size=21, space=10)],
     "caption": "The machine cannot read the news. Before you worry, ask what changed.",
     "notes": "Real figures from gst.gov.in: total gross GST revenue, and the cess line in the same file. We showed TimesFM April 2023 to October "
              "2025. In this round the lazy answer, the same month last year, was closer: 2.7% average miss over two months, against 5.5%. "
              "From 2026 the official total no longer includes the cess, so old and new totals must not be put in one line. Always check that "
              "a series still measures the same thing."},

    {"kind": "compare", "title": "One gap, many stories", "thread": "Concept",
     "left": ("Worrying", ["Goods pushed out early, to look bigger", "Invoices without real sales",
                           "One customer who buys everything"], "bad"),
     "right_col": ("Innocent", ["A new shop, or one large honest order", "A festival that moved to another month",
                                "The rules changed, or a typing mistake"], "good"),
     "caption": "The forecast tells you where to look. It never tells you what you will find.",
     "notes": "Let pairs add one story to each side. Then ask which document would settle it: the invoices, the transport records, the bank "
              "statement, a visit."},

    # ------------------------------------------------------------------ 4 run it
    {"kind": "section", "thread": "Claude Code", "title": "Run it yourself", "minutes": 10, "subtitle": "On one laptop, with your own numbers"},

    {"kind": "table", "title": "First, the right version",
     "header": ["", "TimesFM 2.5", "TimesFM 3.0"], "widths": [3.6, 4.3, 4.3], "row_h": 0.68, "size": 17,
     "rows": [["Licence of the download", "Apache 2.0", "Non-commercial"],
              ["For learning in class", "Yes", "Yes, for non-commercial use"],
              ["Inside a product you sell", "Yes", "No. Only through Google's paid cloud"],
              ["We use", "This one", "Not this one"]],
     "caption": "Newest is not always right. Read the licence before you build on it.",
     "notes": "From github.com/google-research/timesfm, ★ 36.4k on 16 December 2026 (the course notes said 35.6k). A trap: the number of the "
              "installation package is not the number of the model. Package 2.0.2 holds only model 2.5. Package 3.0.2 holds both. So we "
              "install 2.0.2, and cannot use the wrong one by accident. Google allows commercial use of 3.0 inside BigQuery."},

    show(1, "Set it up, once", DESK,
         "Make a private Python for this folder, called .venv, and install exactly this into it:\npip install \"timesfm[torch]==2.0.2\"\n"
         "Then run forecast.py with --help and show me the two examples. Install nothing else.",
         ["Before class: about 1.6 GB to download in total", "Click Allow for the install"],
         ["Two example commands", "The model itself is downloaded at the first forecast"],
         "Only the instructor, the evening before: about 760 MB for the programs and 880 MB for the model. Copy the folder rehearsed-copy to "
         "C:\\dev\\forecast first. After that, everything works without internet. No key, no account and no graphics card."),

    show(2, "Which borrower, which months?", DESK,
         "Run forecast.py on borrowers.csv for yavatmal_cotton with --hide 12, and then for wardha_steel the same way. Which borrower should a "
         "credit analyst look into first, and which months? Give me one worrying explanation and two innocent ones, and say which document "
         "would tell them apart. Under 120 words. Do not accuse anybody.",
         ["--hide 12: we hide a year, and test the machine on it", "Who does the sum, and who does the talking?"],
         ["Yavatmal: December and March. Wardha: nothing", "Open result.html to see the chart"],
         "Each run takes about ten seconds, most of it loading the model. The numbers come from TimesFM, the flag from our own line of code, and "
         "the words from Claude."),

    {"kind": "canvas", "title": "Claude writes the note. A person makes the call",
     "parts": window(0.6, 1.95, 12.13, 3.0, "Claude, in our rehearsal (shortened)",
                     ["Look at Yavatmal Cotton first. Sales in December and March were far above",
                      "the usual range. One worrying explanation: invoices to customers who are",
                      "not real or not paying. Two innocent ones: a large one-off order, or a",
                      "late bulk purchase. The bank statement, matched against the invoices,",
                      "tells them apart. This is only a reason to ask questions."], size=19) +
              [T(0.6, 5.15, 12.1, 0.8, "No accusation, one clear next step, and the paper that would settle it.", size=20)],
     "caption": "Wardha Steel Works? “It stayed close to what the model expected all year, so it can wait.”",
     "notes": "Yours will use other words. Ask: is anything in this note a guess? (Both kinds of explanation are. Only the numbers are facts.) "
              "Good notes say which is which."},

    show(3, "Seal the envelope: a forecast nobody can check yet", DESK,
         "Run forecast.py on upi.csv for upi_payments_million with --next 6. The last month in the file is November 2026. Tell me what you "
         "expect for December 2026 and January 2027, with the range, in one sentence each, for a class that has never seen a forecast.",
         ["There is no answer to compare with. Not yet", "Let the room write its own number next to it"],
         ["December 2026: about 26,200 million payments", "The range: 23,500 to 29,800 million"],
         "Write both numbers on paper, seal them in an envelope, and pin it to the wall. NPCI publishes the December figure in the first days of "
         "January: npci.org.in, UPI, product statistics. Open the envelope in class. This is the only honest way to judge a forecaster: "
         "before, not after."),

    {"kind": "cards", "title": "Four habits of a good forecaster", "thread": "Concept",
     "cards": [("Hide a year", "Test it on months that you already know."), ("Play the lazy guess", "If simple wins, use simple."),
               ("Show the range", "Never give one number alone."), ("Add what it cannot know", "Festivals, salary days, new rules.")],
     "caption": "And made-up data only, until you have permission to use real data.",
     "notes": "These four work for every forecasting tool, not only for this one. Give it at least two years of monthly figures if there is a "
              "season in them: it has to see a pattern more than once."},

    # ------------------------------------------------------------------ close
    {"kind": "mcq", **GAP, "notes": "Give ten seconds, then hands up."},
    {"kind": "mcq", **GAP, "reveal": True, "answer": 1,
     "why": "a gap is a question. It may be a trick or an honest large order. The invoices will tell you; the forecast cannot.",
     "notes": "C is the trap: a jump in sales looks like good news. D happens more often in real offices than you would like."},
    {"kind": "mcq", **VER, "notes": "Give ten seconds, then hands up."},
    {"kind": "mcq", **VER, "reveal": True, "answer": 1,
     "why": "2.5 is free for business use as well (Apache 2.0). The 3.0 download is for non-commercial use only.",
     "notes": "3.0 may be used in business through Google's own cloud services, which cost money."},

    {"kind": "table", "title": "If you get stuck", "thread": "",
     "header": ["You see", "Do this"], "widths": [4.7, 7.5], "row_h": 0.56, "size": 15,
     "rows": [["The game page is empty", "Copy beat-the-machine.html again, and open it in Chrome or Edge"],
              ["The installation stops half way", "The network is slow. Run the same message again: it continues"],
              ["“No module named timesfm”", "Say: Use the Python in .venv"],
              ["“Only 14 rows to learn the pattern from”", "It needs at least 24. Give it more of the past"],
              ["A very wide range", "It is not broken. It is not sure, and it tells you so"],
              ["A warning about symlinks or a token", "Ignore it. The forecast still works"],
              ["Anything else", "Raise your hand, and leave the screen as it is"]],
     "notes": "A symlink is a kind of shortcut between files; a token is a password for a website. Neither is needed here."},

    {"kind": "bullets", "title": "On track if you can…", "thread": "",
     "bullets": ["Explain a range with the weather or with sweets", "Say why the machine missed salary day",
                 "Name two innocent reasons for a big gap", "Say which version you may put in a product, and why"],
     "callout": ("Next", "Write your team's forecast question: what number, how far ahead, and who will act on it?"),
     "notes": "Put a date in the calendar for opening the envelope: the first class in January."},
]
