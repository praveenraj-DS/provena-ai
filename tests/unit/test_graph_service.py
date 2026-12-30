import asyncio
import json
from datetime import datetime, timezone

import pytest

from app.clients import neo4j
from app.core.errors import IngestionError, LLMError, NotFound
from app.schemas.chat import RetrievedChunk
from app.schemas.graph import Graph, GraphEdge, GraphNode
from app.schemas.sources import ChunkMetadata, Source
from app.services import graph_service
from app.services.graph_service import BATCH, MAX_REQUESTS, GraphService, find_quote, parse_graph, topic_key
from tests.factories import FakeUsage, FakeSourceRepo


def chunk(n, text, source="s1"):
    return RetrievedChunk(id=f"{source}:{n}", score=0, text=text, metadata=ChunkMetadata(
        source_type="pdf", doc_name="plans.pdf", source_id=source, page=n + 1))


def reply(topics=(), links=()):
    """Links are (from, to, label, passage, quote)."""
    return json.dumps({
        "topics": [{"name": n, "type": t, "passages": p} for n, t, p in topics],
        "links": [{"from": a, "to": b, "label": label, "passage": p, "quote": q}
                  for a, b, label, p, q in links]})


# ---------- reading the reply ----------

def test_same_topic_in_different_forms_has_one_key():
    assert topic_key("The LLMs") == topic_key("llm") == "llm"
    assert topic_key("AWS") == "aws" and topic_key("Business") == "business"


def test_topics_and_links_point_at_their_passages():
    chunks = [chunk(0, "The Pro plan costs $49."), chunk(1, "Pro includes phone support.")]
    topics, links = parse_graph(reply(
        [("Pro plan", "product", [1]), ("$49", "money", [1]), ("phone support", "banana", [2])],
        [("Pro plan", "$49", "costs", 1, "the pro plan costs $49")]), chunks)
    assert [(t.name, t.type, t.passages) for t in topics] == [
        ("Pro plan", "product", ["s1:0"]), ("$49", "money", ["s1:0"]),
        ("phone support", "topic", ["s1:1"])]
    assert [(e.source, e.target, e.label, e.passage, e.quote) for e in links] == [
        ("pro plan", "49", "costs", "s1:0", "The Pro plan costs $49")]


def test_invented_topics_and_links_are_dropped():
    chunks = [chunk(0, "Pro plan"), chunk(1, "Nothing here"), chunk(2, "Team plan")]
    topics, links = parse_graph(reply(
        [("Pro plan", "product", [1]), ("Team plan", "product", [3]), ("Gold plan", "product", [1])],
        [("Pro plan", "Gold plan", "beats", 1, "Pro plan"),   # one end is invented
         ("Pro plan", "Team plan", "beats", 1, "Pro plan"),   # the other is nowhere near
         ("Pro plan", "Pro plan", "is", 1, "Pro plan"),
         ("Pro plan", "Team plan", "beats", 3, "Pro plan beats Team plan"),  # made-up quote
         ("Pro plan", "Team plan", "beats", 2, "Nothing here"),  # names neither
         ("Pro plan", "Team plan", "beats", 99, "")]), chunks)
    assert [t.name for t in topics] == ["Pro plan", "Team plan"] and links == []


def test_a_link_to_an_unlisted_topic_adds_the_topic():
    topics, links = parse_graph(reply(
        [("Locust", "product", [1])], [("Locust", "load testing", "used for", 1, "Locust for load testing")]),
        [chunk(0, "Use Locust for load testing.")])
    assert [t.name for t in topics] == ["Locust", "load testing"] and len(links) == 1


def link_from(quote, label="covers", a="RBAC", b="SSO"):
    _, links = parse_graph(reply([(a, "topic", [1]), (b, "topic", [1])],
                                 [(a, b, label, 1, quote)]), [chunk(0, quote)])
    return [(x.source, x.label, x.target) for x in links]


@pytest.mark.parametrize("quote", ["RBAC and SSO", "RBAC / SSO", "SSO, SAML, RBAC", "RBAC"])
def test_names_only_listed_together_are_not_linked(quote):
    assert link_from(quote) == []


def test_a_name_inside_the_other_is_not_a_link():
    assert link_from("a custom ERP", "covers", "ERP", "custom ERP") == []


def test_label_must_be_stated_by_the_quote():
    assert link_from("RBAC builds on SSO", "building on") == [("rbac", "building on", "sso")]
    assert link_from("SSO with RBAC", "replaces") == [("sso", "mentioned with", "rbac")]
    assert link_from("RBAC with SSO", "is part of") == [("rbac", "mentioned with", "sso")]


def test_listed_names_are_not_linked_even_with_a_stated_label():
    assert link_from("schema (RBAC, SSO)", "in schema") == []


def test_label_does_not_repeat_the_topic():
    assert link_from("RBAC requires SSO", "requires SSO") == [("rbac", "requires", "sso")]


def test_topics_on_the_same_line_are_linked_without_the_model():
    topics = [("Pro plan", "product", [1]), ("phone support", "topic", [1]), ("SSO", "topic", [1])]
    _, links = parse_graph(reply(topics), [chunk(0, "Pro plan: phone support\nSSO")])
    assert [(x.source, x.label, x.target, x.quote) for x in links] == [
        ("pro plan", "includes", "phone support", "Pro plan: phone support")]


def test_items_under_a_heading_are_included_in_it():
    for quote in ("Access: RBAC, SSO", "Access (RBAC, SSO)", "Access — SSO"):
        assert link_from(quote, "is part of", "SSO", "Access") == [("access", "includes", "sso")]


def test_not_every_colon_or_bracket_makes_a_heading():
    for quote in ("With RBAC, you will build on a system: SSO", "RBAC (roles), SAML, SSO"):
        assert link_from(quote) == []


def test_quote_is_found_across_line_breaks_and_kept_as_written():
    assert find_quote("the pro plan includes phone support",
                      "Note: The Pro plan\nincludes: Phone support.") == (
        "The Pro plan\nincludes: Phone support")
    assert find_quote("pro support", "Pro plan support") is None  # words left out
    assert find_quote("", "Pro") is None and find_quote("Pro plan", "Pro") is None


def test_quote_corrects_a_wrong_passage_number():
    _, links = parse_graph(reply([("Pro", "product", [2]), ("support", "topic", [2])],
                                 [("Pro", "support", "includes", 1, "Pro includes support")]),
                           [chunk(0, "Welcome"), chunk(1, "Pro includes support.")])
    assert [link.passage for link in links] == ["s1:1"]


def test_one_broken_entry_does_not_lose_the_rest():
    raw = json.dumps({"topics": [{"nope": 1}, "x", {"name": "Pro"}], "links": None})
    topics, links = parse_graph(raw, [chunk(0, "Pro")])
    assert [t.name for t in topics] == ["Pro"] and links == []
    assert parse_graph("", []) is None and parse_graph("[]", []) is None


# ---------- building ----------

class Vectors:
    def __init__(self, text="Pro costs money"):
        self.text = text

    async def fetch(self, ids):
        return [chunk(int(i.split(":")[1]), self.text, i.split(":")[0]) for i in ids]


class LLM:
    """Answers each batch with one topic; raises where the script says so."""

    def __init__(self, *script):
        self.script, self.calls = list(script), 0

    async def complete_json(self, messages, max_tokens=0):
        self.calls += 1
        step = self.script.pop(0) if self.script else None
        if isinstance(step, Exception):
            raise step
        return step if step is not None else reply([("Pro", "product", [1])])


class GraphRepo:
    def __init__(self):
        self.saved, self.deleted, self.asked = {}, [], None

    async def built(self):
        return {i: datetime.now(timezone.utc) for i in self.saved}

    async def replace(self, source_id, topics, links, keep):
        self.saved[source_id] = topics

    async def read(self, source_ids, limit, passages=None):
        self.asked = source_ids
        return Graph(nodes=[], edges=[], total_nodes=0)

    async def passage_ids(self, source_ids, topic, other=None):
        return {"s1:10": [], "s1:2": ["Pro costs money"]}


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(neo4j, "is_configured", lambda: True)
    monkeypatch.setattr(graph_service, "_builds", {})
    monkeypatch.setattr(graph_service, "_waiting", set())
    monkeypatch.setattr(graph_service, "_build_slot", asyncio.Semaphore(1))

    def _make(llm=None, chunks=BATCH * 2 + 1, status="ready"):
        repo = FakeSourceRepo()
        repo.items["s1"] = Source(id="s1", doc_name="plans.pdf", source_type="pdf",
                                  status=status, chunk_count=chunks)
        return GraphService(repo, Vectors(), llm or LLM(), GraphRepo(), pause=0)
    return _make


async def build(service):
    source = await service.start(None, "s1")
    await service.build(source)
    return (await service.overview(None)).sources[0]


def test_build_merges_batches_into_one_graph(make):
    service = make()
    state = asyncio.run(build(service))
    assert (state.status, state.done, state.requests) == ("ready", 3, 3)
    [topic] = service.graph.saved["s1"]
    assert len(topic.passages) == 3  # the first passage of each batch


def test_a_stopped_build_saves_nothing_and_continues_where_it_stopped(make):
    service = make(LLM(None, LLMError()))

    async def go():
        state = await build(service)
        assert (state.status, state.done) == ("failed", 1) and "language model" in state.error
        assert service.graph.saved == {}
        return await build(service)

    assert asyncio.run(go()).status == "ready"
    assert service.llm.calls == 4  # 3 batches and the one that failed


def test_a_second_click_does_not_start_a_second_build(make):
    async def go():
        service = make()
        assert await service.start(None, "s1") is not None
        assert await service.start(None, "s1") is None
        assert (await service.overview(None)).sources[0].status == "building"
    asyncio.run(go())


def test_source_deleted_while_building_leaves_no_graph(make):
    service = make()

    async def go():
        source = await service.start(None, "s1")
        await service.sources.delete("s1")
        await service.build(source)
    asyncio.run(go())
    assert service.graph.saved == {} and graph_service._builds == {}


def test_unusable_sources_are_refused_before_any_request(make):
    with pytest.raises(NotFound):
        asyncio.run(make(status="processing").start(None, "s1"))
    service = make(chunks=BATCH * MAX_REQUESTS + 1)
    with pytest.raises(IngestionError, match="too large"):
        asyncio.run(service.start(None, "s1"))
    assert service.llm.calls == 0


def test_only_existing_sources_are_shown(make):
    service = make()
    asyncio.run(service.read(None))
    assert service.graph.asked == ["s1"]
    with pytest.raises(NotFound):
        asyncio.run(service.read(None, "deleted"))


def test_passages_are_in_reading_order_with_a_label(make):
    found = asyncio.run(make().passages(None, "pro"))
    assert [p.label for p in found] == ["plans.pdf, page 3", "plans.pdf, page 11"]
    assert [p.quotes for p in found] == [["Pro costs money"], []]


def test_rebuilding_keeps_the_graphs_of_other_people(make):
    service = make()
    service.sources.items["s2"] = Source(id="s2", owner="ana@gmail.com", doc_name="a.pdf",
                                         source_type="pdf", status="ready", chunk_count=1)
    kept = []
    replace = service.graph.replace

    async def spy(source_id, topics, links, keep):
        kept.extend(keep)
        await replace(source_id, topics, links, keep)
    service.graph.replace = spy
    asyncio.run(build(service))
    assert sorted(kept) == ["s1", "s2"]


def test_answer_graph_puts_the_topics_the_answer_names_first(make):
    service = make()

    def node(key):
        return GraphNode(key=key, name=key, type="topic", mentions=1)

    async def read(source_ids, limit, passages=None):
        assert (source_ids, passages) == (["s1"], ["s1:0"])
        others = [node(f"other {i}") for i in range(40)]
        return Graph(nodes=[*others, node("sso"), node("pro plan")], total_nodes=42, edges=[
            GraphEdge(source="pro plan", target="sso", labels=["includes"]),
            GraphEdge(source="other 38", target="other 39", labels=["x"])])

    service.graph.read = read
    graph = asyncio.run(service.behind_answer(None, ["s1:0", "gone:1"], "The Pro plans cost $49."))
    assert [(n.key, n.named) for n in graph.nodes[:3]] == [
        ("pro plan", True), ("sso", False), ("other 0", False)]
    assert len(graph.nodes) == graph_service.MAX_ANSWER_NODES
    assert [e.target for e in graph.edges] == ["sso"]  # links to topics left out are too


# ---------- graphs of new documents ----------


def with_new(make, sizes, llm=None, used=0, limit=30):
    """A service with new sources n0, n1, ... of so many passages."""
    service = make(llm)
    service.usage, service.auto_limit = FakeUsage(used), limit
    for i, chunks in enumerate(sizes):
        service.sources.items[f"n{i}"] = Source(id=f"n{i}", doc_name=f"{i}.pdf", source_type="pdf",
                                                status="ready", chunk_count=chunks)
    asyncio.run(service.build_new([f"n{i}" for i in range(len(sizes))]))
    return service


def test_new_documents_get_a_graph_within_the_daily_limit(make):
    # 1, 4 and 1 requests, with 2 left today: the second does not fit.
    service = with_new(make, [1, BATCH * 4, 1], used=28)
    assert sorted(service.graph.saved) == ["n0", "n2"] and service.usage.spent == 30
    assert service.usage.graph_requests == 2
    overview = asyncio.run(service.overview(None))
    assert (overview.auto_limit, overview.auto_left) == (30, 0)
    assert {s.source_id: s.status for s in overview.sources}["n1"] == "none"


def test_no_automatic_graph_when_switched_off_too_large_or_not_ready(make):
    assert with_new(make, [1], limit=0).llm.calls == 0
    service = with_new(make, [BATCH * MAX_REQUESTS + 1], limit=1000)
    assert service.llm.calls == service.usage.spent == 0
    service.sources.items["n0"].status = "failed"
    asyncio.run(service.build_new(["n0", "deleted"]))
    assert service.llm.calls == 0


def test_automatic_graphs_stop_at_the_first_ai_error(make):
    service = with_new(make, [1, 1, 1], LLM(None, LLMError()))
    assert list(service.graph.saved) == ["n0"] and service.llm.calls == 2
    states = {s.source_id: s.status for s in asyncio.run(service.overview(None)).sources}
    assert (states["n1"], states["n2"]) == ("failed", "none")


def test_waiting_documents_are_shown_as_waiting(make):
    seen = []

    class Watching(LLM):
        async def complete_json(self, messages, max_tokens=0):
            seen.append({s.source_id: s.status for s in (await service.overview(None)).sources})
            return await super().complete_json(messages)

    service = make(Watching())
    service.usage, service.auto_limit = FakeUsage(), 30
    for i in ("n0", "n1"):
        service.sources.items[i] = Source(id=i, doc_name=i, source_type="pdf", status="ready",
                                          chunk_count=1)
    asyncio.run(service.build_new(["n0", "n1"]))
    assert (seen[0]["n0"], seen[0]["n1"], seen[1]["n0"], seen[1]["n1"]) == (
        "building", "waiting", "ready", "building")


def test_passages_stored_a_moment_ago_are_waited_for(make):
    service = make(chunks=2)
    fetch, slow = service.vectors.fetch, [[], ["s1:0"]]

    async def late(ids):
        return await fetch(slow.pop(0) if slow else ids)
    service.vectors.fetch = late
    asyncio.run(build(service))
    assert service.graph.saved["s1"][0].passages == ["s1:0"] and slow == []
