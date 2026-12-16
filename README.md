# provena-ai
Multi-tenant AI sales agent: answers from your website, docs &amp; CSVs with click-to-verify citations, queries product catalogs, and turns visitors into scored leads. FastAPI · LangGraph · Pinecone · Langfuse


## Setup

```bash
# 1. Create and activate an environment
conda create -n provena python=3.15
conda activate provena

pip install fastapi uvicorn "pydantic[email]" pydantic-settings pytest

pip freeze > requirements.txt

mkdir app, app\schemas, tests

# 2. Install dependencies
pip install -r requirements.txt
