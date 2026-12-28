# LexiCore

Research, document analysis, case intelligence, drafting and case management for Indian law firms. Each answer links to the page it came from. When the library holds too little on a question, LexiCore says so and gives no answer.

LexiCore assists a qualified advocate. Its output is not legal advice.

## Run it

Two processes, each in its own terminal, from this folder:

```bash
bash scripts/start-backend.sh
```

```bash
npm --prefix frontend run dev
```

Open http://localhost:5173. The first script starts a private PostgreSQL instance (port 5544, data in `.data/pg`), applies migrations and runs the API on port 8000. API docs: http://localhost:8000/api/docs.

To stop the database:

```bash
/opt/homebrew/opt/postgresql@17/bin/pg_ctl -D .data/pg stop
```

### Sample accounts

`admin@`, `partner@`, `associate@` and `paralegal@demo.lexicore.example`. The password is `DEMO_PASSWORD` in `backend/.env`. The firm is named SS ASSOCIATES, but its sample team, clients, cases and documents are fictional. Delete them, or start from an empty database, before real use.

### Set up on another Mac

1. `brew install python@3.12 postgresql@17 tesseract node`
2. `cd backend && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python -m spacy download en_core_web_sm`
3. `npm --prefix frontend install`
4. Create the database: `LC_ALL=C initdb -D .data/pg -U lexicore -E UTF8 --pwprompt`, set `port = 5544` in `.data/pg/postgresql.conf`, start it, then `createdb` both `lexicore` and `lexicore_test`.
5. Copy `backend/.env.example` to `backend/.env` and fill it in.
6. `python3 corpus/fetch_corpus.py` if the PDFs are missing, then from `backend/`: `.venv/bin/python -m alembic upgrade head` and `.venv/bin/python scripts/seed.py`.

The embedding model downloads once into `backend/.models`. These steps were assembled from the original setup and have not been replayed on a clean machine.

## Connect Gemini

Set `GEMINI_API_KEY` in `backend/.env` and restart the backend. Without a key, LexiCore runs in local mode: search, extraction, comparison, contradiction checks, risk flags and templates all work, and answers are quoted passages.

With a key:

- Questions, and passages from public judgments and Acts, may go to Gemini.
- Firm documents and drafts stay on the server unless a firm admin turns on "Allow firm documents to be sent to Gemini" in Settings.
- A model statement in an answer or brief is shown only if its supporting quote is found word for word in the passage it cites. Rewritten draft passages are free text: LexiCore lists new figures and citations for you to check.

**The live Gemini connection has not been tested.** Tests use a stand-in model.

## How it is built

| Part | Technology |
|---|---|
| Frontend | React, Vite, JavaScript, CSS, React Router, Axios, Recharts |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic, JWT |
| Data | PostgreSQL (records, full-text index, audit log), ChromaDB (vectors, one collection per firm plus the public library) |
| Text | PyMuPDF, python-docx, Tesseract, spaCy, scikit-learn, Sentence Transformers (`multilingual-e5-small`, runs locally) |

```
backend/app/routers     HTTP endpoints
backend/app/services    ingestion, retrieval, citations, analysis, risk, drafting, export
backend/app/security.py every access rule: firm ownership, document levels, roles, audit
corpus/                 public library, with source links and checksums in manifest.json
frontend/src/pages      one file per sidebar area
```

**Research.** Vector search and PostgreSQL full-text search run separately and are merged. The access rule picks the permitted documents before ranking, and the rows are checked again when read. A named section is looked up directly. Coverage is then scored, and a weak result is refused.

**Labels.** *Source text* is copied word for word. *Extracted fact* is read by rule. *AI interpretation* is written by a model.

**Risk scores** rank clauses for review by fixed points per rule. They say nothing about validity.

## Security

- Argon2 password hashes, 30-minute access tokens held in memory, a 7-day refresh token in an httpOnly cookie, and revocable sessions.
- Roles: admin, partner, associate, paralegal. Document access: whole firm, case team, or private.
- Each query is limited to the signed-in firm. Another firm's record returns "not found".
- The audit log is append-only, enforced by a database trigger.
- Secrets live only in `backend/.env`, which git ignores.

### Before real client data goes in

- Run the API with a database role that is not a superuser. The local `lexicore` role is one.
- Serve over HTTPS and set `ENVIRONMENT=production` so the cookie is marked secure.
- Encrypt the disk and backups. The app does not encrypt files itself.
- Add malware scanning for uploads.
- Move the sign-in throttle and document processing out of process memory (Redis and a worker) if more than one API process runs.
- Decide whether open firm registration should stay on.
- Commission an independent security review.

## Tests and evaluation

```bash
cd backend && .venv/bin/python -m pytest -q
```

```bash
cd backend && .venv/bin/python scripts/evaluate.py -v
```

Evaluation on 28 December 2026, 42 hand-written questions:

| Measure | Result |
|---|---|
| Right source ranked first (22 questions) | 77% |
| Right source in the top five | 91% |
| Unseen questions answered when the library covers them | 90% |
| Unseen questions refused when it does not | 90% |

The set is small and covers only the starter library. On unseen questions outside the library, about one in ten was still answered, so read the source each time.

## Known limits

- The library holds 9 Supreme Court judgments and 4 central Acts. Most real questions will be refused until it grows. Acts are copies and need checking for later amendments.
- "Not found" in a citation check means the authority is not in this library. It may still exist.
- Indian Kanoon needs an API agreement and is not built. eCourts is not integrated, because its CAPTCHA must not be bypassed.
- Contradiction checks compare wording and can miss conflicts described in different terms.
- Reminders appear inside the app. No email or SMS is sent.
- PDF export writes "Rs." for the rupee sign and cannot render Hindi. Use DOCX for Hindi.
- Hindi OCR needs Tesseract's Hindi data and `OCR_LANGUAGES=eng+hin`.
- DOCX files carry no fixed page numbers, so every DOCX passage is cited as page 1.
