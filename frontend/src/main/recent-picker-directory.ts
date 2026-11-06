import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'

export class RecentPickerDirectory {
  private readonly file: string

  constructor(userDataDirectory: string) {
    this.file = join(userDataDirectory, 'last-picker-directory.txt')
  }

  get(): string | undefined {
    try {
      let directory = readFileSync(this.file, 'utf8').trim()
      while (directory) {
        if (existsSync(directory) && statSync(directory).isDirectory()) return directory
        const parent = dirname(directory)
        if (parent === directory) break
        directory = parent
      }
    } catch { /* No previous selection or the saved path is unavailable. */ }
    return undefined
  }

  remember(selectedPath: string, isDirectory: boolean): void {
    const directory = isDirectory ? selectedPath : dirname(selectedPath)
    try {
      if (!statSync(directory).isDirectory()) return
      mkdirSync(dirname(this.file), { recursive: true })
      writeFileSync(this.file, directory, 'utf8')
    } catch { /* Selection still succeeds when the recent location cannot be saved. */ }
  }
}
