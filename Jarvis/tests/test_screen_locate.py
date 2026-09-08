"""tools.screen_locate — parser, coordinate scaling, and SCREEN_TOOLS_SPEC
schema conformance. The VLM is injected (chat_fn); no model is called.

Run: python -m tests.test_screen_locate   (from the Jarvis/ dir)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import screen_locate as sl


def _assert_spec(result, res_w, res_h):
    assert set(result) == {"elements", "window", "resolution"}, result.keys()
    assert result["resolution"] == [res_w, res_h]
    assert isinstance(result["window"], str)
    ids = set()
    for e in result["elements"]:
        assert set(e) == {"id", "label", "bbox", "conf"}, e
        assert e["id"] not in ids, "ids must be unique"
        ids.add(e["id"])
        x1, y1, x2, y2 = e["bbox"]
        assert 0 <= x1 < x2 <= res_w, e["bbox"]
        assert 0 <= y1 < y2 <= res_h, e["bbox"]
        assert 0.0 <= e["conf"] <= 1.0


def test_parse_reply_json():
    out = sl.parse_reply('[{"label":"Play","bbox":[1,2,3,4],"conf":0.9}]')
    assert out == [{"label": "Play", "box": [1, 2, 3, 4], "conf": 0.9}]
    print("ok parse_reply_json")


def test_parse_reply_regex_fallback():
    # not valid top-level JSON, but boxes/labels are recoverable
    reply = 'here: "label": "Next" then "bbox": [10, 20, 30, 40] ok'
    out = sl.parse_reply(reply)
    assert out and out[0]["label"] == "Next" and out[0]["box"] == [10, 20, 30, 40]
    print("ok parse_reply_regex_fallback")


def test_parse_conf_coercion_and_garbage():
    # 0-100 conf coerced to 0-1; total garbage -> empty
    out = sl.parse_reply('[{"label":"X","bbox":[0,0,1,1],"conf":95}]')
    assert out[0]["conf"] == 0.95
    assert sl.parse_reply("total nonsense no boxes here") == []
    print("ok parse_conf_coercion_and_garbage")


def test_scale_box_clamps_and_orders():
    # grid 1000x800 -> res 1920x1080; reversed corners + overflow
    b = sl.scale_box([200, 100, 100, 50], 1000, 800, 1920, 1080)
    assert b[0] < b[2] and b[1] < b[3]
    assert 0 <= b[0] and b[2] <= 1920 and b[3] <= 1080
    # a degenerate zero-width box still yields x1<x2
    z = sl.scale_box([10, 10, 10, 10], 100, 100, 100, 100)
    assert z[0] < z[2] and z[1] < z[3]
    print("ok scale_box_clamps_and_orders")


def test_ground_spec_conformance():
    reply = ('[{"label":"image","bbox":[0,0,1000,800]},'
             '{"label":"Play","bbox":[100,400,150,440],"conf":0.9},'
             '{"label":"Next","bbox":[200,400,250,440],"conf":0.8}]')
    els = sl.ground("nofile.png", "controls", resolution=(1920, 1080),
                    chat_fn=lambda m, i, p: reply)
    # anchor 1000x800 -> res 1920x1080: 100*1.92=192, 400/800*1080=540
    assert els[0]["bbox"] == [192, 540, 288, 594], els[0]
    assert [e["id"] for e in els] == ["el_1", "el_2"]
    result = {"elements": els, "window": "Music", "resolution": [1920, 1080]}
    _assert_spec(result, 1920, 1080)
    print("ok ground_spec_conformance")


def test_ground_honest_miss():
    # only the anchor comes back -> no guessed element
    els = sl.ground("x.png", "ghost", resolution=(1920, 1080),
                    chat_fn=lambda m, i, p: '[{"label":"image","bbox":[0,0,100,100]}]')
    assert els == []
    # a null-box target is also dropped, not fabricated
    els2 = sl.ground("x.png", "ghost", resolution=(1920, 1080),
                     chat_fn=lambda m, i, p: '[{"label":"Ghost","bbox":null}]')
    assert els2 == []
    print("ok ground_honest_miss")


def test_locate_returns_spec_dict():
    # monkeypatch the screenshot so no real capture happens
    from tools import screen as screen_mod
    orig = screen_mod._take_screenshot_ex
    screen_mod._take_screenshot_ex = lambda: (Path("nofile.png"),
                                              {"left": 0, "top": 0,
                                               "width": 1920, "height": 1080})
    try:
        reply = '[{"label":"image","bbox":[0,0,1920,1080]},{"label":"OK","bbox":[10,10,60,40],"conf":0.7}]'
        result = sl.locate("ok button", chat_fn=lambda m, i, p: reply)
        _assert_spec(result, 1920, 1080)
        assert result["elements"][0]["label"] == "OK"
    finally:
        screen_mod._take_screenshot_ex = orig
    print("ok locate_returns_spec_dict")


_TESTS = [test_parse_reply_json, test_parse_reply_regex_fallback,
          test_parse_conf_coercion_and_garbage, test_scale_box_clamps_and_orders,
          test_ground_spec_conformance, test_ground_honest_miss,
          test_locate_returns_spec_dict]


if __name__ == "__main__":
    fails = 0
    for t in _TESTS:
        try:
            t()
        except Exception as e:  # noqa: BLE001
            fails += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(_TESTS) - fails}/{len(_TESTS)} passed")
    sys.exit(1 if fails else 0)
