import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { describe, it } from 'node:test'

const SCRIPT = resolve(import.meta.dirname, '../../scripts/vercel-ignore-build.sh')

function initRepo(): { root: string; webDir: string; baseSha: string } {
  const root = mkdtempSync(join(tmpdir(), 'sentinel-vercel-ignore-'))
  const webDir = join(root, 'apps/web')
  const apiDir = join(root, 'apps/api')
  mkdirSync(webDir, { recursive: true })
  mkdirSync(apiDir, { recursive: true })
  execFileSync('git', ['init', '-b', 'main'], { cwd: root })
  execFileSync('git', ['config', 'user.name', 'test'], { cwd: root })
  execFileSync('git', ['config', 'user.email', 'test@example.com'], { cwd: root })
  writeFileSync(join(webDir, 'page.tsx'), 'export default function Page() { return null }\n')
  writeFileSync(join(apiDir, 'main.py'), 'print("api")\n')
  execFileSync('git', ['add', '.'], { cwd: root })
  execFileSync('git', ['commit', '-m', 'init'], { cwd: root })
  const baseSha = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim()
  return { root, webDir, baseSha }
}

function runIgnore(cwd: string, env: Record<string, string>): number | null {
  const result = spawnSync('sh', [SCRIPT], {
    cwd,
    env: { ...process.env, ...env },
    encoding: 'utf8',
  })
  return result.status
}

describe('vercel-ignore-build.sh', () => {
  it('skips orphan paper data branches', () => {
    const { root, webDir } = initRepo()
    try {
      assert.equal(runIgnore(webDir, { VERCEL_GIT_COMMIT_REF: 'paper-state' }), 0)
      assert.equal(runIgnore(webDir, { VERCEL_GIT_COMMIT_REF: 'paper-market-data' }), 0)
    } finally {
      rmSync(root, { recursive: true, force: true })
    }
  })

  it('builds on production or missing/unreachable previous SHA', () => {
    const { root, webDir, baseSha } = initRepo()
    try {
      assert.equal(
        runIgnore(webDir, { VERCEL_ENV: 'production', VERCEL_GIT_PREVIOUS_SHA: baseSha }),
        1,
      )
      assert.equal(runIgnore(webDir, { VERCEL_ENV: 'preview', VERCEL_GIT_PREVIOUS_SHA: '' }), 1)
      assert.equal(
        runIgnore(webDir, {
          VERCEL_ENV: 'preview',
          VERCEL_GIT_PREVIOUS_SHA: '0000000000000000000000000000000000000000',
        }),
        1,
      )
    } finally {
      rmSync(root, { recursive: true, force: true })
    }
  })

  it('skips backend-only changes and builds when apps/web changes', () => {
    const { root, webDir, baseSha } = initRepo()
    try {
      writeFileSync(join(root, 'apps/api/main.py'), 'print("api v2")\n')
      execFileSync('git', ['add', 'apps/api/main.py'], { cwd: root })
      execFileSync('git', ['commit', '-m', 'backend only'], { cwd: root })
      assert.equal(
        runIgnore(webDir, { VERCEL_ENV: 'preview', VERCEL_GIT_PREVIOUS_SHA: baseSha }),
        0,
      )

      const backendSha = execFileSync('git', ['rev-parse', 'HEAD'], {
        cwd: root,
        encoding: 'utf8',
      }).trim()
      writeFileSync(join(webDir, 'page.tsx'), 'export default function Page() { return "hi" }\n')
      execFileSync('git', ['add', 'apps/web/page.tsx'], { cwd: root })
      execFileSync('git', ['commit', '-m', 'web change'], { cwd: root })
      assert.equal(
        runIgnore(webDir, { VERCEL_ENV: 'preview', VERCEL_GIT_PREVIOUS_SHA: backendSha }),
        1,
      )
    } finally {
      rmSync(root, { recursive: true, force: true })
    }
  })
})
