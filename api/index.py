# Vercel کا انٹری پوائنٹ: پوری Flask ایپ یہیں سے چلتی ہے
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import app  # noqa: E402,F401
