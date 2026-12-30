"""Real local WebRTC round trip without capturing a desktop."""
import asyncio
import hashlib
from unittest.mock import patch
from argparse import Namespace
from host import run, point, aiohttp, RTCPeerConnection, RTCConfiguration, RTCSessionDescription


async def smoke():
    m = dict(left=-100,top=0,width=100,height=50)
    assert point(m,1,1)==(-1,49)
    with patch("host.secrets.token_urlsafe", return_value="test-room"), patch("builtins.input") as confirm:
        task = asyncio.create_task(run(Namespace(server=None,demo=True,view_only=True)))
        pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        pc.addTransceiver("video",direction="recvonly")
        dc = pc.createDataChannel("input")
        track = asyncio.get_running_loop().create_future()
        pc.on("track", track.set_result)
        try:
            await pc.setLocalDescription(await pc.createOffer())
            sdp=pc.localDescription.sdp
            confirm.return_value=hashlib.sha256(sdp.encode()).hexdigest()[:10]
            async with aiohttp.ClientSession() as client:
                for _ in range(100):
                    try:
                        ws=await client.ws_connect("http://127.0.0.1:8765/signal?room=test-room&role=view")
                        break
                    except aiohttp.ClientError:
                        await asyncio.sleep(.05)
                else:
                    raise RuntimeError("no host")
                assert (await ws.receive_json())["type"]=="init"
                await ws.send_json(dict(type="offer",sdp=sdp))
                answer=await ws.receive_json()
                assert not answer["control"]
                await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"],type="answer"))
                frame=await (await track).recv()
                assert frame.width>0
                while dc.readyState!="open":
                    await asyncio.sleep(.05)
                await ws.close()
                await task
                print("PASS: loopback video, data channel, teardown")
        finally:
            await pc.close()
            task.cancel()


async def main():
    await asyncio.wait_for(smoke(),30)


asyncio.run(main())
