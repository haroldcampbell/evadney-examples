'use strict';

const {validDecision} = require('./decisions.cjs');

function isTrustedMessage(message, serverOrigin) {
  return Boolean(message && message.source === 'iframe' &&
    message.origin === serverOrigin && (validDecision(message) || message.type === 'open' && typeof message.path === 'string' &&
    typeof message.agent === 'string' || message.type === 'diff' && typeof message.agent === 'string' && /^i[1-9][0-9]*$/.test(message.agent) &&
    Number.isSafeInteger(message.approvalRun) && message.approvalRun > 0 &&
    typeof message.folder === 'string' && typeof message.file === 'string'));
}

function page(serverUrl, nonce) {
  const origin = new URL(serverUrl).origin;
  return `<!doctype html>
<html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src ${origin}; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style nonce="${nonce}">html,body,iframe{display:block;box-sizing:border-box;width:100%;height:100%;margin:0;padding:0!important;border:0;background:transparent}</style>
</head><body><iframe title="Ev Orchestrator"></iframe>
<script nonce="${nonce}">'use strict';
const vscode = acquireVsCodeApi();
const frame = document.querySelector('iframe');
// The page can't see the editor's theme, so its address carries it. Changing
// only the part after # doesn't reload the page.
function theme() {
  const names = document.body.classList;
  const light = names.contains('vscode-light') || names.contains('vscode-high-contrast-light');
  frame.src = ${JSON.stringify(serverUrl)} + (light ? '#light' : '#dark');
}
theme();
new MutationObserver(theme).observe(document.body, {attributes: true, attributeFilter: ['class']});
window.addEventListener('message', event => {
  if (event.source !== frame.contentWindow && event.data && event.data.type === 'decisionResult') {
    frame.contentWindow.postMessage(event.data, ${JSON.stringify(origin)});
    return;
  }
  if (event.origin !== ${JSON.stringify(origin)} || event.source !== frame.contentWindow) return;
  if (!event.data || !['open','decide','diff'].includes(event.data.type) || typeof event.data.agent !== 'string') return;
  if (event.data.type === 'open' && typeof event.data.path !== 'string') return;
  vscode.postMessage({...event.data, origin:event.origin, source:'iframe'});
});
</script></body></html>`;
}

function messagePage(message, nonce) {
  const value = String(message);
  const encoded = JSON.stringify(value).replaceAll('<', '\\u003c');
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'">
<style nonce="${nonce}">body{font:13px var(--vscode-font-family);color:var(--vscode-foreground);padding:16px}button{font:inherit}</style></head>
<body><p id="message"></p><button type="button">Retry</button><script nonce="${nonce}">'use strict';
document.getElementById('message').textContent=${encoded};
const vscode=acquireVsCodeApi();document.querySelector('button').addEventListener('click',()=>vscode.postMessage({type:'retry'}));
</script></body></html>`;
}

module.exports = { isTrustedMessage, messagePage, page };
