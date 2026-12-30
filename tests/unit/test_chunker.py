from app.services.ingestion.chunker import chunk_lines
from app.services.ingestion.loaders import Line


def chunk(lines, source_type="pdf", **kw):
    return chunk_lines(lines, source_id="s1", doc_name="d", source_type=source_type,
                       url="https://x.test" if source_type == "web" else None, **kw)


def test_short_text_is_one_chunk_with_exact_range():
    lines = [Line("a", 1, page=1), Line("b", 2, page=1), Line("c", 5, page=1)]
    [c] = chunk(lines)
    assert c.id == "s1:0"
    assert c.text == "a\nb\nc"
    m = c.metadata
    assert (m.page, m.line_start, m.line_end, m.source_id) == (1, 1, 5, "s1")


def test_long_text_splits_within_limit_with_overlap():
    lines = [Line(f"line {i:02d} " + "x" * 40, i) for i in range(1, 41)]  # ~49 chars each
    chunks = chunk(lines, source_type="docx", max_chars=200, overlap_chars=60)
    assert len(chunks) > 1
    assert all(len(c.text) <= 200 for c in chunks)
    assert [c.id for c in chunks] == [f"s1:{n}" for n in range(len(chunks))]
    for prev, nxt in zip(chunks, chunks[1:]):
        # The next chunk starts with the last line of the previous one.
        assert nxt.metadata.line_start == prev.metadata.line_end
        assert nxt.text.startswith(prev.text.splitlines()[-1])
    # Every line is covered.
    covered = {n for c in chunks for n in range(c.metadata.line_start, c.metadata.line_end + 1)}
    assert covered == set(range(1, 41))


def test_chunks_never_cross_pages():
    lines = [Line("p1", 1, page=1), Line("p2a", 1, page=2), Line("p2b", 2, page=2)]
    chunks = chunk(lines)
    assert [(c.metadata.page, c.text) for c in chunks] == [(1, "p1"), (2, "p2a\np2b")]


def test_csv_row_is_its_own_chunk():
    lines = [Line("name: A", 2, row_id=1), Line("name: B", 3, row_id=2)]
    chunks = chunk(lines, source_type="csv")
    assert [(c.text, c.metadata.row_id, c.metadata.line_start) for c in chunks] == [
        ("name: A", 1, 2), ("name: B", 2, 3)]


def test_long_single_line_is_cut_and_keeps_its_number():
    text = " ".join(["word"] * 100)  # 499 chars
    chunks = chunk([Line(text, 7)], source_type="web", max_chars=120, overlap_chars=0)
    assert len(chunks) > 1
    assert all(len(c.text) <= 120 for c in chunks)
    assert all(c.metadata.line_start == c.metadata.line_end == 7 for c in chunks)
    assert all(c.metadata.url == "https://x.test" for c in chunks)
    assert " ".join(c.text for c in chunks) == text


def test_unbreakable_word_is_hard_cut():
    chunks = chunk([Line("y" * 250, 1)], source_type="web", max_chars=100, overlap_chars=0)
    assert [len(c.text) for c in chunks] == [100, 100, 50]


def test_no_lines_gives_no_chunks():
    assert chunk([]) == []


def test_very_long_csv_row_is_split_and_keeps_its_row():
    long = Line("description: " + "word " * 1000, 2, row_id=1)
    chunks = chunk_lines([long], source_id="s", doc_name="a.csv", source_type="csv")
    assert len(chunks) > 1 and all(len(c.text) <= 2000 for c in chunks)
    assert {c.metadata.row_id for c in chunks} == {1}


def test_excel_table_rows_stand_alone_and_sheets_never_mix():
    lines = [Line("Title", 1, sheet="A"), Line("Note", 2, sheet="A"),
             Line("Plan: Pro", 4, row_id=1, sheet="A"), Line("Plan: Max", 5, row_id=2, sheet="A"),
             Line("Terms", 1, sheet="B")]
    assert [(c.text, c.metadata.sheet, c.metadata.line_start) for c in chunk(lines, "xlsx")] == [
        ("Title\nNote", "A", 1), ("Plan: Pro", "A", 4), ("Plan: Max", "A", 5), ("Terms", "B", 1)]
