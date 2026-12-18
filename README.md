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
