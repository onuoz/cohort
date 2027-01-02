# Cohort

A web app for running accelerator programs: each program's stages and deadlines, its startups, intake
interviews, results and KPIs, and the proposal, interim and final reports as 한글 (.hwpx) files. A company
directory keeps every startup's profile (business, funding stage and rounds, contacts) and turns it into 한글
booklets and one-page profiles. It also builds even, conflict-free 1:1 business matching schedules
(startup × investor / corporate speed meetings) in a few seconds and runs them on the event floor. It runs on Streamlit.

```
bizmatching/
├── app.py                 # pages, company directory, business matching (lists, board, on-site, Excel export)
├── planner.py             # makes the matching schedule: who meets whom, when and where, as evenly as the event allows
├── hours.py               # reads when somebody can come from words such as "오후만" or "not on day 2"
├── programs.py            # Programs page: stages, startups, intake, KPIs and outcomes, documents
├── sides.py               # side events: details, budget, run of show, guests and check-in, to-dos, invitation
├── company.py             # company fields, profile layout and investment stages
├── docgen.py              # documents from the data (reports, intake, company booklet), Markdown -> .hwpx (한글)
├── finalreport.py         # the government final report: chapters, sections, wording rules and its .hwpx
├── finalview.py           # its screen: settle, write, check, hand in
├── reportcheck.py         # checks, repairs and compares finished reports (.hwpx, PDF)
├── ai.py                  # optional AI drafts (Claude API)
├── people.py              # outreach: people to contact before an event, per program
├── store.py               # team workspace database (events, directory, program documents)
├── ui.py                  # the parts every page is built from: titles, cards, rows, stats, status words
├── i18n.py                # English and Korean text
├── eventmerge.py          # joins two people's changes to one event, so neither is lost
├── board/ summary/ local/ onsite/ pack/ # browser components: matching board, summary, browser backup, on-site page, zip maker
├── static/                # cohort.css (the look), Pretendard font (SIL Open Font License) and the Cohort logo
├── tools/                 # documents from the command line; checks of the on-site rules (Node) and of hours.py
├── requirements.txt
└── .streamlit/config.toml # theme, font, upload limit
```

## Programs

**Programs** is the first page. Every accelerator program has its own structure, so a program starts from a
template and everything in it can be changed.

* **Templates**: global acceleration, exhibition or CES delegation, business matching event, or blank. A template
  fills in the stages (proposal, contract, selection, kick-off, intake, workshops, matching, interim report, demo
  day, final report, settlement and so on) spread over the program dates, each with a checklist, plus default
  KPIs and intake questions. **Create an example program** shows a filled one.
* The page starts with what is **on today** (a matching event with its *On-site screen* button, a side event with its
  *Check-in*), then lists **deadlines in the next two weeks** across all programs and a card per program with its
  progress. **Done** can be taken back with one press. Someone who is here for the first time also sees the order the
  work goes in, on one card; once closed it stays away on all their devices.
* Inside a program:
  * **Overview**: what is due and the next two stages, each with a **Done** button, then name, client, dates, PM,
    team, objective, budget, and the business matching events that belong to the program (their meetings count
    toward the KPIs and reports).
  * **Stages & schedule**: a table of stages with status, dates, owner and notes, a timeline with today marked,
    and a checklist per stage.
  * **Startups**: pick the program's startups from Companies and see intake status, meetings and outcomes for
    each.
  * **Intake interview**: the team records each interview while talking (same questions for every startup,
    editable under **Questions**). **Summarize with AI** turns the notes into a summary and suggests tags,
    stage and a one line intro, which you can apply to Companies. Download one startup or all of them as 한글.
  * **Results & KPIs**: meetings from the linked events (done, no-shows, upcoming, partners), indicators with
    target and actual (counted automatically from meetings, interviews and the outcome log, or typed), and an
    outcome log (follow-up meetings, NDA, MOU, PoC, investment, contract).
  * **Reports**: a proposal, a quote (견적서), an interim report and a final report (결과보고서). Every
    section starts filled from the program data and keeps following it until someone edits that section.
    Each section can be refilled from the data or drafted by AI, then edited freely. **Download 한글 file** gives
    a .hwpx (title band, numbered sections, □ and - bullets, ruled tables, page numbers). It opens in 한글 2014
    or later, and HWPX is now the standard format for Korean public offices, so it can be submitted as it is.
    **Preview pages** shows an approximate layout in the browser.
    * **결과보고서** has the layout, tables and wording of a final report that was really submitted (정부 최종보고서),
      and its screen follows the order one is finished in:
      * **정하기** (settle): the cover, the names and words to keep to one form, the meeting goals, which sections go in and
        what they are called, the attachments in order, and which file decides when a Korean and an English version differ.
        Section numbers, references (「Ⅲ-7. 만족도 조사」) and [별첨 n] follow from here. The attachments the data can fill
        (startups, meetings, guests) download as files of their own.
      * **쓰기** (write): every section is filled from the program; a line with ✎ is for a person. Mentoring, attendance and
        booth numbers are typed once per startup and the tables, totals and KPIs all use them. **기준본과 맞춰 보기** takes the
        same section of the other version and shows which numbers, dates and names differ. Photos go into 2 × 2 tables with
        captions (kept in the browser session only). The .hwpx comes with the contents page already numbered, no row cut at
        a page end, and header rows repeated on long tables.
      * **점검** (check): the finished .hwpx or PDF, up to 100 MB, is read and not kept. It looks for places not written yet, wrong
        page numbers in the contents, tables cut at a page end, totals that do not add up, section and attachment numbers, days
        of the week, ID numbers, highlights and tracked changes, bullets run together, two spellings of one name, particles,
        English left in a Korean report and heavy photos. Contents, cut tables, settled words and photos can be repaired there,
        and nothing else in the file changes. A second file shows what changed since an older version, or what differs from
        the other language, section by section.
      * **묶기** (hand in): the report and its attachments in one zip, made in the browser, with names Windows can read. The
        report itself can be downloaded in **점검** and here as well as in **쓰기**.
      * **간단형** is the short layout: a cover, a letter of submission (제출문 to the office, signed by our company), a table of
        contents (한글 fills the page numbers when it opens the file), then Ⅰ 사업 개요 to Ⅶ 향후 계획 and attachments. Text is
        개조식 and only says what the data says; ※ lines mark what a person has to write.
    * **견적서**: drop the official letter (공문: PDF, .hwp, .hwpx, .docx or pasted text) and the recipient
      (…원장), project, period, budget, reply date and tasks are read from it (no AI: 공문 follow one layout). The
      tasks become items; **Spread the rest of the budget** fills empty prices as a first draft. The download is
      a standard 견적서: supplier box (등록번호, 상호, 대표자 (인), 주소, 업태·종목), 일금 …원정, items with 공급가액,
      부가세 and 합계, and conditions. **Our company** holds the supplier details once for the whole team.
    * **New program** can also start from a 공문: the name, client and dates fill in, and the budget, tasks and
      quote come along.

  * **Side events**: networking parties, dinners and demo nights. Paste a chat message or an email, line by line or as
    one paragraph, and the name, date, time, head count, budget, sponsor and venue fill in (no AI). Each event has a budget (planned, actual and what
    is left), a run of show, to-dos, a guest list (paste rows from a sheet, or add the partners in Companies), a
    check-in screen for phones (the guests come first, with walk-ins), and an invitation in English and Korean. **Excel** downloads it all.
    Its to-dos and the event day show under the deadlines on the first page.

Everything is saved as you type. In the team workspace programs are shared (table `bm_docs`); when two people
change the same program at the same moment, both changes are kept unless they touched the same field, in which
case the first one stays and the second person sees a note.

### Making documents outside the app

`tools/cohort_docs.py` makes the same 한글 files from the command line, with the app's own code: `facts` reads a
공문, `quote` writes a 견적서 from it (items can be given as JSON), `report` writes a program's 결과보고서 from one
database export (`sql` prints the query; `--dump` writes the sections to edit and `--sections` puts the edited text
back; `--layout full` is the government final report), `check` and `fix` do what **점검** does (`--against` compares with an
older version or the other language), and `render` turns a .hwpx into page pictures for a look (needs LibreOffice with
H2Orestart).

### AI drafts (optional)

AI drafts use the Claude API. Without a key the app works the same and the AI buttons are hidden. To turn them
on, add this to the secrets (Streamlit Cloud: **⋮ → Settings → Secrets**; locally `.streamlit/secrets.toml`):

```toml
[anthropic]
api_key = "sk-ant-..."
model = "claude-sonnet-5-5"   # optional
```

Only what a section needs is sent (program details, stages, indicators, meeting counts, outcomes, intake notes).
Drafts are written in the usual Korean report style and mark anything they cannot confirm with (확인 필요);
check numbers and names before sending a report. The same key turns on the keyword search in **Outreach** (below),
which sends the keyword or the pasted text. Each web search costs $0.01 on top of the tokens, at most four per click.

## Outreach (연락할 사람)

The people to contact before a program's event, one list per program, apart from the one contact per partner kept in
Companies.

* **Import a sheet** (Excel or CSV with a header row) or **Add a person**. People already on the list are skipped.
* **LinkedIn search** (free): type a keyword and **Open on LinkedIn** shows the newest posts there. Scroll, select all, copy,
  and paste the page: everyone on it is listed with title, company, date and profile link, to tick. People already on the list
  are left out. Links to posts or profiles can be pasted too, which is the way on a phone. The box (`paste/`) keeps the links
  that an ordinary text box drops; `from_page` in people.py reads the text and leaves empty what it does not recognise.
  The app never opens or reads LinkedIn itself, because collecting from a signed-in account breaks its terms and can get
  the account restricted.
* With an AI key there is also a **Search** button that looks the keyword up in public web results (paid, and it misses
  many recent posts).
* The date of a post is read from its link. Posts from more than nine months before the event are marked as old.
* Each person has a message to copy, LinkedIn and email buttons and a status. Nothing is sent by the app.
  A first message names the one startup that fits best and stays within LinkedIn's 300 characters.
* **Send one by one** (`/people?send=1`, made for a phone) shows one person at a time: one press copies the message and
  opens their LinkedIn, one more marks them as contacted. A message over 300 characters goes as an InMail, so a subject is offered too; someone
  with a second text of their own (`short`) can be written to either way; that text, the note of an invitation, opens first. People with a `first` number come first, in that order.
  The sender gives their name once per device; it goes into the introduction and the sign-off. When the messages are
  written for several senders ("I'm … at"), each picks their name and sees only their part. The list shows who sent to whom.
  **내 공통 문구 고치기** lets a sender write the opening, introduction, request and closing of an InMail once for
  everyone they have left; the greeting and the startup stay as written. It is kept per sender (`words <name>` in the
  people document) and put in when the message is shown, so the messages themselves, the other sender's and those
  already sent do not change. A part rewritten for one person stays.
* **Save as partner** copies someone into Companies. **Event** holds the event's name and days for the messages.

## Look and feel

Every page follows the same few rules, so nothing looks added on later:

* A light grey page (`#F5F5F7`) with white cards. Cards have no border; rows inside them are split by a hairline.
* One calm blue (`#2B65D9`) marks what can be pressed or what matters now. One filled button per view at most; the
  others are grey, and small actions are blue text. Icons only where a word would not fit.
* Text is near black, everything secondary is smaller and grey. A status is a coloured dot with its word: grey for
  planned, blue for now, green for done, orange for soon, red for late or no-show.
* What is rarely needed waits behind **⋯** or a fold instead of standing in the page.
* While someone only looks, what needs the edit mode is not shown.

Where it lives: `ui.py` has the parts (title, card, list row, stats, status word), `static/cohort.css` their look and
the look of the widgets, `.streamlit/config.toml` the theme and the colours of tables and charts. A page uses these and
brings no styles of its own. A container's key picks its look (`card_…`, `list_…`, `ed_…` for edit mode only). The style
sheet follows the page structure of the Streamlit version pinned in `requirements.txt`: look over the pages after
changing that version. The board and the summary run in frames of their own and repeat the same colours at the top of
their files. 한글 reports use the matching navy (`#152C5B`). Text is set in Pretendard, served with the app
(`static/fonts`, SIL Open Font License) so Korean looks the same on every computer.

Speed: the company list and profile rerun on their own, a program draws only its open tab, logos are files the
browser keeps, and nothing greys out while the page updates (a thin line at the top shows anything slower than half
a second).

Settings that are saved never live in a Streamlit box: Streamlit forgets what a box held once its page is left, and a
background refresh can then bring back an older value. `box("name")` in `app.py` ties a box to the event's own value and
writes back only what somebody typed or pressed. Use it for every new event setting.

## Companies and business matching

The other two pages in the top bar.

1. **Companies** is the team's directory: one entry per startup and per partner (investor, corporate, agency).
   * A startup's profile has five parts. **Basics**: Company (EN) and (KR), CEO and CEO (EN), founded, employees,
     location, business registration number, website. **Business**: one-liner, sector tags, about the company,
     products and services, overseas markets, patents and certifications. **Funding**: stage, total raised,
     latest round, revenue, investors, fundraising plan. **Contact and events**: contact person, email, phone,
     presenter, booth, deck link. **Notes**, plus any field you add under **Fields**.
   * **Funding stage** is one of Bootstrapped (미투자), Pre-seed, Seed, Pre-A, Series A, Series B, Series C+,
     Pre-IPO and IPO. However a sheet writes it (`프리시드`, `pre seed`, `시리즈A`, `Series-A`, `엔젤`), it is
     matched to these when imported or typed; anything else (for example `TIPS`) is kept as written.
   * The page shows filters (search in every field, sector, funding stage), the list on the left and the picked
     company's profile on the right. Every field is edited in place and saved as you type.
     **History** lists the programs the startup took part in (intake, meetings, outcomes) and its business
     matching meetings. **Table** shows every field of every company in one sheet for bulk edits.
   * **한글 소개서** on a profile downloads that company on one page (overview table, business, funding,
     contact, programs). **Export → Company booklet** builds one 한글 file from the companies on screen: a summary
     table (sector, stage, CEO), the stage and sector mix, then a profile of each. Contact details are left out
     unless you tick them. A program's **Startups** tab gives the same booklet for its startups, and interim
     and final reports list each startup's stage.
   * Renaming a startup in its profile renames it in every program too, and its intake interview moves with it.
     In the team workspace two people can edit the directory at the same time: their changes are merged field by
     field, and when both changed the same field the first one stays and the second person sees a note.
   * Add your own fields under **Fields** (for example Investment ask or Patent).
   * **Paste or upload** takes cells copied from Google Sheets or Excel, or a CSV/XLSX file, with Korean or
     English headers. Each column is matched to a field automatically and you can change the match. "Add new
     and update existing" matches companies by name, so pasting an updated sheet only fills in what changed.
   * Workbooks with several tabs: the app reads every tab, skips cover or notes tabs, finds the header row even
     when a title sits above it, and loads the tab that fits best (by tab name and column names). A **Tabs to
     import** box lets you pick a different tab, or several tabs with the same columns to combine them. When a
     second tab clearly holds the other list (for example "투자자 리스트"), it is prepared on that side too. The
     participant uploads in Business matching work the same way.
   * **Export → Download Excel** gives both lists as one workbook.
2. **Business matching** is the scheduler below. In an event's participant tables, **From companies**
   adds companies from the directory (English name, tags, presenter or CEO; for partners the contact, type and
   domain rules), and **Refresh details** updates the ones already in the event after you edit the directory.

In the team workspace the directory is shared and saved automatically (table `bm_directory`). In personal
mode the app keeps a copy of everything (programs, interviews, reports, the directory and the event) in your
browser after every change, so a refresh or a closed tab loses nothing. It is per browser: **Data** at the
bottom of every page says where your work is kept, downloads a full backup and restores one, so you can move
work to another computer or keep a copy. Paste imports never drop a column: a header the app does not know
becomes a new field.

## What it does

**Language.** The whole app (programs, setup, results and the drag-and-drop board) is available in English and Korean (한국어). It opens in English, or in the language you used last; switch at the top right of any page. The choice is kept in the link (`?lang=ko`), so you can share a Korean link. In Korean the board, the summary and the on-site screen call a startup by its Korean name when **Companies** has one. The Excel file stays in English so it can go to participants, and Korean column headings (스타트업, 발표자, 분야, 참석일 ...) and inputs such as `불참` or `1일차` are understood when you paste.

**Tab 1. Event & Participants**
- Multi-day events (one row per day, with dates), day start and end, meeting length (default 20 min), optional gap between meetings, lunch break, number of tables, time zone.
- **Sessions** such as `Session A 10:00-12:00; Session B 13:00-15:00; Session C 15:00-17:00`. They group the timeline exactly like the team's sheet.
- **Pitch polishing** that runs alongside the meetings. Each startup gets one polishing slot per selected day, and never has a meeting in that slot. *Coaches* sets how many startups are polished at the same time.
- **First steps** at the top of a new event: startups, partners, schedule, practice, with one button for the step that is next. They disappear once the event has begun.
- Editable tables for startups and hosts. You can also import from CSV or Excel, and download a template.
- **Availability in people's own words.** A column with entries such as `오후만`, `10시 이후`, `둘째 날 불참`, `1/7 오전`, `14:00~17:00` or `PM only` is read into the days and hours of the table. What can mean two things (`10시`, `추후 확정`) is left under *Blocked times* for a person to decide, and the import says which. Set the event's days first: a date is only understood when the event has it.
- **Paste straight from Google Sheets or Excel.** Copy the cells including your header row and paste them into *Paste startups / hosts*. Your own column names are fine: the app guesses what each column means (`Startup`, `Sector`, `Attending`, `Pitch practice` ...) and you can correct any guess before importing. A host column written like `Raymond - Focus Tech` can be split into contact and organisation. Uploaded CSV / Excel files go through the same check.
- Meeting length in 1-minute steps, and the gap between meetings in minutes plus seconds (e.g. 1 min 10 s).
- **Column names** used on the board and in Excel can be renamed (e.g. Table → Booth). Sessions, pitch polishing and these names wait in one fold under the event, because most events leave them as they are.
- The headings of the Startups and Hosts tables can be renamed with **Rename columns** (e.g. Name → Startup, Domain → Sector). Only the display changes, and pasted sheets with those headings are matched automatically.
- **Save project / Open project** stores everything, including the generated schedule and live statuses, in a single `.json` file. Anyone on the team can open it later.

**Tab 2. Schedule**
- Hard rules, always enforced
  - A startup and a host meet **at most once** across the whole event
  - Nobody is double booked in any slot
  - Concurrent meetings in a slot never exceed the number of tables
  - Attendance days, available windows, cutoffs, blocked times and max meetings per participant are respected
  - A host never meets a startup from one of its **Excluded Domains**, and only those of its **Only Domains** if it has any
  - A startup in pitch polishing has no meeting in that slot
- What it aims for, in this order: every seat used and nobody without a meeting, the same number of meetings for every startup (and a chosen share more for priority startups) and for every partner, then the partners' preferred domains.
- The result says how many meetings each startup and each partner has, how many seats are free and who has no meeting and why.
- **Make again**, two ways: *Keep as much as possible* changes only what has to change, for example for a company that joins or cannot come; *Start over* makes a new one. Meetings that have begun, carry a mark or are pinned stay either way. **Who has to be told** lists the companies whose times or partners are new, and **Back to the schedule before** undoes it with its marks.
- **More settings**: a partner's meetings in a row (default), in a row right from its first minute, or with gaps allowed; and how many more meetings a priority startup gets.
- When the settings or the lists are changed after a schedule was made, the schedule stays on screen as it was made, with a note, until it is made again. What the last new schedule changed, and the way back to the one before, stay at hand while the app is open.

**Tab 3. Results & Live Board**
- **Drag-and-drop board.** Drag any meeting to another table or time. It snaps onto the cell under the pointer, and a preview tells you what will happen before you let go:
  - **Green**: it fits.
  - **Amber**: meetings in the way (same table, same startup or same host at that time) get pushed to the nearest free time where both sides are available. If one cannot fit anywhere, it goes to *Unplaced*.
  - **Red**: a clash, for example the startup or host is not available then. You can still drop it, and it stays marked with a red `!` until it is fixed.
- Pitch polishing slots can be dragged the same way. A startup's meeting at the new polishing time gets pushed away.
- Drop a meeting on **Unplaced** to take it out of the schedule, then drag it back later. Click a meeting to set its status, pin it or unschedule it. Ctrl+Z or **Undo** reverts a change.
- On a phone a swipe scrolls the board, a tap opens a meeting's menu, and holding a meeting for a moment picks it up to drag it.
- **Pitching practice** table under the board: Time, Startup, Presenter, Round (1st/2nd), Status and Focus / Mentor Note for each polishing session. It is the same data as the board. Dragging a polishing slot on the board changes its time here, and a status or note set here shows on the board.
- **Pin** a meeting from its menu to lock it: a pinned meeting cannot be dragged or pushed by other moves, and it always stays where it is when you generate again. ★ marks a priority startup.
- NOT HERE / ONLY notes stay hidden until you press **Show attendance notes**. In the Excel file they sit in a folded row group, opened with the `+` in the left margin.
- A timeline for each day in the team's sheet layout: Session, Time Slot, Table 1 / Status 1 … Table N / Status N, **Polishing Schedule** and **Waiting List** (startups that are neither in a meeting nor in polishing, or `None (All in Sessions)`). The live board in the app also shows resting hosts.
- Each host (organisation) keeps one colour everywhere, so you can follow a host across tables and sessions. Pitch polishing is shown in neutral grey, so it never looks like a partner. A meeting shows the organisation; the contact's name shows when you point at it or open its menu.
- `NOT HERE` and `ONLY 27 NOV` style notes at the top are generated from the Days column.
- Status chips: `Scheduled`, `Ongoing`, `Done`, `No-Show`. On the event day, statuses follow the clock automatically and the current slot is marked NOW.
- The live status board lets you override any meeting, for example to mark a No-Show. A manual status always wins over the clock.
- An independent verifier re-checks every hard rule on the final schedule and shows the result.
- Startup summary (name, total meetings, partners matched on each day) and host summary.
- **The board is the page**: it is as tall as the day's schedule, so you scroll the page and the header row follows you. **Full screen** in the board toolbar puts the board over the whole browser window for the event day (Esc to leave).
- **Find and highlight** on the live board: type or pick a startup or partner and everything else fades, with a line showing their meeting count, polishing time and next meeting. Clicking a waiting startup or a free partner tag does the same.
- **Cancellations (who steps in)**: mark a meeting No-Show, or pick "Find who steps in" in its menu, and a panel lists who can take the empty seat right now. If the startup cancelled, it lists startups that are free at that time and have never met that partner (or have a later meeting with them today that can be pulled forward), best fit first. If the partner cancelled, it lists free partners the startup has not met. One click puts them in; the cancelled meeting goes to Unplaced as a no-show so you can rebook it. A no-show chip says how many can step in.
- **Waiting list** only shows startups who have not met at least one partner present in that time slot; the small number on each tag is how many of those partners they have not met (hover to see who).
- **Partner card**: click a free partner's name tag (or "Recommend startups" in a meeting's menu, or search a partner) to see how many startups they have met and how many are left, plus a ranked list of startups they have not met yet. Ranking puts preferred domain matches, ★ priority startups and startups with fewer meetings first, and only lists startups that pass the partner's Only and Excluded rules. Each row has an **Add** button with the earliest time today when both are free and a table is open (next to the partner's other meetings when possible); one click adds the meeting.
- **Free partners** column on the live board: partners who are available but not meeting in that slot appear as name tags. Drag one onto an empty table and pick a startup from the list (only startups that are free, have not met that partner yet and are not in an excluded domain are offered), or drop it straight onto a startup in the waiting list.
- **Summary tab**: a live dashboard for the event day. Totals with a completion bar (done, ongoing, upcoming, no-show, pitch practice), a "Now" strip listing which table is meeting right now and when the next round starts, and one row per startup (or per partner) with a progress bar and every meeting as a chip coloured by status. Upcoming and ongoing meetings come first and finished ones move to the end, and by default rows are sorted so whoever is up next is on top. Search, filter (priority, has a no-show, in a meeting now, part days) and sort. Click any chip to mark it done or a no-show; the board and Excel follow.
- **Download Excel**. Sheets: `Matching Schedule`, `Pitching Practice Schedule`, `Startup Summary`, `Host Summary`, `All Meetings`. The POLISHING SCHEDULE column of the main sheet is a formula that reads the Pitching Practice sheet, so changing a startup there in Excel or Google Sheets updates the main schedule too. Every meeting has a Status dropdown, and its colour changes with the status (conditional formatting). Each meeting cell reads `Startup` with `(Contact - Organisation)` below it, filled with the host's colour, and a No-Show greys it out and strikes it through. Upload the file to Google Drive and open it with Google Sheets: the dropdowns and colours keep working there, so the sheet can be the live board on the day. The sheet prints landscape, fitted to page width.

**On-site page** (**On site**, `/onsite`, built for a phone)
- The round that is on, with all its tables on one phone screen: clock, minutes left, and what needs somebody (an empty table, a no-show). *Done* and *No-show* are one press each; a round that has not begun only offers *No-show*. After *Done*, one press records an outcome (NDA, MOU, PoC and so on) in the linked program.
- **No-show**: it asks who is missing, then lists who can step in now, best first and with the reason. When nobody new is free, two meetings trade their times. *Put in* changes the shared schedule and *Undo* takes everything of that step back.
- **One search** for companies and people. It also understands `메디키 안 옴` or `하늘푸드 오늘 더 못 와요` and offers the step. A company's page has its day, where it is now, its contacts, its schedule as text or as a calendar file (with a reminder 10 minutes before each meeting), and *Cannot come any more today* or on a later day: the app shows which meetings go and who takes the seats before anything changes.
- **Who to tell**: every change is kept with the companies it touches until they have been told. Each gets one message, in Korean or English, about all of its changed meetings, to copy or open in mail, text or LinkedIn. Nothing is sent by the app itself.
- Several devices work at the same time. When two changes do not fit together, the later one is taken back as a whole and says why. Without a connection the presses wait on the phone and are saved when it is back.
- **Hall board** (⋯): the running and the next round in large type for a screen in the room. **Practice** runs the same screen on a moving clock without saving anything.
- The rules live in `onsite/rules.js`, apart from the drawing; `node tools/check_onsite.js` tries them on thousands of random events.

**Contact both sides**
- Click a meeting on the live board and choose *Contact both sides*, or press a name on the on-site page. Each side gets its own message with the partner, time and table filled in, which you can edit.
- *Email* opens your own mail app with the message ready. *Open LinkedIn* copies the message and opens the saved profile, or a people search if none is saved. Nothing is sent by the app itself.
- Addresses come from the Companies page, matched by company name: `Email` and an added `LinkedIn` field.

## Participant columns

| Column | Startups | Hosts | Format |
|---|---|---|---|
| Name | ✓ | ✓ | Unique (for hosts, the organisation) |
| Contact | | ✓ | Person attending, shown as `Raymond · Focus Tech` |
| Presenter | ✓ | | Who pitches, e.g. `Jay & Serena`. Shown in the pitching practice schedule |
| Domain | ✓ | | Tags, comma separated. Put the sector and the business model together, e.g. `Fintech, AI, B2C` |
| Type | | ✓ | Investor, Corporate, Agency, Mentor, Other |
| Days | ✓ | ✓ | Blank or `All` = every day. Otherwise `Day 2`, `1,2`, or your day label. `Not here` (or `None`, `Absent`) = not attending, listed under NOT HERE |
| Available From | ✓ | ✓ | `HH:MM`. Blank = day start |
| Available Until | ✓ | ✓ | `HH:MM` cutoff. No meeting may end after it (e.g. `16:00` means "cannot meet after 16:00") |
| Blocked Times | ✓ | ✓ | Restricted windows, e.g. `Day 1 14:00-15:00; 16:20-16:40`. Without a day, the window applies to every day |
| Priority | ✓ | | TRUE / yes / 1 |
| Pitch Polishing | ✓ | | Ticked by default. Untick to skip polishing for that startup |
| Only Domains (Only Meets) | | ✓ | Hard rule. Meets only startups with one of these tags, e.g. `AI` or `AI, B2C`. Blank = anyone |
| Preferred Domains (Prefers) | | ✓ | Soft wish, e.g. `B2C`. These startups are matched with them first; free time can still go to others |
| Excluded Domains | | ✓ | Hard rule. Never these tags, e.g. `K-Beauty, Hardware` |
| Max Meetings | ✓ | ✓ | Blank = no limit |

Tags match by whole words, so `AI` matches `AI`, `AI/ML` and `Gen AI` but not `Retail`, and `B2C` matches `B2C Commerce`. If a partner's Only Meets tags match no startup, the Schedule tab warns before you make it.

Common header names such as `Startup Name`, `Company`, `Sector`, `Cutoff`, `From`, `Until` and `Excludes` are recognised on import. Excel time cells work too.

## Run it locally

You need Python 3.10 to 3.13.

```bash
cd bizmatching
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Your browser will open at http://localhost:8501. The app starts with a sample event, so you can press **Make the schedule** straight away.

## Deploy free on Streamlit Community Cloud

1. The code lives in **github.com/onuoz/bizmatching** (branch `main`, file `app.py`).
2. Go to **https://share.streamlit.io** and sign in with GitHub.
3. Click **Create app**, choose **Deploy a public app from GitHub**, and select `onuoz/bizmatching`, branch `main` and main file `app.py`. Pick an app URL such as `bizmatching`.
4. Open **Advanced settings** and set **Python version** to 3.12. The default may be older.
5. Click **Deploy**. The first build installs OR-Tools and takes a few minutes. You get a URL like `https://<name>.streamlit.app`.
6. **Keep it inside the team.** In the app, click **Share** at the top right (or open App settings and go to **Sharing**), make the app private and invite your colleagues by email. Viewers sign in to open it. A free account can have one private app.
7. To update the app later, push to `main` and it redeploys automatically.

Notes
- Without a team database (below), participant data only lives in the browser tab while you use the app, so use **Save project** to keep your work.
- Free apps go to sleep after a period of inactivity. The first visit after that takes a short while to wake the app up.
- Light or dark mode: open ⋮ at the top right, then Settings, then Theme.
- Set the time zone in Tab 1. Streamlit Cloud servers run on UTC, and the live statuses use the time zone you choose.

## Team workspace (shared events and login)

With a database connected, everyone on the team opens the same events. Edits save automatically,
the board shows who saved last, and on the event day several people can update statuses on the live board
at once. Each browser checks for other people's changes every 10 seconds.

How saving works
- The setup and schedule of an event are saved as one record with a version number. If two people save at
  the same moment, both changes are kept (`eventmerge.py`); where they touch the same thing the first one stays and
  the second person is told.
- Meeting statuses and polishing notes are saved one by one, so two people marking different meetings never
  overwrite each other.
- **Manage → Delete** hides an event for the whole team.

### 1. Database (Supabase, free)

1. Create a project at **https://supabase.com** (region Singapore). Write down the database password.
2. Click **Connect** at the top of the project, choose the **Session pooler** connection string
   (Streamlit Cloud needs the pooler because it has no IPv6), and replace `[YOUR-PASSWORD]` with your password.
3. That's it. The app creates its two tables (`bm_events`, `bm_event_items`) on first start and turns on
   row level security so they are not readable through Supabase's public API.

Free Supabase projects pause after a week with no use. Open the Supabase dashboard and click **Restore** if
that happens. Any Postgres works, for example Neon.

### 2. Google login (recommended)

1. Open **https://console.cloud.google.com**, create a project, then **APIs & Services → OAuth consent screen**.
   If your company uses Google Workspace, choose **Internal** so only company accounts can sign in.
2. **Credentials → Create credentials → OAuth client ID → Web application**.
   Add the authorised redirect URI `https://cohort-pnp.streamlit.app/oauth2callback`
   (and `http://localhost:8501/oauth2callback` for local testing).
3. Copy the client ID and client secret.

### 3. Paste the secrets into Streamlit Cloud

Open the app on **https://share.streamlit.io**, then **⋮ → Settings → Secrets**, and paste:

```toml
[database]
url = "postgresql://postgres.abcdefgh:YOUR_PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"

[auth]
redirect_uri = "https://cohort-pnp.streamlit.app/oauth2callback"
cookie_secret = "any long random text, e.g. from: python -c 'import secrets; print(secrets.token_hex(32))'"
client_id = "1234-abc.apps.googleusercontent.com"
client_secret = "GOCSPX-..."
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

[access]
allowed_domains = ["yourcompany.com"]     # anyone with an email at these domains may sign in
allowed_emails = ["partner@gmail.com"]    # plus these individual addresses
editors = ["yourcompany.com"]             # optional: these accounts (or whole domains) open in edit mode
passcode = "team-passcode"                 # optional: any other Google account gets in by giving this once
```

Save, and the app restarts with the team workspace. Leave out `[access]` to let any Google account in.

Everyone opens the workspace in view mode, so a stray click changes nothing. The Edit button at the top right
switches to editing and Done switches back. With Google sign-in anyone who got in can press Edit; without it,
`edit_passcode` in `[access]` (if set) is asked first.

Google sign-in is remembered for 30 days in that browser, and the app remembers each person's last page,
program, matching event and language, so opening it again lands back where they left off. A link that points
somewhere else (for example `/matching` or `?program=...`) still wins.

**Quicker start without Google**: leave out `[auth]` and set a shared passcode instead. Each person types the
passcode and their name. This is fine for trying it out, but Google login is safer for real participant data.

```toml
[database]
url = "postgresql://..."

[access]
passcode = "choose-a-passcode"
```

For local runs put the same content in `.streamlit/secrets.toml` (it is git ignored). Never commit secrets.

## Big events

Tested with 33 startups, 48 partners, 10 tables and 4 days of 20 minute rounds (840 meetings, every seat used) and with
thousands of small and odd random events: one to a few seconds, no rule broken. With more than 16 partners every partner
still gets its own pastel colour. On the board, more than 10 tables switches to slimmer cells, the Session and
Time columns stay put while you scroll sideways, and Full screen is the easiest way to see a 30 table board.

## Tuning

What counts how much in a schedule is at the top of `planner.py` (`BASE`, `EVEN_S`, `WISH`, `KEEP` and so on), each with a
line on what it means.
