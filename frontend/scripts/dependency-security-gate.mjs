import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'

// Gate de regressão de segurança de dependências do frontend.
//
// O CI (ci-security.yml) roda `npm audit --audit-level=high`, mas o audit é
// uma fotografia do dia: um advisory novo derruba todas as PRs de uma vez,
// sem teste de regressão apontando a causa. Este gate fixa os advisories já
// corrigidos: se o package-lock.json voltar a resolver uma versão vulnerável
// de um pacote listado, o gate falha fechado com o advisory e a correção.
//
// Para um advisory novo: corrigir a dependência e acrescentar a entrada aqui
// junto com o teste correspondente. Não aceitar exceção sem decisão registrada.

const root = process.cwd()
const lockFile = path.join(root, 'package-lock.json')

const ADVISORIES = [
  {
    id: 'GHSA-wp8c-jm64-5g84',
    package: 'parse5',
    // Vulnerável: >= 7.0.0 e < 8.1.1. Correção: 8.1.1.
    vulnerableBelow: '8.1.1',
    vulnerableFrom: '7.0.0',
    summary: 'parse5: denial of service through incorrect low-surrogate pairing',
    fix: 'Atualizar parse5 para 8.1.1 ou superior no package-lock.json (faixa ^8.0.1 do jsdom já admite).',
  },
]

function parseVersion(raw) {
  const match = /^(\d+)\.(\d+)\.(\d+)$/.exec(String(raw).trim())
  if (!match) return null
  return match.slice(1).map(Number)
}

function compare(a, b) {
  for (let i = 0; i < 3; i += 1) {
    if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1
  }
  return 0
}

function isVulnerable(version, advisory) {
  const v = parseVersion(version)
  if (!v) return true // versão ilegível: falha fechado
  const from = parseVersion(advisory.vulnerableFrom)
  const below = parseVersion(advisory.vulnerableBelow)
  return compare(v, from) >= 0 && compare(v, below) < 0
}

function collect(lock, packageName) {
  const found = []
  const packages = lock && typeof lock === 'object' ? lock.packages : null
  if (!packages || typeof packages !== 'object') return found
  for (const [key, entry] of Object.entries(packages)) {
    if (!key) continue
    const marker = `node_modules/${packageName}`
    if (key === marker || key.endsWith(`/${marker}`)) {
      found.push({ path: key, version: entry && entry.version })
    }
  }
  return found
}

function main() {
  let raw
  try {
    raw = fs.readFileSync(lockFile, 'utf8')
  } catch {
    console.error(`DEPENDENCY_SECURITY_BLOCKED: package-lock.json não encontrado em ${lockFile}`)
    process.exit(2)
  }
  let lock
  try {
    lock = JSON.parse(raw)
  } catch {
    console.error('DEPENDENCY_SECURITY_BLOCKED: package-lock.json ilegível (JSON inválido)')
    process.exit(2)
  }
  if (!lock || typeof lock !== 'object' || !lock.packages) {
    console.error('DEPENDENCY_SECURITY_BLOCKED: package-lock.json sem a seção "packages"')
    process.exit(2)
  }

  const findings = []
  for (const advisory of ADVISORIES) {
    const hits = collect(lock, advisory.package)
    if (!hits.length) {
      console.error(`DEPENDENCY_SECURITY_BLOCKED: dependência obrigatória ausente: ${advisory.package}`)
      process.exit(2)
    }
    for (const hit of hits) {
      if (isVulnerable(hit.version, advisory)) {
        findings.push({ advisory, ...hit })
      }
    }
  }

  if (findings.length > 0) {
    for (const f of findings) {
      console.error(
        `DEPENDENCY_SECURITY_BLOCKED: ${f.advisory.package}@${f.version} em ${f.path} — ${f.advisory.id} (${f.advisory.summary}). Correção: ${f.advisory.fix}`,
      )
    }
    process.exit(1)
  }

  console.log(
    `DEPENDENCY_SECURITY_OK: nenhum advisory conhecido presente no package-lock.json (${ADVISORIES.length} advisory(s) verificados).`,
  )
}

main()
