"""The knowledge graph in Neo4j. The only code that reads or writes it.

    (Topic {key, name, type}) -[:IN]-> (Passage {id, source_id})
    (Topic) -[:LINK {label, source_id, passage_id, quote}]-> (Topic)
    (SourceGraph {id, built_at})      one per source whose graph is complete

Topics are shared: two documents that both mention "RAG" meet in one node.
Passages hold ids only; their text stays in Pinecone, except each link's quote. Everything here can be
rebuilt from there, so losing this database loses nothing.
"""

from datetime import datetime, timezone

from app.clients import neo4j
from app.schemas.graph import Graph, GraphEdge, GraphNode, Link, Topic

_CONSTRAINTS = (
    "CREATE CONSTRAINT topic_key IF NOT EXISTS FOR (t:Topic) REQUIRE t.key IS UNIQUE",
    "CREATE CONSTRAINT passage_id IF NOT EXISTS FOR (p:Passage) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT source_graph_id IF NOT EXISTS FOR (s:SourceGraph) REQUIRE s.id IS UNIQUE",
)


async def _delete(tx, source_ids: list[str]) -> None:
    await tx.run("MATCH ()-[l:LINK]->() WHERE l.source_id IN $ids DELETE l", ids=source_ids)
    await tx.run("MATCH (p:Passage) WHERE p.source_id IN $ids DETACH DELETE p", ids=source_ids)
    await tx.run("MATCH (s:SourceGraph) WHERE s.id IN $ids DELETE s", ids=source_ids)
    await tx.run("MATCH (t:Topic) WHERE NOT (t)-[:IN]->() DETACH DELETE t")


class GraphRepository:
    async def built(self) -> dict[str, datetime]:
        """When each source's graph was completed, by source id."""
        async def work(tx):
            res = await tx.run("MATCH (s:SourceGraph) RETURN s.id AS id, s.built_at AS at")
            return {r["id"]: r["at"].to_native() async for r in res}
        return await neo4j.run(work)

    async def replace(self, source_id: str, topics: list[Topic], links: list[Link],
                      keep: list[str]) -> None:
        """Save a source's graph in place of its old one, in one step. Also
        clears graphs of sources not in `keep` (deleted while Neo4j was down)."""
        async def constraints(tx):
            for query in _CONSTRAINTS:
                await tx.run(query)

        async def work(tx):
            res = await tx.run("MATCH (p:Passage) RETURN DISTINCT p.source_id AS id")
            stale = [r["id"] async for r in res if r["id"] not in keep]
            await _delete(tx, [source_id, *stale])
            await tx.run(
                """
                UNWIND $topics AS row
                MERGE (t:Topic {key: row.key})
                  ON CREATE SET t.name = row.name, t.type = row.type
                WITH t, row UNWIND row.passages AS pid
                MERGE (p:Passage {id: pid}) ON CREATE SET p.source_id = $source_id
                MERGE (t)-[:IN]->(p)
                """, topics=[t.model_dump() for t in topics], source_id=source_id)
            await tx.run(
                """
                UNWIND $links AS row
                MATCH (a:Topic {key: row.source}), (b:Topic {key: row.target})
                CREATE (a)-[:LINK {label: row.label, source_id: $source_id,
                                   passage_id: row.passage, quote: row.quote}]->(b)
                """, links=[link.model_dump() for link in links], source_id=source_id)
            await tx.run("CREATE (:SourceGraph {id: $id, built_at: $at})",
                         id=source_id, at=datetime.now(timezone.utc))

        await neo4j.run(constraints, write=True)
        await neo4j.run(work, write=True)

    async def delete_source(self, source_id: str) -> None:
        async def work(tx):
            await _delete(tx, [source_id])
        await neo4j.run(work, write=True)

    async def read(self, source_ids: list[str], limit: int,
                   passages: list[str] | None = None) -> Graph:
        """The best connected topics of these sources, and the links among them.
        With `passages`, only the topics those mention."""
        async def work(tx):
            res = await tx.run(
                """
                MATCH (t:Topic)-[:IN]->(p:Passage)
                WHERE p.source_id IN $ids AND ($passages IS NULL OR p.id IN $passages)
                WITH t, count(p) AS mentions
                OPTIONAL MATCH (t)-[l:LINK]-() WHERE l.source_id IN $ids
                WITH t, mentions, count(l) AS links
                ORDER BY links DESC, mentions DESC, t.key
                RETURN t.key AS key, t.name AS name, t.type AS type, mentions
                """, ids=source_ids, passages=passages)
            nodes = [GraphNode(**r.data()) async for r in res]
            shown = nodes[:limit]
            res = await tx.run(
                """
                MATCH (a:Topic)-[l:LINK]->(b:Topic)
                WHERE l.source_id IN $ids AND a.key IN $keys AND b.key IN $keys
                RETURN a.key AS source, b.key AS target, collect(DISTINCT l.label) AS labels
                ORDER BY source, target
                """, ids=source_ids, keys=[n.key for n in shown])
            edges = [GraphEdge(**r.data()) async for r in res]
            return Graph(nodes=shown, edges=edges, total_nodes=len(nodes))
        return await neo4j.run(work)

    async def passage_ids(self, source_ids: list[str], topic: str,
                          other: str | None = None) -> dict[str, list[str]]:
        """Chunks that mention a topic, or that state its links with `other`,
        each with the quotes that state them."""
        async def work(tx):
            if other:
                res = await tx.run(
                    """
                    MATCH (:Topic {key: $a})-[l:LINK]-(:Topic {key: $b})
                    WHERE l.source_id IN $ids
                    RETURN l.passage_id AS id, collect(DISTINCT l.quote) AS quotes
                    """, a=topic, b=other, ids=source_ids)
            else:
                res = await tx.run(
                    """
                    MATCH (:Topic {key: $a})-[:IN]->(p:Passage)
                    WHERE p.source_id IN $ids RETURN p.id AS id, [] AS quotes
                    """, a=topic, ids=source_ids)
            return {r["id"]: r["quotes"] async for r in res}
        return await neo4j.run(work)
