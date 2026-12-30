# Working on Provena AI

RAG chatbot: answers with citations, captures leads. Each signed-in person has their own private
documents, chat, graph and leads: every new query must filter by `owner` (see `Owner` in app/api/deps.py).
Setup, settings and folder layout are in README.md.

## How to work
- Do what was asked. List other work worth doing at the end and leave it alone.
- Run the tests for what you changed, once. Run the full suite once at the end.
- Don't benchmark or re-run passing tests unless asked.
- For login, security, data changes, or bugs that are hard to reproduce, check as much as needed.
- Explain simply, step by step, without assuming deployment experience.

## Be careful with
- Ask before committing or pushing. A push to `main` updates the live site (Render).
- The GitHub repo is public. Never commit or print keys, passwords, `.env`, or text from
  uploaded documents.
- Local runs and the live site share one MongoDB database and one Pinecone index. Never delete
  or change existing sources or leads to test something; remove any test data you add.
- Groq's free plan allows 100 requests a day and about 2-3 document questions a minute, shared
  with real visitors. Every test question sent to the model uses one: test sparingly.

## Checks
- Tests: `python -m pytest -q` (no network needed)
- Console: `npm run build` in `frontend/`
- After changing search, chunking or the prompt: `python -m scripts.check_answers --search`
  (free, seconds), then only the affected question ids. The full list uses about 20 of the
  day's 100 Groq requests: run it once, at the end. `evals/questions.json` is local only; the format is described in the script.
- Python is 3.15 locally and 3.14 in the Docker image.
