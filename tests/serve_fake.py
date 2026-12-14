"""Dev helper: the real main.py server with FAKE engines (no GPU / network / Gemini) - to click through the page. python tests/serve_fake.py <tmpdir>"""
import os, sys, tempfile
from pathlib import Path
tmp = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()); tmp.mkdir(exist_ok=True)
os.environ["MEDIASTUDIO_HOME"] = str(tmp / "home")
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
import normal.preflight as PF
PF.run = lambda *a, **k: [("ok", "fake engines"), ("warn", "demo warning")]
import main as M
from test_premium import BFake
def prep(src):
    out = Path(src).with_name("prep.wav"); out.write_bytes(b"w" * 3000); return {"wav": str(out), "warnings": []}
app = M.App(make_services=lambda mode, o: BFake(), prepare_reference=prep)
from http.server import ThreadingHTTPServer
srv = ThreadingHTTPServer(("127.0.0.1", 0), M.make_handler(app))
print(srv.server_address[1], flush=True)
srv.serve_forever()
