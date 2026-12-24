"""Tests for the rule-based score, the hybrid score and the session database."""
import pytest

import config
import database
import hybrid_engine
from symbolic_engine import symbolic_score

GOOD = ("Recursion is when a function calls itself. It needs a base case as a stopping condition, "
        "and every call adds a frame to the call stack, which is different from a loop or iteration.")


# ---------- rule-based score ----------

def test_strong_answer_scores_higher_than_weak_answer():
    good, _, _ = symbolic_score(GOOD, "recursion")
    weak, _, _ = symbolic_score("it is a function", "recursion")
    assert good > weak
    assert 0 <= weak <= good <= config.RULE_MAX


def test_strong_answer_covers_every_cluster():
    _, reasons, missing = symbolic_score(GOOD, "recursion")
    assert any("4/4 concept clusters" in r for r in reasons)
    assert "base case" not in missing


def test_uncertainty_phrase_lowers_the_score():
    base, _, _ = symbolic_score("recursion uses a base case and the call stack", "recursion")
    unsure, reasons, _ = symbolic_score("i don't know, recursion uses a base case and the call stack", "recursion")
    assert unsure < base
    assert any("uncertainty" in r for r in reasons)


def test_empty_answer_scores_zero():
    score, reasons, _ = symbolic_score("", "recursion")
    assert score == 0
    assert "No response submitted" in reasons


def test_unknown_topic_still_scores_length_only():
    score, _, missing = symbolic_score("word " * 25, "astrophysics")
    assert missing == []
    assert score == pytest.approx(config.W3_LENGTH * config.RULE_MAX)


def test_topic_lookup_ignores_case_and_spaces():
    assert config.get_all_keywords("  Recursion ") == config.get_all_keywords("recursion")
    assert config.get_topic_clusters("unknown") == []


def test_question_falls_back_to_the_bank_without_an_api_key(monkeypatch):
    monkeypatch.setattr(config, "groq_client", None)
    assert config.generate_question("sorting") in config.QUESTION_BANK["sorting"]
    assert config.generate_question("graphs") == "Explain the concept of 'graphs' in one sentence."


# ---------- hybrid score (ML part replaced by a fixed fake model) ----------

class _FakeVectorizer:
    def transform(self, texts):
        return texts


class _FakeModel:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, _):
        return [[self.p]]  # the engine uses the top class probability


@pytest.mark.parametrize("p,answer,expected", [
    (1.0, GOOD, "Engaged"),
    (0.5, GOOD, "Partially Engaged"),
    (0.3, "idk", "Disengaged"),
])
def test_hybrid_score_and_status(monkeypatch, p, answer, expected):
    monkeypatch.setattr(hybrid_engine, "_model", _FakeModel(p))
    monkeypatch.setattr(hybrid_engine, "_vectorizer", _FakeVectorizer())
    score, status, reasons, _ = hybrid_engine.evaluate_response(answer, "recursion")[:4]
    assert 0 <= score <= 100
    assert status == expected


def test_hybrid_score_is_capped_at_100(monkeypatch):
    monkeypatch.setattr(hybrid_engine, "_model", _FakeModel(1.0))
    monkeypatch.setattr(hybrid_engine, "_vectorizer", _FakeVectorizer())
    score = hybrid_engine.evaluate_response(GOOD * 3, "recursion")[0]
    assert score <= 100


# ---------- database ----------

@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    database.init_db()
    database.create_session("ABC123", "T001", "recursion", "Explain recursion.", 75, "2026-01-01T10:00:00")
    return database


def test_session_round_trip(db):
    assert db.session_exists("ABC123")
    assert not db.session_exists("NOPE00")
    s = db.get_session("ABC123")
    assert s["topic"] == "recursion" and s["is_active"] == 1
    db.deactivate_session("ABC123")
    assert db.get_session("ABC123")["is_active"] == 0
    assert [x["session_code"] for x in db.get_teacher_sessions("T001")] == ["ABC123"]


def test_a_student_can_submit_only_once(db):
    ok, _ = db.insert_submission("ABC123", "Asha", "answer", 80.0, "Engaged", "", "", "2026-01-01T10:01:00")
    again, msg = db.insert_submission("ABC123", "Asha", "answer 2", 90.0, "Engaged", "", "", "2026-01-01T10:02:00")
    assert ok and not again
    assert "Already submitted" in msg
    assert len(db.get_submissions("ABC123")) == 1


def test_session_summary_counts_and_stats(db):
    rows = [("A", 80.0, "Engaged"), ("B", 60.0, "Partially Engaged"), ("C", 20.0, "Disengaged"), ("D", 40.0, "Disengaged")]
    for i, (name, score, status) in enumerate(rows):
        db.insert_submission("ABC123", name, "x", score, status, "", "", f"2026-01-01T10:0{i}:00")
    s = db.get_session_summary("ABC123")
    assert (s["total"], s["engaged"], s["partial"], s["disengaged"], s["present"]) == (4, 1, 1, 2, 2)
    assert s["engagement_rate"] == 50.0
    assert s["mean_score"] == 50.0
    assert s["std_score"] == pytest.approx(22.36, abs=0.01)


def test_empty_session_summary_is_all_zero(db):
    s = db.get_session_summary("ABC123")
    assert s["total"] == 0 and s["mean_score"] == 0.0 and s["engagement_rate"] == 0.0
