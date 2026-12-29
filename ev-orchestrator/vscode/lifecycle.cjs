'use strict';

const { EventEmitter } = require('node:events');

class SharedServer extends EventEmitter {
  constructor(operations) {
    super();
    this.operations = operations;
    this.pending = null;
    this.server = null;
    this.disposed = false;
    this.generation = 0;
    this.restarting = null;
  }

  ensure() {
    if (this.disposed) return Promise.reject(new Error('Ev Orchestrator has been disposed.'));
    if (this.restarting) return this.restarting;
    if (this.server) return Promise.resolve(this.server);
    if (this.pending) return this.pending;
    const generation = ++this.generation;
    this.pending = this.#open(generation).finally(() => {
      if (this.generation === generation) this.pending = null;
    });
    return this.pending;
  }

  async #open(generation) {
    let artifact;
    try {
      artifact = await this.operations.build();
      if (this.disposed || generation !== this.generation) {
        await this.operations.remove(artifact);
        artifact = null;
        throw new Error('Ev Orchestrator was disposed during its build.');
      }
      const server = await this.operations.start(artifact);
      if (server.failure) throw server.failure;
      if (this.disposed || generation !== this.generation) {
        await server.stop();
        await this.operations.remove(artifact);
        artifact = null;
        throw new Error('Ev Orchestrator was disposed while its server started.');
      }
      server.artifact = artifact;
      this.server = server;
      server.once('exit', error => this.#exited(server, error));
      return server;
    } catch (error) {
      if (artifact) await this.operations.remove(artifact);
      throw error;
    }
  }

  async #exited(server, error) {
    if (this.server !== server) return;
    this.server = null;
    await this.operations.remove(server.artifact);
    if (!this.disposed) this.emit('exit', error || new Error('The Ev Orchestrator server exited.'));
  }

  restart() {
    if (this.restarting) return this.restarting;
    const work = this.#restart();
    this.restarting = work;
    return work;
  }

  async #restart() {
    await Promise.resolve();
    if (this.pending) {
      try { await this.pending; } catch (_) {}
    }
    const old = this.server;
    this.server = null;
    ++this.generation;
    if (old) {
      await old.stop();
      await this.operations.remove(old.artifact);
    }
    this.restarting = null;
    return this.ensure();
  }

  async dispose() {
    if (this.disposed) return;
    this.disposed = true;
    ++this.generation;
    const old = this.server;
    this.server = null;
    if (old) {
      await old.stop();
      await this.operations.remove(old.artifact);
    }
    if (this.operations.cancelBuild) this.operations.cancelBuild();
    if (this.pending) await this.pending.catch(() => {});
  }
}

module.exports = { SharedServer };
