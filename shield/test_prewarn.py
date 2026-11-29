"""python -m shield.test_prewarn   No network, no simulator."""
from . import prewarn
from .test_rules import rack


def test_warns_only_on_positive_presence():
    # W-00: a person positively seen in a rack gets the way out lit before anything burns
    assert prewarn.presence_warning(rack("occupied"), "both") == [
        ("evac_light", 1, "W-00 person in rack 1: way out lit before any hazard"),
        ("alarm", 1, "W-00 person in rack 1: way out lit before any hazard")]
    assert [a for a, _, _ in prewarn.presence_warning(rack("occupied"), "light")] == ["evac_light"]
    # unknown is not presence: a stale sensor must not keep the whole plant in lockdown
    assert prewarn.presence_warning(rack("unknown"), "both") == []
    assert prewarn.presence_warning(rack("empty"), "both") == []
    assert prewarn.presence_warning(rack("occupied"), "off") == []


def test_never_resends_what_is_on_and_only_warns():
    assert prewarn.presence_warning(rack("occupied", alarm=1.0, evac_light=1.0), "both") == []
    assert [a for a, _, _ in prewarn.presence_warning(rack("occupied", evac_light=1.0), "both")] == ["alarm"]
    # D0 whitelist: this function can only ever switch alarm and evac_light ON
    for occ in ("occupied", "unknown", "empty"):
        for mode in ("both", "light"):
            assert all(a in ("alarm", "evac_light") and v == 1 for a, v, _ in prewarn.presence_warning(rack(occ), mode))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
