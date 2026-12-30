"""One foreground, locally approved WisdPi Remote session."""
import argparse
import asyncio
import getpass
import json
import os
import secrets
import sys
import time
import threading
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from aiortc import RTCPeerConnection, RTCConfiguration, RTCIceServer, RTCSessionDescription, VideoStreamTrack
from av import VideoFrame

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))


class Screen(VideoStreamTrack):
    def __init__(self, grabber, monitor):
        super().__init__()
        self.grabber, self.monitor = grabber, monitor
        self.last = 0

    async def recv(self):
        await asyncio.sleep(max(0, self.last + 1/15 - time.monotonic()))
        self.last = time.monotonic()
        pts, base = await self.next_timestamp()
        import numpy as np
        shot = np.asarray(self.grabber.grab(self.monitor))
        frame = VideoFrame.from_ndarray(shot, format="bgra")
        scale = min(1, 1920/frame.width, 1080/frame.height)
        frame = frame.reformat(int(frame.width*scale)//2*2, int(frame.height*scale)//2*2, "yuv420p")
        frame.pts, frame.time_base = pts, base
        return frame


def point(m, x, y):
    if not all(type(n) in (int, float) and 0 <= n <= 1 for n in (x,y)):
        raise ValueError("outside monitor")
    return (m["left"] + round(x*(m["width"]-1)), m["top"] + round(y*(m["height"]-1)))


class Inputs:
    def __init__(self, monitor):
        from pynput import keyboard, mouse
        self.m = monitor
        self.mouse, self.kb = mouse.Controller(), keyboard.Controller()
        self.buttons = [mouse.Button.left, mouse.Button.middle, mouse.Button.right]
        self.keys = {name: getattr(keyboard.Key, name) for name in
                     "enter backspace tab esc delete left right up down shift ctrl alt space home end".split()}
        self.held = set()

    def release(self):
        for device, key in list(self.held):
            try:
                device.release(key)
            except Exception:
                pass
        self.held.clear()

    def apply(self, msg):
        kind = msg["type"]
        if kind == "reset":
            return self.release()
        if kind in ("move", "button", "wheel"):
            self.mouse.position = point(self.m, msg["x"], msg["y"])
            if kind == "move":
                return
            if kind == "wheel":
                return self.mouse.scroll(0, 1 if msg["up"] else -1)
            if msg["button"] not in (0,1,2):
                return
            device, key = self.mouse, self.buttons[msg["button"]]
        elif kind == "key":
            name = msg["key"]
            key = name if len(name)==1 and name.isascii() and name.isprintable() else self.keys.get(name)
            if key is None:
                return
            device = self.kb
        else:
            return
        pair = (device,key)
        if msg["down"] is True:
            self.held.add(pair)
            device.press(key)
        elif pair in self.held:
            device.release(key)
            self.held.discard(pair)


def local_ip():
    import socket
    import ipaddress
    addresses = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))  # route lookup only
            addresses.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        addresses.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private and not ip.is_loopback and not ip.is_unspecified:
            return address
    return "127.0.0.1"


class TestPattern(VideoStreamTrack):
    async def recv(self):
        import numpy as np
        pts, base = await self.next_timestamp()
        image = np.zeros((360,640,3),dtype=np.uint8)
        for i,color in enumerate([(230,230,230),(240,200,50),(28,179,193),(50,131,235),(222,60,93)]):
            image[:320,i*128:(i+1)*128] = color
        x = int(pts/900)%600
        image[330:350,x:x+40]=255
        frame = VideoFrame.from_ndarray(image, format="rgb24")
        frame.pts, frame.time_base = pts, base
        return frame


async def local_server(room, lan=False):
    peers = {}
    async def index(request):
        return web.FileResponse(ROOT/"public"/"index.html")
    async def socket(request):
        if request.query.get("room") != room:
            raise web.HTTPForbidden()
        role = request.query.get("role")
        if role == "host" and request.remote != "127.0.0.1":
            raise web.HTTPForbidden()
        if role not in ("host","view") or role in peers or (role=="view" and "host" not in peers):
            raise web.HTTPConflict()
        peers[role] = ws = web.WebSocketResponse(max_msg_size=65536)
        other = "view" if role=="host" else "host"
        try:
            await ws.prepare(request)
            await ws.send_json({"type":"init","ice":[]})
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT and other in peers:
                    await peers[other].send_str(msg.data)
        finally:
            peers.pop(role,None)
            if other in peers:
                await peers[other].close()
        return ws
    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/signal", socket)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0" if lan else "127.0.0.1", 8765).start()
    return runner


async def approve(prompt):
    loop = asyncio.get_running_loop()
    result = loop.create_future()
    def read():
        try:
            value = input(prompt).strip()
        except EOFError:
            value = ""
        if not loop.is_closed():
            loop.call_soon_threadsafe(lambda: None if result.done() else result.set_result(value))
    threading.Thread(target=read, daemon=True).start()
    return await asyncio.wait_for(result, 120)


async def run(args, ui=None):
    room = secrets.token_urlsafe(32)
    runner = None
    headers = {}
    if args.server:
        u = urlsplit(args.server)
        if u.scheme != "https" or not u.hostname or u.username or u.path not in ("","/") or u.query or u.fragment:
            raise ValueError("Use a trusted HTTPS Worker origin")
        origin = "https://" + u.netloc
        headers["Authorization"] = "Bearer " + (getattr(args, "secret", None) or os.getenv("WISDPI_SECRET") or getpass.getpass("Worker HOST_SECRET: "))
    else:
        origin = "http://127.0.0.1:8765"
        runner = await local_server(room, getattr(args,"lan",False))
    pc = controls = capture = None
    done = asyncio.Event()
    try:
        async with aiohttp.ClientSession() as client, client.ws_connect(
                origin.replace("http","ws",1)+"/signal?role=host&room="+room, headers=headers) as ws:
            init = await ws.receive_json(timeout=20)
            ice = [RTCIceServer(**entry) for entry in init["ice"]]
            pc = RTCPeerConnection(RTCConfiguration(iceServers=ice))
            if not args.server and getattr(args, "lan", False):
                origin = "http://" + local_ip() + ":8765"
            if ui:
                ui.put(("link", origin+"/#"+room))
            print("Open once in the controller browser (expires in 5 min):", origin+"/#"+room, flush=True)
            offer = await ws.receive_json(timeout=300)
            if offer["type"] != "offer":
                raise ValueError("Invalid offer")
            import hashlib
            code = hashlib.sha256(offer["sdp"].encode()).hexdigest()[:10]
            if not args.server and offer.get("lanCode"):
                import re
                cert = re.search(r"^a=fingerprint:sha-256 ([A-Fa-f0-9:]+)\r?$",offer["sdp"],re.M)
                if not cert or len(cert[1])!=95:
                    return
                code = cert[1].replace(":","").lower()[:10]
            print("Only approve a browser you control.")
            if ui:
                reply = asyncio.get_running_loop().create_future()
                ui.put(("confirm", reply))
                entered = await asyncio.wait_for(reply, 120)
            else:
                entered = await approve("Type the matching browser code to allow " +
                    ("viewing" if args.view_only or args.demo else "keyboard/mouse control") + ": ")
            if not secrets.compare_digest(entered.encode(), code.encode()):
                if ui:
                    ui.put(("error", "验证码不匹配，已拒绝连接。"))
                return
                return
            if ws.closed:
                return
            if args.demo:
                track = TestPattern()
            else:
                if sys.platform.startswith("linux") and os.getenv("XDG_SESSION_TYPE")=="wayland":
                    raise RuntimeError("Ubuntu: use an Xorg session for this preview.")
                import mss
                capture = mss.mss()
                monitor = capture.monitors[1]
                track = Screen(capture, monitor)
                if not args.view_only:
                    controls = Inputs(monitor)

            @pc.on("connectionstatechange")
            def state():
                print("WebRTC:", pc.connectionState, flush=True)
                if pc.connectionState in ("failed","closed","disconnected"):
                    done.set()

            @pc.on("datachannel")
            def channel(dc):
                if dc.label != "input":
                    return dc.close()
                @dc.on("close")
                def closed():
                    done.set()
                @dc.on("message")
                def message(raw):
                    if not controls or done.is_set() or not isinstance(raw,str) or len(raw)>512:
                        return
                    try:
                        controls.apply(json.loads(raw))
                    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                        return

            await pc.setRemoteDescription(RTCSessionDescription(sdp=offer["sdp"],type="offer"))
            pc.addTrack(track)
            await pc.setLocalDescription(await pc.createAnswer())
            await ws.send_json({"type":"answer","sdp":pc.localDescription.sdp,"control":bool(controls),"demo":args.demo})
            if ui:
                ui.put(("active", bool(controls)))
            print("Sharing active. Press Ctrl+C here to stop.", flush=True)
            async def watch():
                async for _ in ws:
                    break
                done.set()
            watcher = asyncio.create_task(watch())
            try:
                await asyncio.wait_for(done.wait(), timeout=3600)
            finally:
                watcher.cancel()
    finally:
        done.set()
        if controls:
            controls.release()
        if pc:
            await pc.close()
        if capture:
            capture.close()
        if runner:
            await runner.cleanup()


if __name__ == "__main__":
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", help="Your own https://...workers.dev origin")
    parser.add_argument("--view-only", action="store_true")
    parser.add_argument("--demo", action="store_true", help="Synthetic green video, no desktop access")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--lan", action="store_true", help="Listen on all IPv4 interfaces. Trusted LAN only.")
    group.add_argument("--cloudflare",action="store_true",help="Log in and deploy a new personal Worker")
    args = parser.parse_args()
    if args.server and (args.lan or args.cloudflare):
        parser.error("Choose one connection mode.")
    if args.cloudflare:
        from cloud_setup import deploy
        if input("Open Wrangler OAuth and create a new public Worker in your account? [y/N] ").lower() != "y":
            sys.exit(0)
        args.server, args.secret = deploy(ROOT, print)
        print("Your Worker:", args.server)
        print("Save this private HOST_SECRET for --server in a password manager:", args.secret)
    try:
        asyncio.run(run(args))
    except (KeyboardInterrupt, EOFError, asyncio.TimeoutError):
        print("Session ended.")
