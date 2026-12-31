'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { operations } = require('../server.cjs');

test('V1-C30 builds, serves status, and cleans up the real process and artifact', async t => {
  const examples = path.resolve(__dirname, '../../..');
  const executable = process.env.EV_PATH || path.resolve(examples, '../evadney-lang/release/current/bin/ev');
  if (!fs.existsSync(executable)) return t.skip('Release executable is absent at ' + executable);
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ev-orchestrator-window-'));
  t.after(() => fs.rmSync(root, {recursive: true, force: true}));
  fs.symlinkSync(examples, path.join(root, 'evadney-examples'));
  const tasks = path.join(root, 'evadney-proj/.agents/tasks');
  fs.mkdirSync(path.join(root, "worktrees/review"), {recursive:true});
  fs.mkdirSync(tasks, {recursive: true});
  fs.writeFileSync(path.join(tasks, 'review-progress.md'), 'Status: blocked\n');
  const storage = path.join(root, 'storage');
  const ops = operations({root, storage, executable, environment:{...process.env, HOME:root}});
  const artifact = await ops.build();
  try {
    const server = await ops.start(artifact);
    try {
      const response = await fetch(server.url + 'api/status');
      assert.equal(response.status, 200);
      assert.equal((await response.json()).agentsRunByHand[0].agent, 'review');
    } finally { await server.stop(); }
    assert.throws(() => process.kill(server.pid, 0), {code: 'ESRCH'});
  } finally { await ops.remove(artifact); }
  assert.deepEqual(fs.readdirSync(storage), []);
});
