import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import validate_concept_cache as v  # noqa: E402


def test_counts_supports_dict_and_list_entries():
    doc = {
        "stocks": {
            "a": {"name": "A", "concepts": [["x", "", ""]]},
            "b": {"name": "B", "concepts": []},
            "c": ["C", [["y", "", ""]]],
        }
    }
    assert v.counts(doc) == (3, 2)


def test_should_fallback_when_cache_is_worse():
    assert v.should_fallback((1000, 0), (5383, 5383))
    assert v.should_fallback((5383, 1), (5383, 5383))
    assert not v.should_fallback((5383, 5383), (5383, 5383))
    assert not v.should_fallback((5384, 5384), (5383, 5383))
