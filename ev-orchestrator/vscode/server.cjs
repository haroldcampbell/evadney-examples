'use strict';

const childProcess = require('node:child_process');
const fsp = require('node:fs/promises');
const http = require('node:http');
const net = require('node:net');
const path = require('node:path');
const { EventEmitter } = require('node:events');

function output(child) {
  return new Promise((resolve, reject) => {
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', part => { stdout += part; });
    child.stderr.on('data', part => { stderr += part; });
    child.once('error', reject);
    child.once('exit', (code, signal) => resolve({ code, signal, stdout, stderr }));
  });
}

function freePort() {
  return new Promise((resolve, reject) => {
    const socket = net.createServer();
    socket.unref();
    socket.once('error', reject);
    socket.listen(0, '127.0.0.1', () => {
      const port = socket.address().port;
      socket.close(error => error ? reject(error) : resolve(port));
    });
  });
}

function probe(url) {
  return new Promise(resolve => {
    const request = http.get(url + 'api/status', { timeout: 200 }, response => {
      response.resume();
      response.once('end', () => resolve(response.statusCode === 200 || response.statusCode === 503));
    });
    request.once('timeout', () => { request.destroy(); resolve(false); });
    request.once('error', () => resolve(false));
  });
}

async function ready(url, child) {
  const deadline = Date.now() + 5000;
  while (Date.now() < deadline) {
    if (!child.pid || child.exitCode !== null || child.signalCode !== null) return false;
    if (await probe(url)) return true;
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  return false;
}

function operations({ root, executable, storage, environment = process.env }) {
  let buildChild = null;
  const made = new Map();
  return {
    async build() {
      await fsp.mkdir(storage, { recursive: true });
      const directory = await fsp.mkdtemp(path.join(storage, 'ev-orchestrator-'));
      const artifact = path.join(directory, 'orchestrator.evb');
      made.set(artifact, directory);
      buildChild = childProcess.spawn(executable, ['build', '-o', artifact,
        path.join(root, 'evadney-examples', 'ev-orchestrator')], {
        cwd: root, env: environment, shell: false, stdio: ['ignore', 'pipe', 'pipe']
      });
      try {
        const result = await output(buildChild);
        if (result.code !== 0) throw new Error(`Build failed: ${(result.stderr || result.stdout).trim() || result.signal || result.code}`);
        return artifact;
      } catch (error) {
        await this.remove(artifact);
        throw error;
      } finally { buildChild = null; }
    },
    async start(artifact) {
      const port = await freePort();
      const url = `http://127.0.0.1:${port}/`;
      const child = childProcess.spawn(executable,
        ['run', artifact, '--', 'serve', '--with-parent', '--root', root, '--port', String(port)], {
          cwd: root, env: { ...environment, EV_CAPABILITIES: 'network,process.exec' }, shell: false,
          stdio: ['ignore', 'pipe', 'pipe']
        });
      const server = new EventEmitter();
      server.url = url;
      server.pid = child.pid;
      let stopping = false;
      let stderr = '';
      child.stdout.resume();
      child.stderr.on('data', part => { stderr += part; });
      child.once('error', error => { server.failure = error; server.emit('exit', error); });
      child.once('exit', (code, signal) => {
        server.failure = new Error(`Server exited: ${stderr.trim() || signal || code}`);
        if (!stopping) server.emit('exit', server.failure);
      });
      server.stop = () => new Promise(resolve => {
        if (!child.pid || child.exitCode !== null || child.signalCode !== null) return resolve();
        stopping = true;
        child.once('exit', resolve);
        child.kill('SIGTERM');
        setTimeout(() => { if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL'); }, 1900).unref();
      });
      if (!await ready(url, child) || server.failure || child.exitCode !== null || child.signalCode !== null) {
        await server.stop();
        throw new Error(`Server did not become ready: ${stderr.trim() || 'no response'}`);
      }
      return server;
    },
    async remove(artifact) {
      const directory = made.get(artifact);
      if (!directory) return;
      try { await fsp.unlink(artifact); } catch (error) { if (error.code !== 'ENOENT') throw error; }
      await fsp.rmdir(directory);
      made.delete(artifact);
    },
    cancelBuild() {
      if (buildChild && buildChild.exitCode === null && buildChild.signalCode === null) buildChild.kill('SIGTERM');
    }
  };
}

module.exports = { freePort, operations, probe, ready };
