# provena-ai
Multi-tenant AI sales agent: answers from your website, docs & CSVs with click-to-verify citations, queries product catalogs, and turns visitors into scored leads. FastAPI · LangGraph · Pinecone · Langfuse


## Setup

```bash
# 1. Create and activate an environment
conda create -n provena python=3.12
conda activate provena

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure: copy the example env file, then fill in your keys
copy .env.example .env

# 4. Run the API
uvicorn app.main:app --reload
```
