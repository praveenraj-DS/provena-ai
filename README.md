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

# 6. Run the API
uvicorn app.main:app --reload

# 7. Run the tests (no network needed)
pytest
```

Admin routes need the header `X-Admin-Key: <ADMIN_API_KEY>`. `GET /health` shows whether MongoDB is reachable.

## Layout

| Folder | Job |
| --- | --- |
| `app/api` | HTTP routes only (`/health`, `/api/v1/...`) |
| `app/services` | Business rules |
| `app/repositories` | Reads and writes MongoDB and Pinecone |
| `app/clients` | Connections to MongoDB, Pinecone, Groq |
| `app/core` | Config, errors, admin-key security, logging |
| `app/schemas` | Pydantic models |
| `ui/` | Agent Console (`index.html`) |
