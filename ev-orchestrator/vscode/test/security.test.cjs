'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { findWorkspaceRoot, resolveAllowedPath, resolveMilestone } = require('../paths.cjs');
const { isTrustedMessage } = require('../webview.cjs');
const vm = require('node:vm');
const { page, messagePage } = require('../webview.cjs');

test('V1-C29 refuses outside paths, symlink escapes, traversal, and foreign messages', t => {
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'ev-orchestrator-security-'));
  t.after(() => fs.rmSync(temporary, { recursive: true, force: true }));
  const root = path.join(temporary, 'root');
  const project = path.join(root, 'evadney-proj');
  const worktrees = path.join(root, 'worktrees');
  const outside = path.join(temporary, 'outside.md');
  fs.mkdirSync(path.join(project, '.agents', 'tasks'), { recursive: true });
  fs.mkdirSync(path.join(project, 'specs'), { recursive: true });
  fs.mkdirSync(path.join(worktrees, 'a'), { recursive: true });
  fs.writeFileSync(path.join(project, 'specs', 'inside.md'), 'inside');
  fs.writeFileSync(path.join(worktrees, 'a', 'inside.md'), 'inside');
  fs.writeFileSync(outside, 'outside');
  fs.symlinkSync(outside, path.join(project, 'specs', 'escape.md'));

  assert.equal(findWorkspaceRoot(path.join(project, 'specs')), fs.realpathSync(root));
  assert.equal(resolveAllowedPath(root, 'specs/inside.md'), fs.realpathSync(path.join(project, 'specs', 'inside.md')));
  assert.equal(resolveAllowedPath(root, 'worktrees/a/inside.md'), fs.realpathSync(path.join(worktrees, 'a', 'inside.md')));
  assert.equal(resolveAllowedPath(root, '../outside.md'), null);
  assert.equal(resolveAllowedPath(root, '../../outside.md'), null);
  assert.equal(resolveAllowedPath(root, outside), null);
  assert.equal(resolveAllowedPath(root, 'specs/escape.md'), null);

  const local = path.join(worktrees, 'a', 'evadney-proj', 'specs');
  fs.mkdirSync(local, {recursive: true});
  const main = fs.realpathSync(path.join(project, 'specs', 'inside.md'));
  assert.equal(resolveMilestone(root, 'a', 'specs/inside.md'), main);
  fs.writeFileSync(path.join(local, 'inside.md'), 'local');
  assert.equal(resolveMilestone(root, 'a', 'specs/inside.md'), fs.realpathSync(path.join(local, 'inside.md')));
  assert.equal(resolveMilestone(root, '../x', 'specs/inside.md'), main);
  fs.symlinkSync(outside, path.join(local, 'escape.md'));
  assert.equal(resolveMilestone(root, 'a', 'specs/escape.md'), null);

  const origin = 'http://127.0.0.1:4567';
  assert.equal(isTrustedMessage({ type: 'open', agent: 'a', path: 'specs/inside.md', origin, source: 'iframe' }, origin), true);
  assert.equal(isTrustedMessage({ type: 'open', agent: 'a', path: 'specs/inside.md', origin: 'http://localhost:4567', source: 'iframe' }, origin), false);
  assert.equal(isTrustedMessage({ type: 'open', agent: 'a', path: 'specs/inside.md', origin, source: 'other' }, origin), false);
  assert.equal(isTrustedMessage({ type: 'other', path: 'specs/inside.md', origin, source: 'iframe' }, origin), false);
  assert.equal(isTrustedMessage({ type: 'open', path: 'specs/inside.md', origin, source: 'iframe' }, origin), false);
  const frame = { contentWindow: {} };
  let listener;
  const relayed = [];
  const html = page(origin + '/', 'testnonce');
  const script = html.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];
  vm.runInNewContext(script, {
    acquireVsCodeApi: () => ({ postMessage: message => relayed.push(message) }),
    document: { querySelector: () => frame, body: {classList: {contains: () => false}} },
    MutationObserver: class { observe() {} },
    window: { addEventListener: (type, handler) => { listener = handler; } }
  });
  const message = { origin, source: frame.contentWindow, data: { type: 'open', agent: 'a', path: 'specs/inside.md' } };
  listener({ ...message, origin: 'https://foreign.example' });
  listener({ ...message, source: {} });
  listener({ ...message, data: { type: 'open', path: 'file' } });
  listener({ ...message, data: { type: 'retry' } });
  assert.equal(relayed.length, 0);
  listener(message);
  assert.equal(relayed.length, 1);
  assert.equal(relayed[0].path, 'specs/inside.md');
  const errorHtml = messagePage('</script><img src=x>', 'testnonce');
  const errorScript = errorHtml.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];
  const displayed = {};
  let retry;
  vm.runInNewContext(errorScript, {
    document: { getElementById: () => displayed, querySelector: () => ({ addEventListener: (_, callback) => { retry = callback; } }) },
    acquireVsCodeApi: () => ({ postMessage: message => relayed.push(message) })
  });
  assert.equal(displayed.textContent, '</script><img src=x>');
  retry();
  assert.equal(relayed[1].type, 'retry');
});

test('2305 diffs use the approved copy and the task worktree, including missing sides', t => {
  const {diffPaths} = require('../paths.cjs');
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'spec-diff-')));
  t.after(() => fs.rmSync(root, {recursive:true,force:true}));
  const data = path.join(root, 'data');
  const m = {agent:'i12', approvalRun:1, folder:'specs/task', file:'one.md'};
  const copy = path.join(data, 'tasks/i12/001.spec/one.md');
  const current = path.join(root, 'worktrees/i12/evadney-proj/specs/task/one.md');
  for (const name of [copy, current]) fs.mkdirSync(path.dirname(name), {recursive:true});
  fs.writeFileSync(copy, 'old');
  assert.deepEqual(diffPaths(root,data,m), [copy,null]);
  fs.writeFileSync(current, 'new');
  assert.deepEqual(diffPaths(root,data,m), [copy,current]);
  fs.unlinkSync(copy);
  assert.deepEqual(diffPaths(root,data,m), [null,current]);
  for (const patch of [{folder:'../specs'}, {file:'../one.md'}, {approvalRun:0}, {agent:'../i12'}]) {
    assert.throws(() => diffPaths(root,data,{...m,...patch}));
  }
  fs.symlinkSync(current,copy);
  assert.throws(() => diffPaths(root,data,m));
});
