import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {Script} from 'node:vm'
import worker,{Room,iceServers} from './worker.mjs'
test('viewer parses',()=>new Script(readFileSync('public/index.html','utf8').split('<script type="module">')[1].split('</script>')[0]))
test('reject unauthorized host and cross-origin browser',async()=>{
 for(const role of ['host','view']){
 const r=await worker.fetch(new Request('https://test/signal?role='+role+'&room='+'z'.repeat(43),{headers:{Upgrade:'websocket'}}),{HOST_SECRET:'a'.repeat(32)})
 assert.equal(r.status,403)
 }
})
test('offer sent once and replay rejected',()=>{
 let sent=[],closed=false,meta={role:'view',expires:Date.now()+1000}
 const peer={send:d=>sent.push(d),close:()=>closed=true}
 const room=new Room({getWebSockets:()=>[peer]}, {})
 const ws={deserializeAttachment:()=>meta,serializeAttachment:d=>meta=d}
 const raw=JSON.stringify({type:'offer',sdp:'sample'})
 room.webSocketMessage(ws,raw)
 assert.deepEqual(sent,[raw])
 assert.equal(closed,false)
 room.webSocketMessage(ws,raw)
 assert.equal(closed,true)
 assert.equal(sent.length,1)
})
test('STUN without relay credentials', async()=>assert.equal((await iceServers({}))[0].urls,'stun:stun.cloudflare.com:3478'))
