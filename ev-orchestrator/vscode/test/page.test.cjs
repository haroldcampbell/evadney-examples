'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const test = require('node:test');
const path = require('node:path');
test('V1-C26 renders literal text and preserves interaction across updates', () => {
  const source = fs.readFileSync(path.join(__dirname, '../../src/screen/module.ev'), 'utf8');
  const script = source.match(/fn Script\(\) -> text \{\s*return `([\s\S]*?)`/)[1];
  const payload = '<img src=x>';
  const report = {needsYou: [{agent:'a', milestone:'a.md', question:payload}], landed:[{agent:'b', milestone:'b.md'}]};
  const nodes = [];
  class Element {
    constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.attributes = {}; this.textContent = ''; nodes.push(this); }
    set innerHTML(value) { throw new Error('HTML sink used'); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    setAttribute(key, value) { this.attributes[key] = value; }
    focus() { document.activeElement = this; }
    addEventListener() {}
  }
  const ids = Object.fromEntries(['sections', 'connection', 'live-count'].map(id => [id, new Element(id)]));
  const classes = new Set();
  const document = {
    title: source.match(/<title>(.*?)<\/title>/)[1],
    documentElement: {dataset:{}},
    querySelector: tag => nodes.slice().reverse().find(node => node.tag === tag),
    querySelectorAll: () => nodes.filter(node => node.tag === 'button').slice(-2),
    getElementById: id => ids[id], createElement: tag => new Element(tag),
    createDocumentFragment: () => new Element('fragment'),
    body: { classList: { add: name => classes.add(name), remove: name => classes.delete(name) } }
  };
  const handlers = {};
  let events;
  class EventSource {
    constructor(url) { assert.equal(url, '/events'); events = this; }
    addEventListener(type, callback) { handlers[type] = callback; }
  }
  const location = {hash:'#dark'};
  const window = {parent:{}, addEventListener: (type, callback) => { handlers[type] = callback; }};
  const context = vm.createContext({ document, window, location, EventSource, Date });
  vm.runInContext(script, context);
  assert.equal(document.title, 'ev-orchestrator');
  assert.equal(document.documentElement.dataset.theme, 'dark');
  location.hash = '#light';
  handlers.hashchange();
  assert.equal(document.documentElement.dataset.theme, 'light');
  handlers.status({ data: JSON.stringify(report) });
  assert.equal(document.title, '(1) ev-orchestrator');
  assert(nodes.some(node => node.textContent === payload));
  assert.equal(context.pwned, undefined);
  assert(!nodes.some(node => node.tag === 'img'));
  const original = document.querySelectorAll('button.path')[1];
  original.focus();
  document.querySelector('details').open = true;
  handlers.status({data: JSON.stringify(report)});
  assert(document.querySelector('details').open);
  assert.notEqual(original, document.activeElement);
  assert.equal(document.activeElement.dataset.key, original.dataset.key);
  assert(nodes.some(node => node.tag === 'details'));
  events.onerror();
  assert(classes.has('stale'));
  assert.match(document.title, /Not live/);
  assert.match(ids.connection.textContent, /Last correct:/);
  handlers.status({ data: JSON.stringify(report) });
  assert(!classes.has('stale'));
});
