'use strict';

const crypto = require('node:crypto');
const path = require('node:path');
const vscode = require('vscode');
const { SharedServer } = require('./lifecycle.cjs');
const { diffPaths, findWorkspaceRoot, resolveMilestone } = require('./paths.cjs');
const { operations } = require('./server.cjs');
const webview = require('./webview.cjs');

const decisions = require('./decisions.cjs');
const os = require('node:os');

async function openDiff(m) {
  const data = path.join(os.homedir(), 'Library/Application Support/ev-orchestrator');
  const [copy, current] = diffPaths(root, data, m);
  const uri = file => file ? vscode.Uri.file(file) : vscode.Uri.parse('ev-orchestrator-empty:/empty');
  await vscode.commands.executeCommand('vscode.diff', uri(copy), uri(current), m.file, {viewColumn:vscode.ViewColumn.Beside});
}
let shared;
let root;
let storage;
const views = new Set();

function nonce() { return crypto.randomBytes(16).toString('hex'); }

function locateRoot() {
  for (const folder of vscode.workspace.workspaceFolders || []) {
    const root = findWorkspaceRoot(folder.uri.fsPath);
    if (root) return root;
  }
  return null;
}

function executable(root) {
  const configured = vscode.workspace.getConfiguration('evOrchestrator').get('executable', 'ROOT/evadney-lang/release/current/bin/ev');
  return configured === 'ROOT' || configured.startsWith('ROOT/')
    ? path.join(root, configured.slice('ROOT/'.length)) : configured;
}

async function openPath(value, agent) {
  const selected = resolveMilestone(root, agent, value);
  if (!selected) {
    vscode.window.showErrorMessage(`Can't open ${value}: no such file in evadney-proj or worktrees.`);
    return;
  }
  const document = await vscode.workspace.openTextDocument(vscode.Uri.file(selected));
  await vscode.window.showTextDocument(document, { viewColumn: vscode.ViewColumn.Beside, preview: true });
}

function bind(target) {
  const panel = target.webview;
  panel.options = { enableScripts: true, localResourceRoots: [] };
  target._evMessages = panel.onDidReceiveMessage(async message => {
    if (target._evDisposed || !vscode.workspace.isTrusted) return;
    if (message && message.type === 'retry' && !target._evOrigin) return show(target);
    if (target._evOrigin && webview.isTrustedMessage(message, target._evOrigin)) {
      try {
        if (message.type === 'diff') await openDiff(message);
        else if (message.type === 'decide') {
          let result;
          try { result = await decisions.decide(target._evOrigin, target._evKey, message); }
          catch (e) { result = {ok:false, message:e.message}; }
          await panel.postMessage({type:'decisionResult', agent:message.agent, run:message.run, ...result});
        } else await openPath(message.path, message.agent);
      }
      catch (error) { vscode.window.showErrorMessage(error.message); }
    }
  });
  target.onDidDispose(() => {
    target._evDisposed = true;
    target._evMessages.dispose();
    views.delete(target);
  });
  views.add(target);
}

async function show(target) {
  try {
    const server = await connect().ensure();
    if (target._evDisposed) return;
    const key = await decisions.keychain();
    await decisions.verify(server.url,key);
    if (target._evDisposed || server.failure) return;
    target._evKey = key;
    target._evOrigin = new URL(server.url).origin;
    target.webview.html = webview.page(server.url, nonce());
  } catch (error) {
    target._evOrigin = null;
    if (!target._evDisposed) target.webview.html = webview.messagePage(error.message, nonce());
  }
}

// connect finds the workspace on first use, so Retry works after a folder opens.
function connect() {
  if (shared) return shared;
  root = locateRoot();
  if (!root) throw new Error('Open the folder that holds evadney-proj, then retry.');
  shared = new SharedServer(operations({ root, executable: executable(root), storage }));
  shared.on('exit', error => {
    for (const view of views) {
      view._evOrigin = null;
      view.webview.html = webview.messagePage(error.message, nonce());
    }
  });
  return shared;
}

function activate(context) {
  if (!vscode.workspace.isTrusted) return;
  storage = context.globalStorageUri.fsPath;
  context.subscriptions.push(vscode.workspace.registerTextDocumentContentProvider('ev-orchestrator-empty', {provideTextDocumentContent: () => ''}));

  const provider = {
    resolveWebviewView(view) {
      bind(view);
      show(view);
    }
  };
  context.subscriptions.push(vscode.window.registerWebviewViewProvider('evOrchestrator.view', provider));
  context.subscriptions.push(vscode.commands.registerCommand('evOrchestrator.openTab', async () => {
    const panel = vscode.window.createWebviewPanel('evOrchestrator.tab', 'Ev Orchestrator', vscode.ViewColumn.Active,
      { enableScripts: true, retainContextWhenHidden: true });
    bind(panel);
    await show(panel);
  }));
  context.subscriptions.push(vscode.commands.registerCommand('evOrchestrator.openBrowser', async () => {
    try { await vscode.env.openExternal(vscode.Uri.parse((await connect().ensure()).url)); }
    catch (error) { vscode.window.showErrorMessage(error.message); }
  }));
  context.subscriptions.push(vscode.commands.registerCommand('evOrchestrator.restart', async () => {
    try {
      await connect().restart();
      for (const view of views) await show(view);
    } catch (error) {
      for (const view of views) {
        view._evOrigin = null;
        view.webview.html = webview.messagePage(error.message, nonce());
      }
    }
  }));
}

async function deactivate() {
  if (shared) await shared.dispose();
}

module.exports = { activate, deactivate };
