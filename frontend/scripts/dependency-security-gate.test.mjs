import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { spawnSync } from 'node:child_process'

function fixture(lock) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'dependency-security-'))
  fs.mkdirSync(path.join(root, 'scripts'), { recursive: true })
  const script = fs.readFileSync(new URL('./dependency-security-gate.mjs', import.meta.url), 'utf8')
  fs.writeFileSync(path.join(root, 'scripts/dependency-security-gate.mjs'), script)
  if (lock !== null) {
    fs.writeFileSync(path.join(root, 'package-lock.json'), typeof lock === 'string' ? lock : JSON.stringify(lock))
  }
  return root
}

function run(root) {
  return spawnSync(process.execPath, ['scripts/dependency-security-gate.mjs'], { cwd: root, encoding: 'utf8' })
}

function lockWithParse5(version) {
  return {
    name: 'fixture',
    lockfileVersion: 3,
    packages: {
      '': { name: 'fixture' },
      'node_modules/jsdom': { version: '29.1.1', dependencies: { parse5: '^8.0.1' } },
      'node_modules/parse5': { version, resolved: `https://registry.npmjs.org/parse5/-/parse5-${version}.tgz` },
    },
  }
}

test('bloqueia parse5 vulnerável ao GHSA-wp8c-jm64-5g84 (8.0.1)', () => {
  const result = run(fixture(lockWithParse5('8.0.1')))
  assert.equal(result.status, 1)
  assert.match(result.stderr, /GHSA-wp8c-jm64-5g84/)
  assert.match(result.stderr, /parse5@8\.0\.1/)
})

test('bloqueia parse5 7.x vulnerável', () => {
  const result = run(fixture(lockWithParse5('7.3.0')))
  assert.equal(result.status, 1)
  assert.match(result.stderr, /DEPENDENCY_SECURITY_BLOCKED/)
})

test('aprova parse5 corrigido (8.1.1)', () => {
  const result = run(fixture(lockWithParse5('8.1.1')))
  assert.equal(result.status, 0)
  assert.match(result.stdout, /DEPENDENCY_SECURITY_OK/)
})

test('bloqueia quando parse5 não está no lockfile', () => {
  const lock = lockWithParse5('8.1.1')
  delete lock.packages['node_modules/parse5']
  const result = run(fixture(lock))
  assert.equal(result.status, 2)
  assert.match(result.stderr, /ausente: parse5/)
})

test('bloqueia versão ilegível de parse5', () => {
  assert.equal(run(fixture(lockWithParse5('ilegível'))).status, 1)
})

test('detecta cópia aninhada vulnerável de parse5', () => {
  const lock = lockWithParse5('8.1.1')
  lock.packages['node_modules/jsdom/node_modules/parse5'] = { version: '8.0.0' }
  const result = run(fixture(lock))
  assert.equal(result.status, 1)
  assert.match(result.stderr, /parse5@8\.0\.0/)
})

test('falha fechado sem package-lock.json', () => {
  const result = run(fixture(null))
  assert.equal(result.status, 2)
  assert.match(result.stderr, /DEPENDENCY_SECURITY_BLOCKED/)
})

test('falha fechado com package-lock.json ilegível', () => {
  const result = run(fixture('{nao-e-json'))
  assert.equal(result.status, 2)
})
