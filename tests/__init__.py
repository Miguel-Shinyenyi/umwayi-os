"""The tests assert the exact prompt a helper gets, so the orientation of umwayi/orient.py (G-0338) is off here. The tests of
orient turn it on again by name."""
import os

os.environ.setdefault("UMWAYI_ORIENT", "0")
os.environ.setdefault("UMWAYI_PRIOR_ART", "0")  # G-0395: the tests that make plans carry no prior_art line; the tests of the check turn it on by name
os.environ.setdefault("UMWAYI_RESEARCH", "0")  # G-0657: answers need a Sources line only where the tests of the check turn it on by name
