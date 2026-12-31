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
  const retryAtMS = 1800000000000;
  const waitReason = 'Retry: <script>failed</script>';
  const report = {agentsRunByHand:[{agent:'i99',status:'hand status',updated:'hand time',milestone:'hand.md'}],waiting:[{agent:'i14', reason:waitReason, retryAtMS}], needsYou: [{agent:'a', milestone:'a.md', question:payload}], landed:[{agent:'b', milestone:'b.md'}]};
  const nodes = [];
  class Element {
    constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.attributes = {}; this.textContent = ''; nodes.push(this); }
    set innerHTML(value) { throw new Error('HTML sink used'); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    setAttribute(key, value) { this.attributes[key] = value; }
    focus() { document.activeElement = this; }
    addEventListener(name, handler) { this[name] = handler; }
  }
  const ids = Object.fromEntries(['sections', 'connection', 'live-count'].map(id => [id, new Element(id)]));
  const classes = new Set();
  const document = {
    title: source.match(/<title>(.*?)<\/title>/)[1],
    documentElement: {dataset:{}},
    querySelector: tag => nodes.slice().reverse().find(node => node.tag === tag),
    querySelectorAll: selector => selector === 'button.path' ? nodes.filter(node => node.tag === 'button').slice(-2) : nodes.filter(node => node.dataset.key).reverse(),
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
  const hand = nodes.find(node => node.tag === 'article' && node.children[0]?.textContent === 'i99');
  const descendants = node => [node, ...node.children.flatMap(descendants)];
  assert(descendants(hand).some(node => node.textContent === 'hand time'));
  assert(!descendants(hand).some(node => node.tag === 'button'));
  assert(nodes.some(node => node.textContent === 'Waiting'));
  assert(nodes.some(node => node.textContent === waitReason));
  assert(nodes.some(node => node.textContent === new Date(retryAtMS).toLocaleString()));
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
  report.needsYou[0] = {agent:'i12', run:2, status:'awaiting approval', wants:'Approve the spec', folder:'specs/example', code:'aabbccdd'};
  handlers.status({data:JSON.stringify(report)});
  assert(nodes.some(node => node.textContent === 'Approve the spec'));
  const draft = document.querySelector('textarea');
  draft.value = 'Half typed';
  draft.input();
  draft.focus();
  handlers.status({data:JSON.stringify(report)});
  assert.notEqual(draft, document.activeElement);
  assert.equal(document.activeElement.value,'Half typed');
  let sent;
  window.parent.postMessage = message => { sent = message; };
  nodes.slice().reverse().find(n => n.textContent === 'Approve').click();
  assert.equal(sent.code,'aabbccdd');
  assert.equal(sent.text,'Half typed');
  assert(nodes.slice().reverse().find(n => n.textContent === 'Approve').disabled);
  handlers.message({source:window.parent,data:{type:'decisionResult',agent:'i12',run:2,ok:false,message:'Spec changed'}});
  assert(nodes.some(n => n.textContent === 'Spec changed'));
  events.onerror();
  assert(classes.has('stale'));
  assert.match(document.title, /Not live/);
  assert.match(ids.connection.textContent, /Last correct:/);
  handlers.status({ data: JSON.stringify(report) });
  assert(!classes.has('stale'));
});
