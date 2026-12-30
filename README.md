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

# 6. Build the console (needs Node.js 20+)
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

- **Chat**: ask about your documents; click a citation to see the exact source text. Chats are saved
  for the person who asked and listed in the sidebar until they delete them. **Show topics** opens the
  part of the graph behind an answer. Before someone adds a document they get general answers, marked as
  such, and a prompt to upload one.
- **Home**: sources ready, leads this week, hot leads, recent activity.
- **Knowledge**: upload PDF, Word, Excel, PowerPoint, CSV, text (TXT/MD) or an image (PNG/JPG/WEBP), or add a web page or a whole website, watch status live, delete.
- **Answers**: questions the documents could not answer, most asked first, and the quick answers typed for them.
- **Graph** (optional): topics in the documents and their links; click one to see the text behind it.
- **Leads**: search, "Hot only" filter (score 60+), CSV export, details panel.
- **Settings**: name, tone, greeting, fallback message (when nothing was found), starter questions and own instructions, for each person.

### Leads in the chat

Ask about a price, or something the documents don't cover, and the chat shows a contact form. What is
sent appears in **Leads** with a score.

### Chat widget for your website

Switched off for now: chat needs a sign-in, so `widget.js` is not built. The code is kept in
`frontend/widget`. Before it returns, decide whose documents it may answer from.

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
| `BUSINESS_NAME` | our company | Name the assistant speaks for, until someone sets their own in **Settings** |
| `STARTER_QUESTIONS` | (empty) | Up to 4 example questions shown as buttons before the first message, separated by `\|`, until someone sets their own in **Settings** |
| `RETRIEVAL_MIN_SCORE` | 0.15 | Passages below this match score are ignored |
| `RETRIEVAL_EXPAND_TOP` / `_BEFORE` / `_AFTER` | 2 / 1 / 3 | For the best matches, also send the model the chunks just before and after them, so a question about a section sees the whole section |
| `GRAPH_AUTO_REQUESTS_PER_DAY` | 30 | AI requests a day, for everyone together, that build graphs of new documents by themselves; 0 switches it off |
| `GROQ_REQUESTS_PER_DAY` | 100 | What your Groq plan allows, shown on **Home** next to what is used today; 0 = no limit |
| `PRICE_INPUT_PER_MILLION` / `PRICE_OUTPUT_PER_MILLION` | 0.17 / 0.36 | US dollars per million tokens on Groq's paid plan, for the estimated chat cost |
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

Approved addresses must be Gmail or Google Workspace accounts. The admin key keeps working as a backup.

**Everyone has their own space.** Each person sees, chats with and deletes only their own documents,
graph, leads, quick answers and settings. The **first** address in `ADMIN_EMAILS` and the admin key share the main account, so
keep that address first. Removing an address ends its access but keeps its documents. Whoever runs the
server can still read everything in the databases, and all spaces share the daily AI allowance.

### Knowledge graph (optional)
The **Graph** screen shows the topics in your documents and how they are linked. Click a topic or a
link to see the text it came from. In the chat, **Show topics** opens the topics in the passages an
answer cites (no AI request). Answers are not written from the graph, and chat works without it. Both
stay hidden until the settings below are filled in.
Every link is backed by words from the document, shown highlighted. "Mentioned with" means the text
names both but does not say how they are related.

1. Create a free instance at [Neo4j Aura](https://console.neo4j.io) and download its credentials.
2. Set `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` and `NEO4J_DATABASE`, then restart.

New documents and web pages then get a graph by themselves once they are ready to search. This uses about
one Groq request per 8 passages (at least one per web page), from the same daily allowance as chat, so it
stops at `GRAPH_AUTO_REQUESTS_PER_DAY`; a document that does not fit in what is left is skipped. Press
**Build graph** in **Graph** for those, for older documents, and after a server restart in the middle of a build.

An updated document gets a new graph the same way. Neo4j deletes free instances after 30 days without
use; nothing is lost, because the graph can be rebuilt from the documents.

### Security

- Admin routes need a Google session or `X-Admin-Key` (compared in constant time); wrong keys and
  failed sign-ins are rate-limited.
- Google sessions last 12 hours in a cookie page scripts cannot read. The approved list is checked
  on every request, so removing an email (and restarting) ends its access.
- Chat and leads need a sign-in too. The server decides whose data a request may use from the sign-in,
  never from what the browser asks for; other people's sources answer `404`.
- Request bodies are capped before they are read: 64 KB, 512 KB for a list of web pages, or 11 MB for uploads.
- The API docs (`/docs`) are available locally and switched off when `APP_ENV=production`.
- Answers come only from your sources; the model's citations are checked against what was retrieved.
- Adding a URL only fetches public internet addresses: `localhost`, private networks and cloud
  metadata addresses are refused, including through redirects.
- The console is served with a strict Content-Security-Policy and cannot be framed.
- Logs record method, path, status and duration per request, and intent/found/score per chat
  answer, never message text or keys.
- Limits are kept in memory: run one server process, or move them to Redis before scaling out.

### Web pages you can add

- **Only this page** adds one public page. **Analyze website** lists the site's pages to tick, from its sitemap or, without one, from the links on the page. At most 100
  are added at once; the person can change that, up to 250. Help, support and policy pages start
  unticked. Cart and account pages, and pages `robots.txt` closes to bots, are not listed.
- About 200 pages take 2 to 3 minutes; pages are read 3 at a time, with a pause after each.
- Shop products are stored with every size and its price, also when the page shows them with
  JavaScript (WooCommerce data, or the schema.org data shops publish for Google). Other
  JavaScript-only content is not read. No login; up to 5 MB and 15 s a page.
- Pages are not refreshed by themselves: analyze the site again and tick the ones to refresh.

For PDF or Word links, download the file and upload it instead.

### Office files

- **Excel:** each table row is one searchable passage, cited by sheet and row. The first row with two
  or more values is read as the column names. Hidden sheets are skipped, but **hidden rows and
  columns are read**: remove private ones before uploading.
- **PowerPoint:** cited by slide. Hidden slides and speaker notes are skipped, and text inside
  pictures is not read.
- Old `.doc`, `.xls` and `.ppt` files: save them in the new format first.

### Saved chats

Kept in MongoDB (collection `chats`), at most the last 100 questions of each. A saved answer keeps the
source text it cited, so deleting a document does not remove it from old chats: delete those too.

### Missing answers and quick answers

- A question the documents could not answer is listed in **Answers** (collection `missing_questions`).
  It leaves the list when it is answered or removed, or 90 days after it was last asked. The same question
  is counted together when only small words differ, not when it is worded in a new way.
- Not listed: small talk, questions asked while only some documents are selected, and questions asked
  before there are any documents.
- A quick answer (collection `quick_answers`) is searched together with the documents, in every chat, and
  cited as "Quick answer". When it disagrees with a document, the quick answer is used.
- **Settings** (collection `settings`) change how the assistant talks. Own instructions cannot switch off
  "answer only from the documents": an answer without a source is refused.

### Follow-up questions

The chat sends its last 3 questions and answers along with a new one, so "and how much does it cost?"
works. The browser sends them with each question. Best in English; in other languages,
short follow-ups work better than long ones.

### Trying things without touching the live site

Local runs share the live site's documents. To use a separate, empty space, set `MONGO_DB=provena_test`,
`PINECONE_NAMESPACE=test` and an empty `NEO4J_URI` before starting the server.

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

The `Dockerfile` builds the console, then runs the API on Python 3.14 as a non-root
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
| `app/repositories` | Reads and writes MongoDB, Pinecone and Neo4j |
| `app/clients` | Connections to MongoDB, Pinecone, Neo4j, Groq |
| `app/core` | Config, errors, admin-key security, logging |
| `app/schemas` | Pydantic models |
| `frontend/src` | Admin console: React, TypeScript, Tailwind, shadcn/ui, TanStack Query |
| `frontend/widget` | Website chat, switched off for now: plain TypeScript in a Shadow DOM |
