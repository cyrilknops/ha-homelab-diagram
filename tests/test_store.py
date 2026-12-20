"""The diagram files: names, versions, conflicts, trash."""

import json

import pytest

from custom_components.homelab_diagram.store import DiagramError, DiagramStore, slug, version_of

PROJECT = json.dumps({"schemaVersion": 3, "meta": {"title": "Thuis"}, "nodes": [{"kind": "title", "id": "t"}], "links": []})


def test_create_list_load(tmp_path):
    s = DiagramStore(tmp_path / "hd")
    v = s.create("thuis", PROJECT)
    assert [d.as_dict()["title"] for d in s.list()] == ["Thuis"]
    text, version = s.load("thuis")
    assert version == v == version_of(text)
    assert json.loads(text)["nodes"][0]["id"] == "t"
    assert text.endswith("\n") and "\n  " in text  # pretty, like a saved file
    assert s.create("leeg", title="Leeg") and json.loads(s.load("leeg")[0])["meta"]["title"] == "Leeg"


def test_save_refuses_an_old_version(tmp_path):
    s = DiagramStore(tmp_path)
    v1 = s.create("thuis", PROJECT)
    changed = json.dumps({**json.loads(PROJECT), "links": [{"id": "x"}]})
    v2, written = s.save("thuis", changed, v1)
    assert v2 != v1 and written
    with pytest.raises(DiagramError) as e:
        s.save("thuis", PROJECT, v1)  # made from v1, but the file is v2 now
    assert e.value.code == "conflict"
    assert s.save("thuis", changed, v2) == (v2, False)  # same content: no new version, nothing written
    assert s.save("thuis", changed, v1) == (v2, False)  # same content from an old version: no conflict
    v3, written = s.save("thuis", PROJECT)
    assert v3 != v2 and written  # without a version: last write wins


def test_bad_names_and_content(tmp_path):
    s = DiagramStore(tmp_path)
    for bad in ["../x", "Thuis", "", "a/b", "-x", "x" * 65]:
        with pytest.raises(DiagramError):
            s.create(bad, PROJECT)
    for bad in ["{", "[]", '{"foo": 1}', '{"nodes": 3}']:
        with pytest.raises(DiagramError) as e:
            s.create("ok", bad)
        assert e.value.code == "invalid_project"
    assert slug("Thuis lab 2!") == "thuis-lab-2" and slug("!!") == "diagram"


def test_rename_delete_to_trash(tmp_path):
    s = DiagramStore(tmp_path)
    s.create("a", PROJECT)
    s.create("b", PROJECT)
    with pytest.raises(DiagramError) as e:
        s.rename("a", "b")
    assert e.value.code == "exists"
    assert s.rename("a", "c") == "c"
    moved = s.delete("c")
    assert moved.startswith(".trash/c-") and (tmp_path / moved).exists()
    assert [d.name for d in s.list()] == ["b"]
    with pytest.raises(DiagramError) as e:
        s.load("c")
    assert e.value.code == "not_found"


def test_a_broken_file_still_lists(tmp_path):
    s = DiagramStore(tmp_path)
    (tmp_path / "kapot.homelab.json").write_text("{", encoding="utf-8")
    assert s.list()[0].title == "kapot (not a valid project)"
