'use strict';

const fs = require('node:fs');
const path = require('node:path');

function contains(parent, child) {
  const relative = path.relative(parent, child);
  return relative === '' || (!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative));
}

function findWorkspaceRoot(start, fileSystem = fs) {
  let current;
  try {
    current = fileSystem.realpathSync(start);
  } catch (_) {
    return null;
  }
  for (;;) {
    try {
      if (fileSystem.statSync(path.join(current, 'evadney-proj', '.agents', 'tasks')).isDirectory()) return current;
    } catch (_) {}
    const parent = path.dirname(current);
    if (parent === current) return null;
    current = parent;
  }
}

function resolveAllowedPath(root, requested, fileSystem = fs) {
  if (typeof requested !== 'string' || requested.length === 0 || requested.includes('\0')) return null;
  let rootReal;
  let projectReal;
  try {
    rootReal = fileSystem.realpathSync(root);
    projectReal = fileSystem.realpathSync(path.join(rootReal, 'evadney-proj'));
    if (!contains(rootReal, projectReal)) return null;
  } catch (_) {
    return null;
  }

  let candidate;
  if (path.isAbsolute(requested)) candidate = requested;
  else if (requested === 'evadney-proj' || requested.startsWith('evadney-proj' + path.sep) ||
           requested === 'worktrees' || requested.startsWith('worktrees' + path.sep)) {
    candidate = path.resolve(rootReal, requested);
  } else {
    candidate = path.resolve(projectReal, requested);
  }

  let target;
  try {
    target = fileSystem.realpathSync(candidate);
  } catch (_) {
    return null;
  }
  if (contains(projectReal, target)) return target;
  try {
    const worktreesReal = fileSystem.realpathSync(path.join(rootReal, 'worktrees'));
    if (contains(rootReal, worktreesReal) && contains(worktreesReal, target)) return target;
  } catch (_) {
    // A workspace need not have worktrees yet.
  }
  return null;
}

// An agent's worktree has the newest copy of its files, and the only copy of
// a spec that hasn't landed.
function resolveMilestone(root, agent, requested, fileSystem = fs) {
  if (typeof requested !== 'string' || path.isAbsolute(requested)) return resolveAllowedPath(root, requested, fileSystem);
  if (typeof agent === 'string' && /^[A-Za-z0-9_-]+$/.test(agent)) {
    const own = resolveAllowedPath(root, path.join('worktrees', agent, 'evadney-proj', requested), fileSystem);
    if (own) return own;
  }
  return resolveAllowedPath(root, requested, fileSystem);
}

// A missing side represents an added or removed file. Both existing sides
// must be regular files at their exact locations, with no linked ancestors.
function diffPaths(root, data, message, fileSystem = fs) {
  const {agent, approvalRun, folder, file} = message;
  if (typeof agent !== 'string' || !/^i[1-9][0-9]*$/.test(agent) ||
      !Number.isSafeInteger(approvalRun) || approvalRun < 1 || typeof folder !== 'string' ||
      (folder !== 'specs' && !folder.startsWith('specs/')) || typeof file !== 'string' || !file.endsWith('.md') ||
      [folder, file].some(s => s.includes('\0') || s.split('/').some(p => !p || p === '.' || p === '..'))) {
    throw new Error('Invalid spec path.');
  }
  const checked = name => {
    try {
      if (fileSystem.realpathSync(name) !== name || !fileSystem.statSync(name).isFile()) throw new Error('Invalid spec path.');
      return name;
    } catch (error) {
      if (error.code === 'ENOENT') return null;
      throw error;
    }
  };
  const copy = path.join(data, 'tasks', agent, String(approvalRun).padStart(3, '0') + '.spec', file);
  return [checked(copy), checked(path.join(root, 'worktrees', agent, 'evadney-proj', folder, file))];
}

module.exports = { diffPaths, contains, findWorkspaceRoot, resolveAllowedPath, resolveMilestone };
