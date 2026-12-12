from pathlib import Path

from crew.app import ROOT
from test_demo import transcript


def test_every_line_of_the_readme_transcript_excerpt_is_in_the_real_output(tmp_path):
    readme = (ROOT / "README.md").read_text()
    block = readme.split("<!-- transcript-excerpt -->")[1].split("<!-- /transcript-excerpt -->")[0]
    excerpt = [l for l in block.split("```text\n")[1].split("```")[0].split("\n") if l.strip() and l.strip() != "..."]
    real = set(transcript(tmp_path / "x").split("\n"))
    missing = [l for l in excerpt if l not in real]
    assert excerpt and not missing, missing


def test_every_section_heading_the_readme_lists_is_printed(tmp_path):
    t = transcript(tmp_path / "x")
    for h in ("== SETUP", "== DAY 1, Monday 2031-03-10", "== DAY 2, Tuesday 2031-03-11", "-- owner types a goal at 15:30", "== SUMMARY"):
        assert h in t
