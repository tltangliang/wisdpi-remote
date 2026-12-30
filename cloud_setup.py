"""Run Cloudflare's browser OAuth in Wrangler. No Cloudflare token enters the viewer."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile


def deploy(root, notify):
    env = dict(os.environ, NO_COLOR="1", WRANGLER_SEND_METRICS="false")
    if sys.platform == "darwin":
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH","")
    for name in ("CLOUDFLARE_API_TOKEN","CLOUDFLARE_API_KEY","CF_API_KEY","CF_API_TOKEN",
                 "CLOUDFLARE_EMAIL","CF_EMAIL","HOST_SECRET"):
        env.pop(name,None)
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"]=env["LD_LIBRARY_PATH_ORIG"]
    else:
        env.pop("LD_LIBRARY_PATH",None)
    npx = shutil.which("npx",path=env.get("PATH"))
    if not npx:
        raise RuntimeError("请先安装 Node.js 24 LTS（含 npx），再重新启动应用。")
    name = "wisdpi-remote-" + secrets.token_hex(5)
    key = secrets.token_urlsafe(36)
    with tempfile.TemporaryDirectory(prefix="wisdpi-") as folder:
        path = Path(folder)
        def invoke(*args):
            result = subprocess.run([npx,"--yes","wrangler@4",*args],cwd=path,
                                    env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT,timeout=240)
            out = result.stdout.decode("utf-8","replace")
            if result.returncode:
                if "multiple accounts" in out.lower():
                    raise RuntimeError("多个账户，请设置 CLOUDFLARE_ACCOUNT_ID 后重试。")
                raise RuntimeError("Wrangler " + args[0] + " 失败。请检查 Node.js、授权和 workers.dev 子域名。")
            return out
        notify("正在启动 Wrangler，请在浏览器登录并授权 Cloudflare。")
        invoke("login")
        notify("已完成登录，正在部署 " + name + " …")
        config = json.loads((root/"wrangler.jsonc").read_text(encoding="utf-8"))
        config.update(name=name, workers_dev=True)
        (path/"wrangler.jsonc").write_text(json.dumps(config),encoding="utf-8")
        shutil.copyfile(root/"worker.mjs",path/"worker.mjs")
        (path/"public").mkdir()
        shutil.copyfile(root/"public/index.html",path/"public/index.html")
        (path/"secret.json").write_text(json.dumps({"HOST_SECRET":key}),encoding="utf-8")
        out = invoke("deploy","--secrets-file","secret.json")
        url = re.search(r"https://"+name+r"\.[a-z0-9-]+\.workers\.dev\b",out)
        if not url:
            raise RuntimeError("未识别地址，请在 Cloudflare 检查 " + name + "，重新设置 HOST_SECRET 后手动连接。")
        return url[0], key
