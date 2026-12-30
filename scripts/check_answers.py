"""Score the assistant on real questions with known answers.

Run from the project root:
    python -m scripts.check_answers --search     # free: is the right passage found?
    python -m scripts.check_answers              # full answers: ~20 Groq requests
    python -m scripts.check_answers road-week16  # only these question ids

Uses the live index in .env and changes nothing. Exits with 1 if any fail.

evals/questions.json is a list of:
    id, question
    history   earlier turns, to test a follow-up: [{"question": "...", "answer": "..."}]
    must      texts the answer has to contain; a list inside means "any of these"
    must_not  texts it must not contain
    found     false when the documents hold no answer (default true)
    doc       part of the file name that must be cited
    pages     at least one of these pages must be cited
    all_pages every one of these pages must be cited
"""

import argparse
import asyncio
import json
import logging
import sys
import unicodedata
from pathlib import Path

from app.clients.groq import GroqLLM
from app.clients.pinecone import get_index
from app.core.errors import ProvenaError
from app.repositories.vector_store import VectorStore
from app.schemas.chat import ChatTurn
from app.services.chat_service import ChatService

QUESTIONS = Path(__file__).resolve().parent.parent / "evals" / "questions.json"


def _plain(text: str) -> str:
    """Ignore case, bold marks, and look-alike spaces and dashes."""
    text = unicodedata.normalize("NFKC", text).replace("**", "")
    text = "".join("-" if unicodedata.category(c) == "Pd" else c for c in text)
    return " ".join(text.lower().split())


def text_problems(q: dict, text: str) -> list[str]:
    text = _plain(text)
    problems = []
    for item in q.get("must", []):
        options = item if isinstance(item, list) else [item]
        if not any(_plain(o) in text for o in options):
            problems.append(f"missing {' / '.join(options)}")
    problems += [f"should not say {t}" for t in q.get("must_not", []) if _plain(t) in text]
    return problems


def place_problems(q: dict, places: list[tuple[str, int | None]]) -> list[str]:
    """places: (file name, page) of every passage cited or found."""
    in_doc = [page for name, page in places if q.get("doc", "").lower() in name.lower()]
    if q.get("doc") and not in_doc:
        return [f"no passage from {q['doc']}"]
    if q.get("pages") and not set(q["pages"]) & set(in_doc):
        return [f"no passage from page {' or '.join(map(str, q['pages']))}"]
    missing = set(q.get("all_pages", [])) - set(in_doc)
    if missing:
        return [f"no passage from page {' and '.join(map(str, sorted(missing)))}"]
    return []


def answer_problems(q: dict, reply) -> list[str]:
    wanted = q.get("found", True)
    if reply.found != wanted:
        return ["said not found" if wanted else "answered, but should say not found"]
    places = [(c.doc_name, c.page) for c in reply.citations]
    return text_problems(q, reply.answer) + (place_problems(q, places) if wanted else [])


def history(q: dict) -> list[ChatTurn]:
    return [ChatTurn(**turn) for turn in q.get("history", [])]


async def run(questions: list[dict], search_only: bool) -> int:
    service = ChatService(VectorStore(get_index), GroqLLM())
    passed = 0
    for q in questions:
        reply = None
        try:
            if search_only:
                chunks = await service.retrieve(q["question"], history(q))
                problems = place_problems(q, [(c.metadata.doc_name, c.metadata.page) for c in chunks])
            else:
                reply = await service.answer(q["question"], history=history(q))
                problems = answer_problems(q, reply)
        except ProvenaError as exc:
            problems = [f"error: {exc.message}"]
        passed += not problems
        print(f"{'FAIL' if problems else 'ok  '} {q['id']:14} {'; '.join(problems)}", flush=True)
        if problems and reply:
            print(f"       answer: {' '.join(reply.answer.split())[:300]}", flush=True)
    print(f"\nScore: {passed} of {len(questions)}")
    return 0 if passed == len(questions) else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the assistant on known questions.")
    parser.add_argument("ids", nargs="*", help="only these question ids")
    parser.add_argument("--search", action="store_true", help="check search only (no Groq)")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.INFO)
    if not QUESTIONS.is_file():
        sys.exit(f"{QUESTIONS} not found. The format is described at the top of this script.")
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    unknown = set(args.ids) - {q["id"] for q in questions}
    if unknown:
        sys.exit(f"Unknown question ids: {', '.join(sorted(unknown))}")
    if args.ids:
        questions = [q for q in questions if q["id"] in args.ids]
    if args.search:  # only questions that have a place to find
        questions = [q for q in questions if q.get("doc")]
    sys.exit(asyncio.run(run(questions, args.search)))


if __name__ == "__main__":
    main()
