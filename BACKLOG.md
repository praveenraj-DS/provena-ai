# Backlog

Enhancements are discussed and agreed here before any code is written.

## In progress
- **Google login for the admin console, test version.** Up to 5 approved Google accounts, each
  with their own documents. The approved emails are kept in a private setting, never in this repo.
  Admin key stays as a backup until login is confirmed working. Status: built; confirm on the live site, then retire the admin key as the daily sign-in.

- **Private spaces.** Each signed-in person has their own documents, chat, graph and leads.
  Status: live since 2026-12-30.
- **Chat page, saved chats, topics beside answers, general answers until a document is added.** Status: live since 2026-12-30.
- **Add a whole website** (moved up from Step 3): choose its pages, keep products with their sizes and
  prices. Status: live since 2026-12-30.
- **Settings page** (moved up from Step 3): business name, tone, starter questions, own instructions,
  for each person. Status: live since 2026-12-30.
- **Missing answers and quick answers** (from Step 2). Status: live since 2026-12-30.
- **Greeting and fallback messages, settings for any kind of user, graphs built by themselves when
  something is added** (up to a daily limit). Status: live since 2026-12-30.
- **Step 1, better chat.** Status: live since 2026-12-30.
  - Follow-up questions: "and how much does it cost?" is understood from the questions before it.
  - Starter questions: visitors see what they can ask (`STARTER_QUESTIONS`).
  - More file types: Excel, PowerPoint and text files.

## Next (one step at a time, each agreed before it starts)
- **Step 2, what is left:** "Needs you" list on Home. Before website visitors return: tell them that
  unanswered questions are kept for 90 days.
- **Step 3, ready for any business:** document health check.

## Later
- Keep web pages up to date, lead emails, draft replies to leads, chat page with its own link,
  summary after upload, usage counter, data protection page, document groups.
- **Admin login, production version** (after the test version is approved): Owner and Staff
  levels, adding and removing people from the console, a record of who did what.
- **Website visitors** (decided 2026-12-30: later). For now people sign in, add their documents and
  chat in the console, where the contact form also demonstrates leads. The website chat's code stays,
  but it is switched off: chat needs a sign-in. To decide first: whose documents may it answer from?
  Google login for chat visitors. Would allow saved chat history, private documents and
  per-person limits. Chat stays open without login until then.

## Knowledge graph (Neo4j): level 1 live (needs the NEO4J_ values in Render)
Idea from [Kotaemon](https://github.com/cinnamon/kotaemon) (which uses GraphRAG with local files, not Neo4j).
- **Level 1, see it (done):** pull topics and links out of each source, store them in Neo4j, show them as
  nodes and edges in the console. Clicking one shows the passages it came from.
- **Level 2, check it:** use the graph for a document health check (contradictions, gaps).
- **Level 3, answer with it:** use linked passages in chat and show the part of the graph used.
  Keep it only if `scripts/check_answers.py` scores better than without it.
- Rules: chat keeps working when Neo4j is down; deleting a source deletes its part of the graph.
