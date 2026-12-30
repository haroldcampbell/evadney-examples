'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const {verify, decide} = require('../decisions.cjs');
const {isTrustedMessage} = require('../webview.cjs');

test('2311 proof binds the challenge to the server port', async () => {
  const key = crypto.randomBytes(32);
  const url = 'http://127.0.0.1:8123/';
  const prover = port => async route => ({
    ok:true, text:async () => crypto.createHmac('sha256', key)
      .update('server' + port + route.pathname.split('/').pop()).digest('hex')
  });
  await verify(url, key, prover('8123'));
  await assert.rejects(verify(url, key, prover('8124')));
  await assert.rejects(verify(url, key, async () => ({ok:true,text:async ()=>'invalid'})));
});

test('2306 extension validates iframe decisions and signs exact bytes', async () => {
  const key = crypto.randomBytes(32);
  const origin = 'http://127.0.0.1:8123';
  const m = {type:'decide', origin, source:'iframe', kind:'answer', agent:'i12', run:4, code:'', text:'-one\n"two"'};
  assert(isTrustedMessage(m,origin));
  for (const patch of [{origin:'http://localhost:8123'}, {source:'other'}, {run:0}, {agent:'../'}, {kind:'approve'}]) {
    assert.equal(isTrustedMessage({...m,...patch},origin),false);
  }
  const result = await decide(origin,key,m,async (route,options) => {
    assert.equal(route.pathname,'/api/decide');
    assert.equal(options.redirect,'error');
    assert.equal(options.headers['X-Ev-Signature'],crypto.createHmac('sha256',key)
      .update('decision8123\n' + options.body).digest('hex'));
    assert.equal(JSON.parse(options.body).text,m.text);
    return {ok:false,text:async ()=>'Run changed'};
  });
  assert.deepEqual(result,{ok:false,message:'Run changed'});
});
