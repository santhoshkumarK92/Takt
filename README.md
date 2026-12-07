# KERNEL · Plant Intelligence Core
### *Every stroke counted. Every loss explained.*

**KERNEL** (a play on **KERN** LIEBERS + *kernel*, the core that everything runs on) is an AI plant co-pilot for
KERN LIEBERS India. It turns the real shop-floor loss codes into OEE, rupees and **next actions**. It predicts punch
breaks from the plant's own T01 records, coaches setting scrap setup by setup, forecasts customer demand, and lets
three AI agents negotiate tomorrow's plan.

Stack: **React + Vite + TypeScript** · **FastAPI (Python)** · **Neon Postgres** · **Azure OpenAI GPT-4.1** (optional) · **three.js** (3D login).

---

## 1. Quick start (about 10 minutes)

### Prerequisites
- Python 3.10+ and Node.js 18+
- A Neon project (https://console.neon.tech)
- Optional: an Azure OpenAI resource with a `gpt-4.1` deployment

### Step 1: Connect Neon
1. Neon console → your project → **Connect** → copy the connection string
   (it looks like `postgresql://user:pass@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`).
2. In `backend/`, copy `.env.example` to `.env` and paste it as `DATABASE_URL=...`.

### Step 2: Install the backend and load the database
```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python ../database/load_to_neon.py          # creates schema `kernel` and loads all seed data
```
The loader runs `01_schema.sql → 04_seed_sample.sql` in order and prints row counts (`loss_events` should be **6989**).

**Alternatives:** you can use `psql "<your url>" -f database/01_schema.sql` (then 02, 03, 04).
The Neon SQL Editor also works for `01` and `02`. `03_seed_shopfloor.sql` is about 1.2 MB, so use the script or psql for it.

### Step 3: Run the API
```bash
uvicorn app.main:app --reload --port 8000
```
Health check: http://localhost:8000/api/health · API docs: http://localhost:8000/docs

### Step 4: Run the frontend
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173** and sign in. Vite proxies `/api` to `:8000`. There are two ways to sign in:
- **Email + password:** use a demo account such as `planthead@kernel.demo` with the password set in `DEMO_PASSWORD` in `backend/.env`.
  If `DEMO_PASSWORD` is empty, password sign-in is turned off.
- **Quick role buttons:** click a role under *or continue as* for one-click demo access.

To show the official KERN LIEBERS logo on the login page, put `kern-liebers-logo.svg` (or `.png`) in `frontend/public/`.
Until then, a text wordmark is shown.

### Optional: Azure OpenAI GPT-4.1
Fill `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_DEPLOYMENT` in `backend/.env` and restart.
The top bar switches from **Engine mode** to **AI live**. Without a key, every feature still works on KERNEL's
built-in models and templates.

---

## 2. Roles (email + password, or one-click)

| Role | Lands on | Can open | Approves council actions |
|---|---|---|---|
| **Administrator** | Admin | Everything | ✓ |
| **Plant Head** | Command Center | All operate, plan and AI pages | ✓ |
| **Production Supervisor** | Machine OEE | Operate pages, Agent Council, Ask, Speak-to-Log | ✓ |
| **Maintenance Head** | Breakdowns | OEE, losses, breakdowns, tool life, council, Ask, voice | – |
| **Quality Head** | Scrap & Quality | OEE, losses, scrap, council, Ask | – |
| **Planning (PPC)** | Demand Forecast | Forecast, capacity, inventory, council, Ask | – |
| **Stores / Purchase** | Coil Inventory | Forecast, inventory, Ask | – |

Access is enforced **in the API** (signed tokens + per-page role check), not just hidden in the menu.
Admins can change a user's role or disable a user. Every login, question, voice log, approval and setting change is written to `kernel.audit_log`.

---

## 3. Pages & features

| Page | What it does | AI / maths inside |
|---|---|---|
| **Command Center** | AI morning brief + 4 action cards, plant OEE dial, daily trend, **Hidden-Factory Ledger** (losses in ₹), worst machines, cost centers, shift comparison | Time-weighted OEE; lost minutes × SPM × part price × margin; GPT-4.1 brief (optional) |
| **Machine OEE** | Live shop-floor map (tiles by cost center), drill-down drawer with the **time-loss waterfall**, OEE by shift, shift heat-strip, top losses, parts run; furnace availability | A × P × Q; quality pieces converted to minutes using SPM |
| **Loss Analysis** | Pareto with the 80% line, machine × code heatmap, **spike detection**, daily and shift stacks, full code table, uncoded-entry KPI | Mean + 2σ spike detector |
| **Breakdowns** | **Who fails next** ranking, MTBF/MTTR, fault families, **repeat-fault cards with permanent-fix suggestions**, searchable log | Keyword clustering of problem/cause/action text; risk = recency × frequency × downtime |
| **Tool Life Ledger** | Spring gauges that compress as punch life is used, next-shift break risk, reliability curve, regrind recommendation, tool-set regrind ledger | **Weibull wear-out model learned from real T01 punch-break episodes** (no sensors) |
| **Scrap & Quality** | Scrap by type, hotspots, **Setting-Scrap Coach** (learned target per part per machine), **Setup Memory** (best previous setup and how it differs from the worst) | Target = 40th percentile of real setups |
| **Demand Forecast** | "Ask the forecaster" prompt, customer cards with sparklines, actual vs fit vs forecast with a 90% band, model card, forecast vs schedules | **Linear regression on de-seasonalised demand × monthly seasonal index**, back-test MAPE |
| **Capacity What-If** | Sliders for customer uplift, OEE gain and Sunday working; load per machine for 3 months against a 100% line; re-route suggestions | Forecast → machine hours using real SPM and real October OEE |
| **Coil Inventory** | Days of cover, order-by dates against German lead times, projection with safety stock, POs | Day-by-day stock walk with PO receipts |
| **Agent Council** | Maintenance, Quality and Planning agents debate on a round table; the Coordinator resolves conflicts and values the plan; approve/reject each action | Multi-agent negotiation on real tool-risk, scrap and load data; decisions stored in `council_decisions` |
| **Ask KERNEL** | Chat over plant data, **Causal Why-Engine** (why was OEE low, plus what-if), **AI shift handover** | GPT-4.1 text-to-SQL (read-only, SELECT-only, 8 s timeout) or the built-in intent engine |
| **Speak-to-Log** | Operators speak a loss in **Kannada, Hindi, Marathi, Tamil or English**; KERNEL maps it to machine + Kern loss code + minutes and writes it to `loss_events` | Browser speech-to-text + multilingual keyword engine or GPT-4.1 constrained to the real code list |
| **Admin** | Users & roles, permission matrix, editable model assumptions, data health (REAL / SAMPLE per table), audit trail | – |

Keyboard: **Ctrl + K** opens the command palette (jump to any page, or type a question to ask KERNEL).

---

## 4. Data: what is real and what is sample

| Data | Source | Status |
|---|---|---|
| Machine master (276), loss-code master (308), loss transactions (6,989 entries, **1–17 Oct 2026**) | KERN LIEBERS exports | ✅ **Real** |
| Breakdowns (222, Jul–Dec 2026) | `Breakdown.csv` | ✅ **Real** |
| Machine ↔ part map + SPM (2,228 rows) | KERN LIEBERS export | ✅ **Real** (650T Mori and 300T Seyi have no SPM in the map → sample SPM, flagged `SPM*`) |
| Shift timings S1/S2/S3/G1/G2/G4 | Prakash R. | ✅ **Real** |
| Production counts (good / scrap per machine-shift) | Derived: real losses × real SPM | 🟡 **Sample** (counts are confidential) |
| Sales history, customer schedules, coil stock, BOM, POs, part prices | Generated | 🟡 **Sample** (SAP T-codes not accessible) |
| Setup parameters, tool regrind intervals | Generated around real Q03 setting-scrap events | 🟡 **Sample** |

Every sample row has `is_sample = TRUE`, and every sample-driven screen shows a striped **Sample data** badge.

**Cleaning applied to the real files**
- **Loss dates:** the export mixes text `MM/DD/YYYY` rows with Excel-parsed rows where day and month were swapped. Both resolve to **1–17 Oct 2026** (DD/MM confirmed by KERN LIEBERS).
- **Shifts** are derived from each loss timestamp (S3 after midnight belongs to the previous production day).
- **Codes** are normalised (`PL 02` = `PL02`). The same code can mean different things per cost center (e.g. `A06.1`), so lookups use cost center + description.
- **Quality losses are in pieces** (confirmed); all other losses are in minutes.
- **Breakdowns** use the clean `Breakdown.csv`. The xlsx version has shifted columns. Durations over 7 days are flagged as outliers and excluded from MTTR.
- **Sparse machines** (CNC, grinders) log a day's losses in one entry, so those losses are spread across the day's shifts.

To regenerate the seed SQL, put the six KERN LIEBERS files in `database/generator/raw/` and run
`python database/generator/generate_seed.py`. The raw client files are **not** included in this package.

---

## 5. Architecture

```mermaid
flowchart LR
  subgraph Browser
    L[3D login · three.js] --> UI[React + Vite + TS<br/>13 pages, SVG charts]
    MIC[Web Speech API<br/>kn / hi / mr / ta / en] --> UI
  end
  UI -- /api + signed token --> API[FastAPI]
  subgraph Backend
    API --> RBAC[Role check per page]
    API --> CACHE[In-memory analytics cache<br/>pandas, refresh 5 min / on write]
    CACHE --> M1[OEE & loss ledger]
    CACHE --> M2[Weibull tool life]
    CACHE --> M3[Why-Engine]
    CACHE --> M4[Seasonal regression forecast]
    CACHE --> M5[Capacity & inventory]
    CACHE --> M6[Agent Council]
    API --> ASK[Ask KERNEL router]
  end
  ASK -- text-to-SQL, read-only --> NEON[(Neon Postgres<br/>schema kernel)]
  CACHE -- load --> NEON
  API -- narrate / classify --> AOAI[Azure OpenAI GPT-4.1]
```

**Design principle:** deterministic code calculates the numbers and GPT-4.1 only explains them. Prompts forbid
inventing numbers, so every figure on screen is traceable to SQL or Python.

---

## 6. Project structure
```
kernel-plant-intelligence/
├── database/
│   ├── 01_schema.sql            # schema `kernel`: tables + views
│   ├── 02_seed_master.sql       # roles, users, settings, shifts, machines, loss codes, parts, SPM map
│   ├── 03_seed_shopfloor.sql    # REAL loss events + breakdowns
│   ├── 04_seed_sample.sql       # SAMPLE production, setups, tools, sales, schedules, materials, stock, POs
│   ├── load_to_neon.py          # one-command loader
│   └── generator/generate_seed.py
├── backend/
│   ├── app/main.py, config.py, db.py, store.py, auth.py, llm.py
│   ├── app/analytics/  plant · tools · quality · planning · why · council · voice · ask · common
│   ├── app/routers/api.py
│   ├── requirements.txt, .env.example
└── frontend/
    ├── src/App.tsx, main.tsx
    ├── src/components/  Shell · Login3D · charts · ui · Icon
    ├── src/pages/       Command · Oee · Losses · Breakdowns · Tools · Scrap · Forecast · Capacity · Inventory · Council · Ask · Voice · Admin · Login
    └── src/styles/global.css
```

---

## 7. What was tested before delivery, and what was not

**Tested in the build sandbox**
- All 21 API endpoints return 200 through FastAPI's TestClient, fed with exactly the data in the seed files. Role blocking was checked (e.g. Quality → Inventory = 403; Quality cannot approve council actions).
- All 11 Speak-to-Log example phrases (Kannada, Hindi, Marathi, Tamil, English) map to the right machine, code and value.
- The GPT-4.1 code paths were tested with a **mocked** Azure client: the text-to-SQL route, the SQL guard (DROP / UPDATE / multi-statement blocked; LIMIT added), voice classification and fallbacks.
- All four SQL seed files were parsed and loaded (11,000+ rows, column counts and quoting checked) in SQLite.
- The frontend compiles under TypeScript strict mode (React and three.js were stubbed for the check). Every page was server-rendered with React 19 against real API payloads, and screenshots were reviewed.

**Not tested (needs your machine)**
- A live **Neon** connection (no network in the sandbox), and the `npm install` / `vite build` step.
- The **three.js 3D login scene** in a real browser. Its code targets three r169's API but was not rendered here.
- Real **Azure OpenAI** responses, and the browser **Web Speech API** (works in Chrome and Edge).

---

## 8. Troubleshooting
- **"Backend not reachable" on the login page:** start uvicorn on port 8000 and check `DATABASE_URL`.
- **`relation kernel.xxx does not exist`:** run `python database/load_to_neon.py` again.
- **Neon cold start:** the first request after idle can take a few seconds while the compute wakes up.
- **Voice button disabled:** use Chrome or Edge and allow microphone access. Typing the sentence works everywhere.
- **Changed a setting in Neon directly?** Admin → Data health → **Refresh cache**.
