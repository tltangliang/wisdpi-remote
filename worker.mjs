// The room id is a 256-bit, single-session capability. Never log requests.
export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const room = url.searchParams.get('room')
    const role = url.searchParams.get('role')
    if (url.pathname !== '/signal' || req.headers.get('Upgrade')?.toLowerCase() !== 'websocket')
      return new Response('Expected WebSocket', {status: 400})
    if (!/^[A-Za-z0-9_-]{43}$/.test(room) || !['host','view'].includes(role))
      return new Response('Invalid session', {status: 400})
    if (role === 'host') {
      if (!env.HOST_SECRET || env.HOST_SECRET.length < 32 ||
          req.headers.get('Authorization') !== 'Bearer ' + env.HOST_SECRET)
        return new Response('Host authentication failed', {status: 403})
    } else if (req.headers.get('Origin') !== url.origin) {
      return new Response('Wrong origin', {status: 403})
    }
    return env.ROOMS.get(env.ROOMS.idFromName(room)).fetch(req)
  }
}

export async function iceServers(env) {
  const ice = [{urls:'stun:stun.cloudflare.com:3478'}]
  if (!env.TURN_ID || !env.TURN_SECRET) return ice
  const res = await fetch('https://rtc.live.cloudflare.com/v1/turn/keys/' +
    encodeURIComponent(env.TURN_ID) + '/credentials/generate-ice-servers', {
    method:'POST', headers:{Authorization:'Bearer '+env.TURN_SECRET,'Content-Type':'application/json'},
    body:JSON.stringify({ttl:4200})
  })
  if (!res.ok) throw Error('TURN unavailable')
  const data = await res.json()
  for (const s of [data.iceServers].flat()) {
    const urls = [s.urls].flat().filter(u=>/^turns?:/.test(u) && !u.includes(':53?'))
    if (urls.length) ice.push({urls,username:s.username,credential:s.credential})
  }
  if (ice.length === 1) throw Error('Missing relay configuration')
  return ice
}

export class Room {
  constructor(ctx,env) { this.ctx=ctx; this.env=env }
  async fetch(req) {
    const role = new URL(req.url).searchParams.get('role')
    const host = this.ctx.getWebSockets('host')[0]
    if (this.ctx.getWebSockets(role).length || (role==='view' && !host))
      return new Response('Unavailable', {status:409})
    const [client,server] = Object.values(new WebSocketPair())
    this.ctx.acceptWebSocket(server,[role])
    server.serializeAttachment({role,sent:false,expires:Date.now()+300000})
    try {
      const ice = await iceServers(this.env)
      server.send(JSON.stringify({type:'init',ice}))
    } catch {
      this.end()
      return new Response('Check TURN credentials', {status:502})
    }
    return new Response(null,{status:101,webSocket:client})
  }
  webSocketMessage(ws,raw) {
    const meta=ws.deserializeAttachment()
    const viewer=meta.role==='view'
    const dest=this.ctx.getWebSockets(viewer?'host':'view')[0]
    try {
      if (!dest || meta.sent || Date.now()>meta.expires || typeof raw!=='string' || raw.length>65536)
        return this.end()
      const msg=JSON.parse(raw)
      if (msg.type!==(viewer?'offer':'answer') || typeof msg.sdp!=='string') return this.end()
      ws.serializeAttachment({...meta,sent:true})
      dest.send(raw)
    } catch { this.end() }
  }
  webSocketClose() { this.end() }
  webSocketError() { this.end() }
  end() {
    for (const ws of this.ctx.getWebSockets()) ws.close(1000,'Session ended')
  }
}
