"""The tests assert the exact prompt a helper gets, so the orientation of umwayi/orient.py (G-0338) is off here. The tests of
orient turn it on again by name."""
import os

os.environ.setdefault("UMWAYI_ORIENT", "0")
