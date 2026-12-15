"""The web image's nginx must pass large API responses through intact.

2026-12-15, first phone check on the host: the admin feed (/api/debug/feed/<user>,
~15 MB of JSON, #436) was buffered to nginx's temp files on the 32 MB /tmp
tmpfs; two concurrent loads filled it, `pwritev() has written only 4096 of 8192`,
and the browser got a truncated body (ERR_HTTP2_PROTOCOL_ERROR). The proxy now
streams (no temp files) and gzips JSON.
"""

import re
from pathlib import Path

CONF = Path(__file__).resolve().parents[2] / "frontend" / "nginx" / "default.conf"


def _api_block() -> str:
    text = CONF.read_text(encoding="utf-8")
    match = re.search(r"location /api/ \{(.*?)\n    \}", text, re.S)
    assert match, "no location /api/ block"
    return match.group(1)


def test_api_responses_never_spill_to_the_small_tmpfs():
    assert re.search(r"^\s*proxy_max_temp_file_size 0;", _api_block(), re.M)


def test_api_json_is_compressed():
    block = _api_block()
    assert re.search(r"^\s*gzip on;", block, re.M)
    assert re.search(r"^\s*gzip_proxied any;", block, re.M)
    assert re.search(r"^\s*gzip_types [^;]*application/json", block, re.M)
