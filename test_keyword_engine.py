"""Run with:  python -m pytest -q     (pip install pytest)"""
from keyword_engine import extract_keywords, normalize_detection, _boilerplate_penalty


def det(y, text, x=100, w=400, h=40, conf=0.9):
    return (x, y, x + w, y + h, text, conf)


def test_title_starting_with_honorific_letters_is_kept():
    # Regression: "Drive" used to become "ive", "Tsunami" -> "unami".
    for title in ("Drive Your Dreams", "Tsunami", "Professional English"):
        assert normalize_detection(det(0, title)).text == title


def test_real_honorifics_are_still_removed():
    assert normalize_detection(det(0, "PGS.TS.BS. Le Hoang")).text == "Le Hoang"
    assert normalize_detection(det(0, "TS.Nguyen Van A")).text == "Nguyen Van A"


def test_boilerplate_matches_whole_words_only():
    assert _boilerplate_penalty("Nhận dạng mẫu") == 0.0      # not "nhan dan"
    assert _boilerplate_penalty("Nhà xuất bản Kim Đồng") > 0
    assert _boilerplate_penalty("https://example.com") > 0


def test_same_line_fragments_are_merged():
    r = extract_keywords([det(100, "Đắc nhân", w=200), det(100, "tâm", x=330, w=100)], 800, 1200)
    assert any(g["text"] == "Đắc nhân tâm" for g in r["groups"])


def test_labelled_author_and_title():
    dets = [det(150, "Đắc nhân tâm", h=120, conf=0.95),
            det(900, "Tác giả: Dale Carnegie", h=40)]
    r = extract_keywords(dets, 800, 1200)
    assert "Dale Carnegie" in r["authors"]
    assert "Đắc nhân tâm" in r["title"]
    assert r["query"].startswith("Đắc nhân tâm")


def test_empty_input():
    r = extract_keywords([], 800, 1200)
    assert r["query"] == "" and r["groups"] == []
