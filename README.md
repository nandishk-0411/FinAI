Our first session of "Reimagining Finance with Agentic AI" today was a new and very different type of finance class. Professor Arun Gupta began by introducing us to the organization of the course, and having no knowledge of coding, we will be using mornings to review concepts, and afternoons to focus on our own finance project for ISP Expo. It was an incredibly short amount of time to cover so much material and most of what we saw were the slides and only could see most of the topics. Understand fundamentals of LLM operation: tokens, prompt engineering, context window, hallucination, structured output (JSON, external tools). Knowledge of LLM operations, such as answers based on tokens, writing more effective prompts, context windows, hallucination, and structured output (JSON, external tools). We also saw quickly the slides on Git and GitHub, to get an idea of how to keep a version of the file on our own laptops, and how GitHub can be used to share and manage a project online by a team.

Hands on work, which I actually did, was during the tasks for the day. First, we decided our group of four members to work together via the GitHub. In the course, Claude AI gave each pair of two students one Claude Pro subscription, which is why we were divided into pairs to receive and set up our Claude Pro accounts. Then, I made a GitHub account and after that, for the first time, FinAI, a new project repository for the first time ([https://github.com/nandishk-0411/FinAI.git](https://github.com/nandishk-0411/FinAI.git)) was created, and it is ready. In addition, I installed Git on my laptop, as well as all required tools. I installed Git, and then went into the terminal and tried running the four setup check commands sir had us try, but these weren't running correctly on my system. It did make me a bit frustrated when I couldn't get out of the set up phase, but this is something I'll have to figure out before we start building.

In addition to the technical setup, we needed to conduct research on three different concepts of agents for the finance domain to be able to discuss them during the afternoon of the end of Session 2 and finally agree on a project to work on for the rest of the time. The first one is an early-warning check for small businesses loans, for a credit analyst at an NBFC. Currently, warnings are reported in different documents and are not received in time—the time is often delayed by months. This agent would take in all of the data from the fabricated returns and bank statements and come up with and test all of the potential reasons for any red flag. But even if the agent does this work, a human analyst still would have to make the call to call the borrower or change their credit limit.

My 2nd idea is to create a GST input-credit mismatch checker for a CA working at a CA firm for small business clients. It is observed that purchase invoice in books does not match with the corresponding GSTR-2B statement on a monthly basis and matching is done manually resulting in loss of credit in time or rejection of credit. The agent would then be preparing made-up purchase registers and GSTR-2B statements and match each invoice with the purchase register and then sort them out according to the probable causes like late filing of invoice by suppliers, wrong GSTIN, credit note not received, typing error etc., and prepare follow up note for each supplier. The accountant was still going to determine which credit to claim that month, as well as to send out those notes.

My third, is a yearly report reader for one of the equity research analysts at a fund/brokerage. The warning signs are usually spread across the auditor's report, notes to the financial statements and schedule of related parties and can only be recognised after reading several years' reports. The agent would read a set of years of annual company reports for fictional companies for the listed companies to gather auditor qualifications and emphasis-of-matter notes, as well as related party transactions and the disconnect between profit and cash-flow and to check whether each flag was repeated from year to year and to determine which page each flag appeared on. Finally, whether those flags change the rating or investment decision will be up to the discretion of the analyst. I got busy today and didn't do all the terminal work that I wanted to do but I have our repo built, and I have 3 good ideas for tomorrow's group.

# Reimagining Finance with Agentic AI

Ahmedabad University · Independent Study Period, December 2026 · Professor Arun Gupta

Everything you need for the course is here. Each session's folder appears **on the morning of that session**.

| When | Open |
|---|---|
| Before the course | [Course Outline](Course%20Outline.md) |
| Session 1 | [1_CourseKickoff.pptx](Session%2001%20-%20LLMs%20vs%20Agents/1_CourseKickoff.pptx?raw=1) · [2_HowLLMsWork.pptx](Session%2001%20-%20LLMs%20vs%20Agents/2_HowLLMsWork.pptx?raw=1) · [3_AgenticAI.pptx](Session%2001%20-%20LLMs%20vs%20Agents/3_AgenticAI.pptx?raw=1) · [4_Agentic opportunities in finance I.pptx](Session%2001%20-%20LLMs%20vs%20Agents/4_Agentic%20opportunities%20in%20finance%20I.pptx?raw=1) · [5_Git+GitHub.pptx](Session%2001%20-%20LLMs%20vs%20Agents/5_Git+GitHub.pptx?raw=1) · [6_MarkdownFiles.pptx](Session%2001%20-%20LLMs%20vs%20Agents/6_MarkdownFiles.pptx?raw=1) · [Session 01 Afternoon Guide.md](Session%2001%20-%20LLMs%20vs%20Agents/Session%2001%20Afternoon%20Guide.md) · [Reserve Projects.md](Session%2001%20-%20LLMs%20vs%20Agents/Reserve%20Projects.md) |
| Session 2 | [1_Git+GitHub.pptx](Session%2002%20-%20Coding%20Agents,%20Costs%20and%20Project%20Selection/1_Git+GitHub.pptx?raw=1) · [2_MarkdownFiles.pptx](Session%2002%20-%20Coding%20Agents,%20Costs%20and%20Project%20Selection/2_MarkdownFiles.pptx?raw=1) · [3_Agentic opportunities in finance.pptx](Session%2002%20-%20Coding%20Agents,%20Costs%20and%20Project%20Selection/3_Agentic%20opportunities%20in%20finance.pptx?raw=1) · [4_Claude Code.pptx](Session%2002%20-%20Coding%20Agents,%20Costs%20and%20Project%20Selection/4_Claude%20Code.pptx?raw=1) · [5_Researching your idea with AI.pptx](Session%2002%20-%20Coding%20Agents,%20Costs%20and%20Project%20Selection/5_Researching%20your%20idea%20with%20AI.pptx?raw=1) · [6_The free AI stack.pptx](Session%2002%20-%20Coding%20Agents,%20Costs%20and%20Project%20Selection/6_The%20free%20AI%20stack.pptx?raw=1) |

## Get it on your laptop

In the terminal, in your course folder (`cd C:\dev` on Windows, `cd ~/dev` on a Mac):

- **First time:** `gh repo clone ArunGupta1987/isp-2026-student`
- **Every morning after that:** `cd isp-2026-student`, then `git pull`

## Your daily routine

In Claude Code, inside your team's repository. Type each prompt as shown:

1. **Start:** `Pull the latest changes from GitHub.`
2. **New piece of work (from Session 5):** `Create a branch called feature/short-name and switch to it.`
3. **Build:** plan first (press `Shift+Tab` for Plan Mode), read every change before you choose **Yes**, and never let
   Claude Code weaken a test to make it pass.
4. **Check:** `Run the tests and tell me the result.`
5. **Save:** `Commit this with a clear message and push it to GitHub.`
6. **From Session 7:** `Open a pull request into main.` Your teammate reads it and merges it on GitHub.
7. **End of the afternoon:** fill in today's entry in `LOG.md`, then submit today's assignment (below).

Never put a password, an API key or real customer data in your repository: it is public. Keys go only in `.env`.

## Submitting each afternoon's assignment

Due **before 9:30 AM on the next class day** (Session 13: before the Expo). Both teammates turn it in. What to build
and what to write about are in **Today's assignment**, at the end of that session's Afternoon Guide.

1. **Together, without AI**, write a one-page reflection sheet in Google Docs: what you set out to do, what you did,
   what did not work and why, what you learned, what comes next, and who did what. Cover every point in today's
   assignment. Then click **File → Download → PDF Document**.
2. In Claude Code (replace `03` with today's session number):
   `Commit and push all of today's changes, create the tag session-03 and push it, then give me our repository's web address at that tag.`
   **From Session 7**, `main` is protected, so instead: `Put today's changes on a branch, push it and open a pull request into main.`
   When your teammate has merged it: `Switch to main, pull, create the tag session-07, push it, and give me our repository's web address at that tag.`
3. Screenshots, if today's assignment asks for them: Windows `Windows+PrtScn` (saved in **Pictures → Screenshots**);
   Mac `Cmd+Shift+3` (saved on the **Desktop**).
4. In the browser, open `https://classroom.google.com/c/ODk0MDczMzEwOTU4` with your **university** account, click
   **Classwork**, then today's assignment. Use **Add or create → File** for the PDF and screenshots, and **Add or
   create → Link** for the web address. Click **Turn in**. **You should see** "Turned in".

## If you get stuck

| What you see | Try this |
|---|---|
| `git pull` says "not a git repository" | You are in the wrong folder. Type `cd C:\dev\isp-2026-student` (Mac `cd ~/dev/isp-2026-student`) |
| The push is rejected ("fetch first") | In Claude Code: `Pull the latest changes from GitHub, then push my commit.` |
| "Tag already exists" | In Claude Code: `Move the tag session-03 to my latest commit and push it again.` |
| You cannot see the class in Google Classroom | Switch to your university Google account (your picture, top right) |
| Something is not finished by the deadline | Submit what you have and say what is missing in your reflection sheet |
| Still stuck after about 20 minutes | Come to the instructor's office with your laptop and what you tried |
