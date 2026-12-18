# provena-ai
AI sales agent for one business: answers from your website, docs & CSVs with click-to-verify citations, and turns visitors into scored leads. FastAPI · Groq · Pinecone · MongoDB


## Setup

```bash
# 1. Create and activate an environment
conda create -n provena python=3.12
conda activate provena

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure: copy the example env file, then fill in your keys
#    (set ADMIN_API_KEY to a long random value)
copy .env.example .env

# 4. Create a free MongoDB Atlas cluster (M0) and put its connection string in MONGO_URI

# 5. Create the Pinecone index once
python -m scripts.init_pinecone

# 6. Build the console and chat widget (needs Node.js 20+)
cd frontend && npm install && npm run build && cd ..

# 7. Run the API; it also serves the console
uvicorn app.main:app --reload

# 8. Run the tests (no network needed)
pytest
```

Open http://127.0.0.1:8000 and sign in with your `ADMIN_API_KEY`. Admin API routes need the
header `X-Admin-Key: <ADMIN_API_KEY>`. `GET /health` shows whether MongoDB is reachable.

### Console screens

- **Home**: sources ready, leads this week, hot leads, recent activity, and the widget embed code.
- **Knowledge**: upload PDF/DOCX/CSV or add a URL, watch status live, delete; test the assistant
  with clickable citations that show the exact source text.
- **Leads**: search, "Hot only" filter (score 60+), CSV export, details panel.

### Chat widget for your website

```html
<script src="https://YOUR-SERVER/widget.js" data-title="Ask us" defer></script>
```

Optional: `data-color="#0f766e"`, `data-api="https://api.example.com"`. Add your website's origin
to `CORS_ORIGINS` in `.env`. Preview it at `/widget-demo.html`.

### Settings (`.env`)

| Setting | Default | What it does |
| --- | --- | --- |
| `ADMIN_API_KEY` | (required) | Console sign-in and admin API key |
| `BUSINESS_NAME` | our company | Name the assistant speaks for |
| `RETRIEVAL_MIN_SCORE` | 0.15 | Passages below this match score are ignored |
| `CORS_ORIGINS` | `[]` | Websites allowed to use the widget, e.g. `["https://www.example.com"]` |
| `RATE_LIMIT_PER_MINUTE` | 20 | Chat + lead requests per visitor IP per minute (the owner's console is exempt) |
| `ADMIN_FAILS_PER_MINUTE` | 10 | Wrong admin keys per IP before a one-minute lockout |
| `TRUST_PROXY` | false | Read the visitor IP from `X-Forwarded-For`; only behind a reverse proxy |

### Security

- Admin routes need `X-Admin-Key`, compared in constant time; wrong keys are rate-limited.
- Public routes (`POST /api/v1/chat`, `POST /api/v1/leads`) are rate-limited per IP and answer `429`
  with `Retry-After` when exceeded. `POST /leads` never echoes stored data.
- Answers come only from your sources; the model's citations are checked against what was retrieved.
- Adding a URL only fetches public internet addresses: `localhost`, private networks and cloud
  metadata addresses are refused, including through redirects.
- The console is served with a strict Content-Security-Policy and cannot be framed.
- Logs record method, path, status and duration per request, and intent/found/score per chat
  answer, never message text or keys.
- Limits are kept in memory: run one server process, or move them to Redis before scaling out.

### Web pages you can add

One public page per URL (no crawling, no login, no JavaScript rendering), up to 5 MB and 15 s.
For PDF or Word links, download the file and upload it instead.

### Working on the UI

Run the API on port 8000, then `cd frontend && npm run dev` and open http://localhost:5173. Vite
forwards `/api` and `/health` to the API, so changes show instantly.

## Layout

| Folder | Job |
| --- | --- |
| `app/api` | HTTP routes only (`/health`, `/api/v1/...`) |
| `app/services` | Business rules |
| `app/repositories` | Reads and writes MongoDB and Pinecone |
| `app/clients` | Connections to MongoDB, Pinecone, Groq |
| `app/core` | Config, errors, admin-key security, logging |
| `app/schemas` | Pydantic models |
| `frontend/src` | Admin console: React, TypeScript, Tailwind, shadcn/ui, TanStack Query |
| `frontend/widget` | Visitor chat widget: plain TypeScript in a Shadow DOM, builds to `widget.js` |
