import { existsSync } from 'node:fs'
import { join } from 'node:path'

type Context = { isPackaged: boolean; resourcesPath: string; appPath: string; platform: string; pythonExecutable?: string; disableUserSite?: boolean }

export function backendLaunch(context: Context): { command: string; args: string[]; cwd: string } {
  if (context.isPackaged) {
    const directory = join(context.resourcesPath, 'backend')
    return { command: join(directory, 'python', 'python.exe'),
      args: [...(context.disableUserSite ? ['-s'] : []), '-B', '-X', 'utf8', '-m', 'api'], cwd: join(directory, 'app') }
  }
  const directory = join(context.appPath, '..', 'backend')
  const virtualPython = join(directory, '.venv', context.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
  return { command: context.pythonExecutable || (existsSync(virtualPython) ? virtualPython : 'python'),
    args: ['-B', '-X', 'utf8', '-m', 'api'], cwd: directory }
}
