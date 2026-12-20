'use strict';
const mc = require('minecraft-protocol');

function parseArgs(argv) {
  const a = { host: '127.0.0.1', port: 25565, count: 1, duration: 10000, prefix: 'b',
    stagger: 100, interval: 50, radius: 1.5, walk: true };
  for (let i = 0; i < argv.length; i++) {
    const v = argv[i];
    if (v === '--nowalk') a.walk = false;
    else if (v === '--host') a.host = argv[++i];
    else if (v === '--port') a.port = parseInt(argv[++i], 10);
    else if (v === '--count') a.count = parseInt(argv[++i], 10);
    else if (v === '--duration') a.duration = parseFloat(argv[++i]);
    else if (v === '--prefix') a.prefix = argv[++i];
    else if (v === '--stagger') a.stagger = parseInt(argv[++i], 10);
    else if (v === '--interval') a.interval = parseInt(argv[++i], 10);
    else if (v === '--radius') a.radius = parseFloat(argv[++i]);
  }
  return a;
}

const args = parseArgs(process.argv.slice(2));
const clients = [];
const states = [];
let joined = 0, disconnected = 0, errors = 0, keepalives = 0, positions = 0, movesSent = 0;
const startedAt = Date.now();

function log(...a) { console.log(new Date().toISOString(), ...a); }
function summary() {
  return { event: 'summary', joined, disconnected, errors, keepalives, positions,
    moves_sent: movesSent, total: args.count, elapsed_ms: Date.now() - startedAt };
}

function makeClient(i) {
  const username = (args.prefix + i).slice(0, 16);
  const client = mc.createClient({
    host: args.host, port: args.port, username, version: '1.21.11', auth: 'offline',
    keepAlive: false, hideErrors: true,
    clientSettings: { viewDistance: 2, chatFlags: 0 }
  });
  const st = { i, client, username, x: 0, y: 64, z: 0, joined: false, outbound: 0,
    seq: i % 16, lastTeleport: 0, spawned: false };
  states.push(st);
  clients.push(client);

  client.on('error', (err) => {
    errors++;
    if (errors <= 5) log('ERR', username, err.message);
  });
  client.on('end', () => {
    if (st.joined) disconnected++;
  });
  client.on('disconnect', (p) => {
    if (errors <= 5) log('DISCONNECT', username, JSON.stringify(p).slice(0, 160));
  });
  client.on('playerJoin', () => {
    if (!st.joined) { st.joined = true; joined++; }
  });
  client.on('position', (p) => {
    positions++;
    st.x = p.x; st.y = p.y; st.z = p.z;
    st.spawned = true;
    st.lastTeleport = Date.now();
    try { client.write('teleport_confirm', { teleportId: p.teleportId }); } catch (e) {}
    if (!st.joined) { st.joined = true; joined++; }
  });
  client.on('keep_alive', (p) => {
    keepalives++;
    try { client.write('keep_alive', { keepAliveId: p.keepAliveId }); } catch (e) {}
  });
}

let launched = 0;
function launchNext() {
  if (launched >= args.count) return;
  makeClient(launched++);
  if (launched < args.count) setTimeout(launchNext, args.stagger);
  else log('ALL_LAUNCHED', launched);
}
launchNext();

const timer = setInterval(() => {
  for (const st of states) {
    const client = st.client;
    if (!st.joined || !st.spawned || client.state !== mc.states.PLAY) continue;
    // let a recent server teleport settle before sending movement
    if (Date.now() - st.lastTeleport < 750) continue;
    st.seq++;
    const ang = (st.seq * 0.15) + (st.i * 0.7);
    const tx = st.x + Math.cos(ang) * args.radius;
    const tz = st.z + Math.sin(ang) * args.radius;
    try {
      client.write('position_look', {
        x: tx, y: st.y, z: tz,
        yaw: (ang * 180 / Math.PI) % 360, pitch: 0,
        flags: { onGround: true }
      });
      movesSent++;
      st.outbound++;
    } catch (e) { if (st.outbound < 3) log('WRITE-ERR', e.message); }
  }
}, args.interval);

function shutdown(code) {
  if (timer) clearInterval(timer);
  console.log(JSON.stringify(summary()));
  for (const c of clients) { try { c.end('done'); } catch (e) {} }
  setTimeout(() => process.exit(code), 400);
}

setTimeout(() => shutdown(0), args.duration * 1000);
process.on('SIGTERM', () => shutdown(0));
process.on('SIGINT', () => shutdown(0));
