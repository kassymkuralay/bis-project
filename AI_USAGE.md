# AI usage

We used AI tools as assistants. Every AI suggestion was read, run and tested by the team member who committed it; nobody committed code they could not explain. No API keys, passwords or personal data were pasted into AI tools.

The product itself also uses AI: the **AI support chat** calls Google Gemini from the backend (`backend/app/support.py`). The key lives only in server environment variables (`GEMINI_API_KEY`), never in GitHub or the browser.

## By team member

Each member fills in their own rows (student ID, no names).

### 24B032147 — Requirements, admin overview, notifications, AI support chat

| AI tool | Used for | What I checked or changed |
|---|---|---|
| Claude | Explaining the existing FastAPI/React code and planning where my parts fit without touching teammates' files | Checked every proposed edit against the files; kept changes in shared files (`main.py`, `App.tsx`) to a few lines and told the team |
| Claude | Drafting `admin_overview.py`, `notifications.py` and their tests | Found that SQLite drops the UTC marker, so admin times were shown 5 hours early; added `as_utc()` and a test. Ran all tests before each push |
| Claude | Drafting the AI support chat (`support.py`, `SupportChat.tsx`) and recommendations (`recommendations.py`) | Tested in the browser: fixed an expired model name, added a model fallback chain and timeouts, moved date/time calculation from the AI into code after the AI mixed up "tomorrow", made recommendations rule-based so the AI cannot invent classes |
| Claude | UI feedback (notification toast shown once, readable font sizes) | Checked every page visually; changed only `font-size` values in `styles.css` and verified that no other property changed |

### 24B032146

| AI tool | Used for | What I checked or changed |
|---|---|---|
| ChatGPT and OpenAI Codex | Frontend and backend development; class search and filtering; booking and membership workflows; team integration; UI improvements; debugging; migration review; performance optimization; testing and deployment preparation | Manually checked role-based interfaces; reviewed booking and cancellation rules; corrected timezone logic; reviewed and applied approved Supabase migrations; fixed a PostgreSQL migration error; verified preservation of historical reviews; checked schedule performance improvements; and reviewed automated test results and deployment connectivity. I did not perform live PostgreSQL write-path testing for this release. |

### 24B032145

| AI tool | Used for | What I checked or changed |
|---|---|---|
| _to fill_ | | |

### 24B032148

| AI tool | Used for | What I checked or changed |
|---|---|---|
| _to fill_ | | |

### 24B031673

| AI tool | Used for | What I checked or changed |
|---|---|---|
| _to fill_ | | |
