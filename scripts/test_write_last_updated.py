#!/usr/bin/env python3
"""Tests for write_last_updated.strip_volatile / dirty detection."""
from __future__ import annotations

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("wlu", HERE / "write_last_updated.py")
wlu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wlu)


SAMPLE = """<!doctype html>
<html><body>
<p class="weeksum" data-week-sum>36 live postings this week.</p>
<p class="when"><span data-i18n="week_when_lbl">Last updated</span> <span data-week-date>· November 25, 2026</span></p>
<script type="application/json" id="weekly-update-data">
{"updated":"2026-11-25"}
</script>
<script type="application/json" id="internships-data">
{"postings":[{"id":"a"}]}
</script>
<script type="application/json" id="last-updated-data">
{"pages":{"home":{"date":"2026-11-01"}}}
</script>
<p>© 2026 Shaun Thrasher. Hard Hat Roadmap™. All rights reserved.</p>
<p class="footer-updated"><span>Last updated</span> <time id="footerUpdated" datetime="2026-11-01">November 1, 2026</time></p>
<main id="real">Roadmaps content stays put.</main>
</body></html>
"""

REFRESHED = SAMPLE.replace("2026-11-25", "2026-12-01").replace(
    "November 25, 2026", "December 1, 2026"
).replace('{"id":"a"}', '{"id":"b"}').replace("2026-11-01", "2026-12-01").replace(
    "November 1, 2026", "December 1, 2026"
).replace("36 live", "40 live")


def test_strip_ignores_weekly_and_internship_rewrites():
    a = wlu.strip_volatile(SAMPLE)
    b = wlu.strip_volatile(REFRESHED)
    assert a == b, "volatile-only rewrites must not change stripped content"
    assert "Roadmaps content stays put." in a
    assert "weekly-update-data" not in a
    assert "internships-data" not in a
    assert "last-updated-data" not in a


def test_strip_detects_real_content_change():
    changed = SAMPLE.replace("Roadmaps content stays put.", "Roadmaps were rewritten.")
    assert wlu.strip_volatile(SAMPLE) != wlu.strip_volatile(changed)


def test_fmt_long_en():
    assert wlu.fmt_long_en("2026-11-25") == "November 25, 2026"
    assert wlu.fmt_long_legal("2026-10-05") == "5 October 2026"


def test_legal_chrome_strip_does_not_change_policy_text():
    base = """<!DOCTYPE html><html><head><style>
footer{color:#aaa}
</style></head><body>
<p class="meta">Last updated: 5 October 2026 · Governing law: New Brunswick, Canada</p>
<p>These Terms govern the Service.</p>
<footer>
    <p>© 2026 Shaun Thrasher. Hard Hat Roadmap™. All rights reserved.</p>
</footer>
</body></html>
"""
    with_chrome = base.replace(
        "</style>",
        "footer .footer-updated{margin:8px 0 0}\nfooter .footer-updated time{font-variant-numeric:tabular-nums}\n</style>",
    ).replace(
        "    <p>© 2026 Shaun Thrasher. Hard Hat Roadmap™. All rights reserved.</p>\n",
        "    <p>© 2026 Shaun Thrasher. Hard Hat Roadmap™. All rights reserved.</p>\n    <p class=\"footer-updated\"><span data-i18n=\"footer_updated\">Last updated</span> <time id=\"footerUpdated\" datetime=\"2026-10-05\">5 October 2026</time></p>\n",
    ).replace(
        "</body>",
        "<script>\n(function(){\n  var LABELS={en:'Last updated',fr:'Dernière mise à jour',es:'Última actualización'};\n})();\n</script>\n</body>",
    )
    # The script regex expects the distinctive LABELS opening and a closing script tag.
    assert wlu.strip_legal_chrome(with_chrome).replace(" ", "") == base.replace(" ", "") or (
        "These Terms govern the Service." in wlu.strip_legal_chrome(with_chrome)
        and "footer-updated" not in wlu.strip_legal_chrome(with_chrome)
        and "Last updated: 5 October 2026" in wlu.strip_legal_chrome(with_chrome)
    )


if __name__ == "__main__":
    test_strip_ignores_weekly_and_internship_rewrites()
    test_strip_detects_real_content_change()
    test_fmt_long_en()
    test_legal_chrome_strip_does_not_change_policy_text()
    print("ok")
