'use strict';

const assert = require('node:assert/strict');
const { EventEmitter, once } = require('node:events');
const test = require('node:test');
const { SharedServer } = require('../lifecycle.cjs');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { operations } = require('../server.cjs');

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, reject, resolve };
}

function fakeServer(url = 'http://127.0.0.1:1234/') {
  const server = new EventEmitter();
  server.url = url;
  server.stops = 0;
  server.stop = async () => { server.stops += 1; };
  return server;
}

test('V1-C30 shares a build between simultaneous views', async () => {
  const build = deferred();
  const started = fakeServer();
  const removed = [];
  let builds = 0;
  let starts = 0;
  const manager = new SharedServer({
    build: async () => { builds += 1; return build.promise; },
    start: async artifact => { starts += 1; assert.equal(artifact, 'one.evb'); return started; },
    remove: async artifact => { removed.push(artifact); }
  });
  const first = manager.ensure();
  const second = manager.ensure();
  assert.equal(first, second);
  build.resolve('one.evb');
  assert.equal(await first, started);
  assert.equal(builds, 1);
  assert.equal(starts, 1);
  assert.equal(await manager.ensure(), started);

});

test('V1-C30 reports a spontaneous exit', async () => {
  const removed = [];
  const started = fakeServer();
  const manager = new SharedServer({ build: async () => 'one.evb', start: async () => started, remove: async value => removed.push(value) });
  await manager.ensure();
  const exited = once(manager, 'exit');
  started.emit('exit', new Error('ended itself'));
  assert.match((await exited)[0].message, /ended itself/);
  assert.deepEqual(removed, ['one.evb']);

});

test('V1-C30 reports a failed build', async () => {
  const buildFailure = new SharedServer({
    build: async () => { throw new Error('compiler said no'); },
    start: async () => fakeServer(),
    remove: async () => {}
  });
  await assert.rejects(buildFailure.ensure(), /compiler said no/);

});

test('V1-C30 cleans up after a failed start', async () => {
  const removed = [];
  const startFailure = new SharedServer({
    build: async () => 'failed-start.evb',
    start: async () => { throw new Error('port failed'); },
    remove: async artifact => { removed.push(artifact); }
  });
  await assert.rejects(startFailure.ensure(), /port failed/);
  assert.equal(removed.at(-1), 'failed-start.evb');

});

test('V1-C30 disposes during a build', async () => {
  const removed = [];
  const lateBuild = deferred();
  let cancelled = false;
  const disposing = new SharedServer({
    build: async () => lateBuild.promise,
    start: async () => fakeServer(),
    remove: async artifact => { removed.push(artifact); },
    cancelBuild: () => { cancelled = true; }
  });
  const pending = disposing.ensure();
  const disposed = disposing.dispose();
  lateBuild.resolve('late.evb');
  await assert.rejects(pending, /disposed during its build/);
  await disposed;
  assert.equal(cancelled, true);
  assert.equal(removed.at(-1), 'late.evb');

});

test('V1-C30 stops its server on close', async () => {
  const removed = [];
  const running = fakeServer();
  const closing = new SharedServer({
    build: async () => 'close.evb',
    start: async () => running,
    remove: async artifact => { removed.push(artifact); }
  });
  await closing.ensure();
  await closing.dispose();
  assert.equal(running.stops, 1);
  assert.equal(removed.at(-1), 'close.evb');

});

test('V1-C30 coalesces simultaneous restarts', async () => {
  const restartBuild = deferred();
  let restartBuilds = 0;
  const beforeRestart = fakeServer();
  const afterRestart = fakeServer();
  let restartStarts = 0;
  const restarting = new SharedServer({
    build: async () => { restartBuilds += 1; return restartBuilds === 1 ? restartBuild.promise : 'second.evb'; },
    start: async () => ++restartStarts === 1 ? beforeRestart : afterRestart,
    remove: async () => {}
  });
  const initial = restarting.ensure();
  const restarted = restarting.restart();
  assert.equal(restarting.restart(), restarted);
  restartBuild.resolve('first.evb');
  await initial;
  assert.equal(await restarted, afterRestart);
  assert.equal(beforeRestart.stops, 1);
  assert.equal(restartBuilds, 2);
  await restarting.dispose();

});

test('V1-C30 disposes during startup', async () => {
  const removed = [];
  const lateStart = deferred();
  const startEntered = deferred();
  const lateServer = fakeServer();
  const duringStart = new SharedServer({
    build: async () => 'late-start.evb',
    start: async () => { startEntered.resolve(); return lateStart.promise; },
    remove: async artifact => removed.push(artifact)
  });
  const opening = duringStart.ensure();
  await startEntered.promise;
  const closingStart = duringStart.dispose();
  lateStart.resolve(lateServer);
  await assert.rejects(opening, /disposed while/);
  await closingStart;
  assert.equal(lateServer.stops, 1);

});

test('V1-C30 retries after a workspace opens', async () => {
  let attempts = 0;
  const retrying = new SharedServer({
    build: async () => { if (++attempts === 1) throw new Error('build broke'); return 'retry.evb'; },
    start: async () => fakeServer(),
    remove: async () => {}
  });
  let provider;
  const editor = {
    workspace: { isTrusted: true, workspaceFolders: [], registerTextDocumentContentProvider: () => ({}),
      getConfiguration: () => ({ get: () => '/toolchain/ev' }) },
    window: { registerWebviewViewProvider: (_, value) => { provider = value; return {}; } },
    commands: { registerCommand: () => ({}) }
  };
  const module = { exports: {} };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../extension.cjs'), 'utf8'), {
    module, require: name => {
      if (name === 'vscode') return editor;
      if (name === './lifecycle.cjs') return { SharedServer: class { constructor() { return retrying; } } };
      if (name === './decisions.cjs') return {keychain: async () => Buffer.alloc(32), verify: async () => {}};
      if (name === './server.cjs') return { operations: () => ({}) };
      if (name === './paths.cjs') return { findWorkspaceRoot: () => '/workspace' };
      if (name === './webview.cjs') return require('../webview.cjs');
      return require(name);
    }, URL
  });
  editor.workspace.isTrusted = false;
  module.exports.activate({});
  assert.equal(provider, undefined);
  editor.workspace.isTrusted = true;
  module.exports.activate({ globalStorageUri: { fsPath: '/storage' }, subscriptions: [] });
  let receive;
  let closeView;
  const view = {
    webview: { onDidReceiveMessage: callback => { receive = callback; return { dispose() {} }; } },
    onDidDispose: callback => { closeView = callback; }
  };
  provider.resolveWebviewView(view);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(view.webview.html, /Open the folder/);
  assert.equal(attempts, 0);
  editor.workspace.workspaceFolders.push({ uri: { fsPath: '/workspace' } });
  await receive({ type: 'retry' });
  assert.match(view.webview.html, /build broke/);
  await receive({ type: 'retry' });
  assert.match(view.webview.html, /iframe/);
  assert.equal(attempts, 2);
  closeView();
  await module.exports.deactivate();

});

test('V1-C30 preserves unrelated storage files', async () => {
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'ev-orchestrator-process-'));
  try {
    const unrelated = path.join(temporary, 'keep.evb');
    fs.writeFileSync(unrelated, 'keep');
    const actual = operations({ root: temporary, storage: temporary, executable: path.join(temporary, 'missing-executable') });
    await assert.rejects(actual.build(), /ENOENT/);
    await actual.remove(unrelated);
    assert.equal(fs.readFileSync(unrelated, 'utf8'), 'keep');
    await assert.rejects(actual.start('unused.evb'), /Server did not become ready/);
    assert.deepEqual(fs.readdirSync(temporary), ['keep.evb']);
  } finally {
    fs.rmSync(temporary, { recursive: true, force: true });
  }
});
