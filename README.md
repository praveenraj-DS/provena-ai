# provena-ai
AI sales agent for one business: answers from your website, docs & CSVs with click-to-verify citations, and turns visitors into scored leads. FastAPI · Groq · Pinecone · MongoDB


## Setup

```bash
# 1. Create and activate an environment
conda create -n provena python=3.15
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

Open http://localhost:8000 and sign in with your `ADMIN_API_KEY` or with Google (below; use
`localhost`, not `127.0.0.1`, or Google refuses). Admin API routes need the
header `X-Admin-Key: <ADMIN_API_KEY>`. `GET /health` shows whether MongoDB is reachable.

### Console screens

- **Home**: sources ready, leads this week, hot leads, recent activity, and the widget embed code.
- **Knowledge**: upload PDF/DOCX/CSV or an image (PNG/JPG/WEBP), or add a URL, watch status live, delete; test the assistant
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
| `GOOGLE_CLIENT_ID` | (empty) | Turns on "Sign in with Google" for the console |
| `ADMIN_EMAILS` | (empty) | Who may sign in with Google, separated by commas |
| `SESSION_SECRET` | (random) | Signs console sessions, 32+ characters. If empty, a restart signs everyone out |
| `BUSINESS_NAME` | our company | Name the assistant speaks for |
| `RETRIEVAL_MIN_SCORE` | 0.15 | Passages below this match score are ignored |
| `RETRIEVAL_EXPAND_TOP` / `_BEFORE` / `_AFTER` | 2 / 1 / 3 | For the best matches, also send the model the chunks just before and after them, so a question about a section sees the whole section |
| `CORS_ORIGINS` | `[]` | Websites allowed to use the widget, e.g. `["https://www.example.com"]` or `https://a.com, https://b.com` |
| `RATE_LIMIT_PER_MINUTE` | 20 | Chat + lead requests per visitor IP per minute (the owner's console is exempt) |
| `ADMIN_FAILS_PER_MINUTE` | 10 | Wrong admin keys per IP before a one-minute lockout |
| `TRUST_PROXY` | false | Read the visitor IP from `CLIENT_IP_HEADER`; only behind a reverse proxy |
| `CLIENT_IP_HEADER` | `true-client-ip` | Header the proxy overwrites with the real IP (Render: `true-client-ip`, nginx: `x-real-ip`). Never `X-Forwarded-For`: visitors can fake it |

### Sign in with Google (optional)

1. In [Google Cloud Console](https://console.cloud.google.com), open **Google Auth Platform** and
   create a **Web application** client. It is free and needs no billing.
2. Under **Authorized JavaScript origins** add your server's address, `http://localhost` and
   `http://localhost:8000` (and `http://localhost:5173` for `npm run dev`). No redirect URI is needed.
3. Set `GOOGLE_CLIENT_ID`, `ADMIN_EMAILS` and `SESSION_SECRET`, then restart. The client secret is
   not used.

Approved addresses must be Gmail or Google Workspace accounts. Everyone approved has full access.
Chat visitors never need to sign in. The admin key keeps working as a backup.

### Security

- Admin routes need a Google session or `X-Admin-Key` (compared in constant time); wrong keys and
  failed sign-ins are rate-limited.
- Google sessions last 12 hours in a cookie page scripts cannot read. The approved list is checked
  on every request, so removing an email (and restarting) ends its access.
- Public routes (`POST /api/v1/chat`, `POST /api/v1/leads`) are rate-limited per IP and answer `429`
  with `Retry-After` when exceeded. `POST /leads` never echoes stored data.
- Request bodies are capped before they are read: 64 KB, or 11 MB for uploads.
- The API docs (`/docs`) are available locally and switched off when `APP_ENV=production`.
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

### Updating a document

Upload a file with the same name (or add the same URL) again. The old copy keeps answering until
the new one is ready, and stays if the new one fails. Files are processed one at a time. If the
server restarts while a file is processing, it shows as failed: add it again.

### Text in pictures (OCR)

PDF pages that are mostly pictures (posters, tickets, scans) and uploaded images are read with
[Tesseract](https://github.com/tesseract-ocr/tesseract). The Docker image installs it; for local
runs, install Tesseract and put it on `PATH` (without it, picture text is skipped and image
uploads fail with a clear message). Sources with text read this way, or with very little text,
show an info icon in **Knowledge**. OCR reads clear printed text well; stylised logo lettering
and handwriting are often missed.

### Working on the UI

Run the API on port 8000, then `cd frontend && npm run dev` and open http://localhost:5173. Vite
forwards `/api` and `/health` to the API, so changes show instantly.

## Deploy (Render)

The `Dockerfile` builds the console and widget, then runs the API on Python 3.14 as a non-root
user. `render.yaml` describes the Render service. Your `.env` is never copied into the image.

1. **MongoDB Atlas:** Network Access → add `0.0.0.0/0` (Render's free plan has no fixed IP;
   paid plans list outbound IPs per region if you'd rather allow only those). Use a database user
   with `readWrite` on `provena` only and a strong password.
2. **Render:** Dashboard → **New → Blueprint** → connect this GitHub repo. Render reads
   `render.yaml` and asks for `GROQ_API_KEY`, `PINECONE_API_KEY`, `MONGO_URI` and `BUSINESS_NAME`.
   `ADMIN_API_KEY` is generated for you: copy it from the service's **Environment** tab to sign in.
   For Google sign-in, also set `GOOGLE_CLIENT_ID` and `ADMIN_EMAILS` there.
3. Wait for the first deploy (~5 min), then open `https://<service>.onrender.com`. `/health`
   should show `"mongo": "up"`.
4. **Widget:** add your website to `CORS_ORIGINS` in the Environment tab, e.g.
   `["https://www.example.com"]`, and embed
   `<script src="https://<service>.onrender.com/widget.js" defer></script>`.

Every push to `main` redeploys. The Pinecone index is shared with local runs, so sources added
locally show up in production too (and the reverse); use a different `PINECONE_INDEX` and
`MONGO_DB` per environment if you want them apart.

The free plan sleeps after ~15 minutes without visitors and takes ~30–60 s to wake; change
`plan: free` to `plan: starter` in `render.yaml` (or in the dashboard) to keep it always on.
Keep one instance: rate limits live in memory.

Groq's free plan allows 100 requests a day and 8,000 tokens a minute for the default model (seen
December 2026): about 100 document questions a day, 2 to 3 a minute, across all visitors. Beyond that, answers wait several seconds or fail with
"temporarily unavailable"; a paid Groq plan raises the limit.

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
