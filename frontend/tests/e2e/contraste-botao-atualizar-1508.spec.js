const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawnSync } = require('child_process')
const { test, expect } = require('@playwright/test')

/**
 * Issue #1508 — contraste do botão "Atualizar" (Recomendações IA).
 *
 * Defeito: o candidato original propunha `color="primary-deep"` no botão, mas
 * nenhum tema Vuetify registrava essa cor — o botão não renderizaria o token
 * `primaryDeep` (#003B73). A correção registra `'primary-deep'` e
 * `'on-primary-deep'` nos dois temas (`figmaVuetifyTheme` dark e
 * `figmaVuetifyLightTheme` claro) e troca o botão para
 * `color="primary-deep" variant="flat"`, preservando ícone, loading e clique.
 *
 * Por que um harness mínimo em vez da rota real: a `main` tem um bug alheio a
 * esta issue — `PainelIntegracaoView.vue` importa `api` como default, mas
 * `src/services/api.js` só exporta nomeado; o router importa a view
 * estaticamente e a SPA não monta. O harness monta Vue + Vuetify com os
 * temas REAIS exportados de `src/theme/figmaPadraoOuro.js` (os mesmos objetos
 * passados ao `createVuetify` em `src/main.js`) e renderiza o `v-btn` com as
 * mesmas props do botão corrigido, mais um botão de controle com as props
 * pré-correção (`color="primary"`, sem variant).
 *
 * Como o harness chega ao navegador: os arquivos do harness são gerados em
 * tempo de execução em `tests/e2e/.harness-1508/`, compilados com
 * `vite build` para um diretório temporário e servidos ao Chromium via
 * interceptação de rotas do Playwright (`page.route` + `fulfill` a partir do
 * build estático) — sem depender de servidor HTTP nem de rede. Harness e
 * build são removidos ao fim da suíte; o único artefato versionado deste
 * teste é este spec. O contraste é calculado no próprio teste, a partir das
 * cores computadas reais medidas no Chromium, pela fórmula WCAG de
 * luminância relativa — nenhum valor esperado é fixo no código.
 *
 * Casos:
 * - P01 (dark): botão corrigido com contraste >= 4,5:1 (WCAG AA texto normal).
 * - P01 (light): idem no tema claro.
 * - N02 (controle negativo, nos dois temas): o botão pré-correção
 *   (`color="primary"`) mede contraste MENOR que o corrigido — prova de que a
 *   medição detecta a diferença entre as duas variantes.
 */

const FRONTEND_DIR = path.resolve(__dirname, '..', '..')
const HARNESS_DIR = path.join(__dirname, '.harness-1508')
const ORIGEM_HARNESS = 'http://harness-1508.local'

const HARNESS_HTML = [
    '<!doctype html>',
    '<html lang="pt-BR">',
    '<head><meta charset="utf-8" /><title>Harness contraste #1508</title></head>',
    '<body><div id="app"></div><script type="module" src="./main.js"></script></body>',
    '</html>',
    '',
].join('\n')

const HARNESS_MAIN = `
import { createApp, h } from 'vue'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import 'vuetify/styles'
import '@mdi/font/css/materialdesignicons.css'
import { figmaVuetifyTheme, figmaVuetifyLightTheme } from '../../../src/theme/figmaPadraoOuro.js'

const params = new URLSearchParams(window.location.search)
const nomeTema = params.get('tema') === 'light' ? 'reqsysClaro' : 'figmaPadraoOuro'

const vuetify = createVuetify({
    components,
    directives,
    theme: {
        defaultTheme: nomeTema,
        themes: {
            figmaPadraoOuro: figmaVuetifyTheme,
            reqsysClaro: figmaVuetifyLightTheme,
        },
    },
    defaults: { VBtn: { density: 'comfortable' } },
})

const App = {
    render() {
        return h(components.VApp, null, () =>
            h('div', { id: 'palco' }, [
                h(
                    components.VBtn,
                    {
                        color: 'primary-deep',
                        variant: 'flat',
                        'prepend-icon': 'mdi-refresh',
                        'data-testid': 'btn-corrigido',
                    },
                    () => 'Atualizar',
                ),
                h(
                    components.VBtn,
                    {
                        color: 'primary',
                        'prepend-icon': 'mdi-refresh',
                        'data-testid': 'btn-controle',
                    },
                    () => 'Atualizar',
                ),
            ]),
        )
    },
}

createApp(App).use(vuetify).mount('#app')
`

const TIPOS_CONTEUDO = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.woff2': 'font/woff2',
    '.woff': 'font/woff',
    '.ttf': 'font/ttf',
    '.eot': 'application/vnd.ms-fontobject',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
}

function luminanciaRelativa(r, g, b) {
    const canal = (v) => {
        const s = v / 255
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
    }
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)
}

function parseRgb(cor) {
    const m = /^rgba?\(([^)]+)\)$/.exec(cor.trim())
    if (!m) throw new Error(`Cor computada inesperada: ${cor}`)
    const [r, g, b] = m[1].split(',').slice(0, 3).map((n) => Number(n.trim()))
    return [r, g, b]
}

function razaoContraste(corTexto, corFundo) {
    const lTexto = luminanciaRelativa(...parseRgb(corTexto))
    const lFundo = luminanciaRelativa(...parseRgb(corFundo))
    const [claro, escuro] = lTexto >= lFundo ? [lTexto, lFundo] : [lFundo, lTexto]
    return (claro + 0.05) / (escuro + 0.05)
}

async function medirCores(page, testid) {
    const alvo = page.getByTestId(testid)
    await alvo.waitFor({ state: 'visible' })
    await page.waitForFunction(
        (id) => {
            const el = document.querySelector(`[data-testid="${id}"]`)
            return el && getComputedStyle(el).backgroundColor !== 'rgba(0, 0, 0, 0)'
        },
        testid,
    )
    return alvo.evaluate((el) => {
        const cs = getComputedStyle(el)
        return { fundo: cs.backgroundColor, texto: cs.color }
    })
}

let buildDir = null

test.beforeAll(async () => {
    test.setTimeout(300_000)

    fs.mkdirSync(HARNESS_DIR, { recursive: true })
    fs.writeFileSync(path.join(HARNESS_DIR, 'index.html'), HARNESS_HTML)
    fs.writeFileSync(path.join(HARNESS_DIR, 'main.js'), HARNESS_MAIN)

    buildDir = fs.mkdtempSync(path.join(os.tmpdir(), 'reqsys-1508-harness-'))
    const build = spawnSync(
        'npx',
        ['vite', 'build', 'tests/e2e/.harness-1508', '--outDir', buildDir, '--emptyOutDir'],
        { cwd: FRONTEND_DIR, encoding: 'utf-8', timeout: 240_000 },
    )
    if (build.status !== 0 || !fs.existsSync(path.join(buildDir, 'index.html'))) {
        throw new Error(
            `vite build do harness #1508 falhou (status=${build.status}).\n` +
            `stdout: ${build.stdout}\nstderr: ${build.stderr}`,
        )
    }
})

test.afterAll(async () => {
    fs.rmSync(HARNESS_DIR, { recursive: true, force: true })
    if (buildDir) {
        fs.rmSync(buildDir, { recursive: true, force: true })
        buildDir = null
    }
})

async function servirBuildEstatico(page) {
    await page.route(`${ORIGEM_HARNESS}/**`, async (route) => {
        const url = new URL(route.request().url())
        const rel = decodeURIComponent(url.pathname).replace(/^\//, '') || 'index.html'
        const arquivo = path.join(buildDir, rel)
        if (!arquivo.startsWith(buildDir) || !fs.existsSync(arquivo) || !fs.statSync(arquivo).isFile()) {
            await route.fulfill({ status: 404, contentType: 'text/plain', body: 'not found' })
            return
        }
        await route.fulfill({
            path: arquivo,
            contentType: TIPOS_CONTEUDO[path.extname(arquivo)] || 'application/octet-stream',
        })
    })
}

test.describe('contraste do botão Atualizar — issue #1508', () => {
    for (const tema of ['dark', 'light']) {
        test(`P01 tema ${tema}: primary-deep >= 4,5:1 e N02: controle primary mede menos`, async ({ page }, testInfo) => {
            test.setTimeout(120_000)

            await servirBuildEstatico(page)
            await page.goto(`${ORIGEM_HARNESS}/index.html?tema=${tema}`)

            const corrigido = await medirCores(page, 'btn-corrigido')
            const controle = await medirCores(page, 'btn-controle')

            const contrasteCorrigido = razaoContraste(corrigido.texto, corrigido.fundo)
            const contrasteControle = razaoContraste(controle.texto, controle.fundo)

            testInfo.annotations.push({
                type: `contraste-${tema}`,
                description:
                    `corrigido(primary-deep/flat)=${contrasteCorrigido.toFixed(3)}:1 ` +
                    `(fundo ${corrigido.fundo}, texto ${corrigido.texto}); ` +
                    `controle(primary)=${contrasteControle.toFixed(3)}:1 ` +
                    `(fundo ${controle.fundo}, texto ${controle.texto})`,
            })
            console.log(
                `[#1508][${tema}] corrigido=${contrasteCorrigido.toFixed(3)}:1 ` +
                `(fundo ${corrigido.fundo}, texto ${corrigido.texto}) | ` +
                `controle=${contrasteControle.toFixed(3)}:1 ` +
                `(fundo ${controle.fundo}, texto ${controle.texto})`,
            )

            // P01 — WCAG AA para texto normal.
            expect(contrasteCorrigido).toBeGreaterThanOrEqual(4.5)
            // N02 — controle negativo: a variante pré-correção mede menos,
            // provando que a medição distingue as duas cores de tema.
            expect(contrasteControle).toBeLessThan(contrasteCorrigido)
        })
    }
})
