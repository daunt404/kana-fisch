# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Lets the tests find the code. Import this first."""
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent/'src'
sys.path.insert(0,str(SRC))
