import { existsSync, readFileSync } from 'node:fs'
import { registerHooks } from 'node:module'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import ts from 'typescript'

const unitDir = path.dirname(fileURLToPath(import.meta.url))
const webRoot = path.resolve(unitDir, '../..')

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      (specifier.startsWith('./') || specifier.startsWith('../'))
      && !path.extname(specifier)
      && context.parentURL?.startsWith(pathToFileURL(webRoot).href)
    ) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL))
      const candidateTs = path.resolve(parentDir, `${specifier}.ts`)
      if (existsSync(candidateTs)) {
        return {
          url: pathToFileURL(candidateTs).href,
          shortCircuit: true,
        }
      }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.ts') && url.startsWith(pathToFileURL(webRoot).href)) {
      const filePath = fileURLToPath(url)
      const source = readFileSync(filePath, 'utf8')
      const { outputText } = ts.transpileModule(source, {
        compilerOptions: {
          module: ts.ModuleKind.ESNext,
          target: ts.ScriptTarget.ES2022,
        },
        fileName: filePath,
      })
      return {
        format: 'module',
        source: outputText,
        shortCircuit: true,
      }
    }
    return nextLoad(url, context)
  },
})
