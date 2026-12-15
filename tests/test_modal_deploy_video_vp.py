"""The video part of docs/modal-deploy.md names which VPs the storyclip audit measures.

The doc must say VP-1, VP-2, VP-3, VP-4, VP-7 and VP-8 are measured and
VP-5, VP-6 and VP-9 are not, with 8 audit checks, matching audit_rows.
"""
import re
import unittest
from pathlib import Path

from deploy import storyclip

REPO = Path(__file__).resolve().parents[1]
DOC = REPO / "docs" / "modal-deploy.md"
GOOD = dict(dur=34.0, w=1080, h=1920, fps=30.0, bit_rate=3486000,
            diffs=[12, 3, 3] * 22, mean_vol=-20.5)


def video_section():
    text = DOC.read_text(encoding="utf-8")
    head = "## The story as a video"
    assert head in text
    return text.split(head, 1)[1]


def measured_claims(section):
    measured, unmeasured = [], []
    for part in section.replace("\n", " ").split("."):
        if "measured by the storyclip audit" not in part:
            continue
        vps = [int(n) for n in re.findall(r"VP-(\d+)", part)]
        if "not measured" in part:
            unmeasured.extend(vps)
        else:
            measured.extend(vps)
    return measured, unmeasured


class VideoDocVpTests(unittest.TestCase):
    def test_audit_returns_eight_rows_with_only_the_expected_vps(self):
        rows = storyclip.audit_rows(**GOOD)
        self.assertEqual(len(rows), 8)
        vps = sorted({int(n) for name, _v, _w, _g in rows for n in re.findall(r"VP-(\d+)", name)})
        self.assertEqual(vps, [1, 2, 3, 4, 7, 8])

    def test_doc_states_eight_checks_and_names_measured_and_unmeasured_vps(self):
        section = video_section()
        self.assertIn("8 audit checks", section)
        measured, unmeasured = measured_claims(section)
        self.assertEqual(sorted(measured), [1, 2, 3, 4, 7, 8])
        self.assertEqual(sorted(unmeasured), [5, 6, 9])

    def test_doc_measured_set_matches_audit_rows(self):
        rows = storyclip.audit_rows(**GOOD)
        code_vps = sorted({int(n) for name, _v, _w, _g in rows for n in re.findall(r"VP-(\d+)", name)})
        measured, unmeasured = measured_claims(video_section())
        self.assertEqual(sorted(measured), code_vps)
        self.assertEqual([n for n in code_vps if n in unmeasured], [])
        self.assertEqual(sorted(set(measured) | set(unmeasured)), [1, 2, 3, 4, 5, 6, 7, 8, 9])


if __name__ == "__main__":
    unittest.main()
