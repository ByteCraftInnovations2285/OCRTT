OCR project update (v2)
=======================
keyword_engine.py  - same algorithm, restructured (dataclass + scipy grouping), ~50 lines shorter,
                     dead code removed, constants moved to the top.
ocr_engine.py      - removed unused similar() and SequenceMatcher import. Nothing else changed.
requirements.txt   - added scipy (already installed by EasyOCR; listed so the dependency is explicit).
test_keyword_engine.py - 6 small tests. Run: pip install pytest, then: python -m pytest -q

Two bug fixes (the only behavior changes):
1. Honorific prefix regex had no word boundary: "Drive" -> "ive", "Tsunami" -> "unami".
2. Boilerplate check was a substring match: "nhận dạng" / "nhân danh" were penalized as "nhân dân".

main.py, static/, run.bat are unchanged.
