from unittest.mock import patch
from pathlib import Path
import json
import subprocess
from cloud_setup import deploy

calls = []
def fake(cmd, **opts):
    calls.append(cmd[3])
    result = b""
    if cmd[3] == "deploy":
        root = Path(opts["cwd"])
        name = json.loads((root/"wrangler.jsonc").read_text())["name"]
        assert (root/"public/index.html").is_file()
        assert (root/"worker.mjs").is_file()
        assert len(json.loads((root/"secret.json").read_text())["HOST_SECRET"]) >= 32
        result = ("https://"+name+".personal.workers.dev").encode()
    return subprocess.CompletedProcess(cmd,0,stdout=result)

with patch("cloud_setup.shutil.which",return_value="npx"),patch("cloud_setup.subprocess.run",fake):
    url,key = deploy(Path.cwd(),lambda message: None)
    assert calls == ["login","deploy"] and url.endswith(".personal.workers.dev") and len(key)>=32
