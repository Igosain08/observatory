import json
import subprocess
import sys

from observatory import state as st


def test_read_missing_is_blank(tmp_path):
    s = st.read_state(str(tmp_path), "api")
    assert s["agent"] == "api"
    assert s["state"] is None
    assert s["reads"] == {} and s["fails"] == {}
    assert s["relay"]["phase"] == "none" and s["relay"]["count"] == 0


def test_blank_states_do_not_share_dicts(tmp_path):
    a = st.read_state(str(tmp_path), "a")
    a["reads"]["x"] = 1
    a["relay"]["count"] = 5
    b = st.read_state(str(tmp_path), "b")
    assert b["reads"] == {} and b["relay"]["count"] == 0


def test_update_writes_and_leaves_no_temp_files(tmp_path):
    out = st.update_state(str(tmp_path), "api", lambda s: s.update(state="busy"))
    assert out["state"] == "busy"
    assert st.read_state(str(tmp_path), "api")["state"] == "busy"
    names = sorted(p.name for p in (tmp_path / "agents").iterdir())
    assert names == ["api.json", "api.lock"]


def test_update_returning_false_writes_nothing(tmp_path):
    st.update_state(str(tmp_path), "api", lambda s: False)
    assert not (tmp_path / "agents" / "api.json").exists()


def test_partial_file_merges_with_blank(tmp_path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "api.json").write_text(
        json.dumps({"state": "idle", "relay": {"count": 2}})
    )
    s = st.read_state(str(tmp_path), "api")
    assert s["state"] == "idle"
    assert s["relay"] == {**st.BLANK["relay"], "count": 2}
    assert s["ctx_tokens"] is None


def test_concurrent_updates_lose_nothing(tmp_path):
    """Several processes increment the same counter; the lock keeps every update."""
    script = (
        "import sys\n"
        "from observatory import state as st\n"
        "def inc(s):\n"
        "    s['reads']['f'] = s['reads'].get('f', 0) + 1\n"
        "for _ in range(50):\n"
        "    st.update_state(sys.argv[1], 'api', inc)\n"
    )
    procs = [
        subprocess.Popen([sys.executable, "-c", script, str(tmp_path)]) for _ in range(6)
    ]
    assert all(p.wait(timeout=60) == 0 for p in procs)
    assert st.read_state(str(tmp_path), "api")["reads"]["f"] == 300


def test_events_append_and_read(tmp_path):
    st.append_event(str(tmp_path), "api", "cleared")
    st.append_event(str(tmp_path), "ui", "relay_start", id="3f9a", tokens_before=153418)
    with open(tmp_path / "events.jsonl", "a") as f:
        f.write("{broken\n")
    evs = st.read_events(str(tmp_path))
    assert [e["event"] for e in evs] == ["cleared", "relay_start"]
    assert evs[1]["agent"] == "ui" and evs[1]["tokens_before"] == 153418
    assert evs[0]["ts"].endswith("Z")


def test_read_events_missing_file(tmp_path):
    assert st.read_events(str(tmp_path)) == []
