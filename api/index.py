# Vercel کا انٹری پوائنٹ: پوری Flask ایپ یہیں سے چلتی ہے
import os
import sys
from urllib.parse import parse_qsl, urlencode, unquote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import app as flask_app  # noqa: E402


class RestorePath:
    """vercel.json ہر درخواست کو /api/index پر بھیجتا ہے اور اصل پتہ ?__path= میں دیتا ہے؛ یہاں اسے واپس لگاتے ہیں"""

    def __init__(self, wsgi):
        self.wsgi = wsgi

    def __call__(self, environ, start_response):
        pairs = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        orig = next((v for k, v in pairs if k == "__path"), None)
        if orig is not None:
            path = "/" + unquote(orig).lstrip("/")
            rest = [(k, v) for k, v in pairs if k != "__path"]
            environ["PATH_INFO"] = path
            environ["QUERY_STRING"] = urlencode(rest)
            environ["REQUEST_URI"] = path + ("?" + environ["QUERY_STRING"] if rest else "")
        return self.wsgi(environ, start_response)


app = RestorePath(flask_app)
