'use strict';
const crypto = require('node:crypto');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');

async function keychain() {
  try {
    const {stdout} = await promisify(execFile)('/usr/bin/security',
      ['find-generic-password', '-s', 'ev-orchestrator', '-a', 'maintainer', '-w'],
      {timeout: 5000, maxBuffer: 256});
    if (/^[0-9a-f]{64}$/i.test(stdout.trim())) return Buffer.from(stdout.trim(), 'hex');
  } catch {}
  throw new Error('Decisions are off because the keychain item is unavailable.');
}

function mac(key, bytes) {
  return crypto.createHmac('sha256', key).update(bytes).digest();
}

async function verify(url, key, request = fetch) {
  const nonce = crypto.randomBytes(32).toString('hex');
  const response = await request(new URL('api/proof/' + nonce, url), {
    redirect: 'error', signal: AbortSignal.timeout(3000)
  });
  const value = await response.text();
  if (!response.ok || !/^[0-9a-f]{64}$/.test(value) ||
      !crypto.timingSafeEqual(mac(key, 'server' + new URL(url).port + nonce), Buffer.from(value, 'hex'))) {
    throw new Error('The server could not prove its identity.');
  }
}

function validDecision(m) {
  return m && m.type === 'decide' && /^i[1-9][0-9]*$/.test(m.agent) && typeof m.agent === 'string' &&
    Number.isSafeInteger(m.run) && m.run > 0 && ['answer','approve','stop'].includes(m.kind) &&
    typeof m.text === 'string' && Buffer.byteLength(m.text) <= 16384 &&
    typeof m.code === 'string' && (m.kind === 'approve' ? /^[0-9a-f]{8}$/.test(m.code) : m.code === '');
}

async function decide(url, key, message, request = fetch) {
  if (!validDecision(message)) throw new Error('Invalid decision.');
  const {agent, run, kind, code, text} = message;
  const body = JSON.stringify({agent, run, kind, code, text});
  const signature = mac(key, 'decision' + new URL(url).port + '\n' + body).toString('hex');
  const res = await request(new URL('/api/decide', url), {method:'POST', body, redirect:'error',
    signal:AbortSignal.timeout(20000), headers:{'Content-Type':'application/json','X-Ev-Signature':signature}});
  return {ok:res.ok, message:await res.text()};
}
module.exports = {keychain, verify, decide, validDecision};
