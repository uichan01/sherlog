import { app, BrowserWindow, dialog, ipcMain, session, type OpenDialogOptions } from 'electron'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { existsSync } from 'node:fs'
import { SELECT_FOLDER_CHANNEL, SELECT_ALARM_FILE_CHANNEL, type FolderSelection } from '../shared/desktop'
import { BackendController } from './backend-controller'
import { registerBackendIpc, trustedFrame } from './backend-ipc'

let mainWindow: BrowserWindow | null = null
let rendererAddress = ''
let backend: BackendController | null = null
let quitReady = false
let quitting = false
const primary = app.requestSingleInstanceLock()
if (!primary) app.quit()
else app.on('second-instance', () => { if (mainWindow?.isMinimized()) mainWindow.restore(); mainWindow?.show(); mainWindow?.focus() })

function createWindow(): void {
  const rendererFile = join(__dirname, '../renderer/index.html')
  // 패키지 앱은 개발 서버 환경변수가 남아 있어도 로컬 빌드만 연다.
  const developmentUrl = !app.isPackaged ? process.env.ELECTRON_RENDERER_URL : undefined
  if (developmentUrl) {
    const url = new URL(developmentUrl)
    if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1') {
      throw new Error('개발 화면은 로컬 개발 서버에서만 열 수 있어요.')
    }
  }
  const rendererUrl = developmentUrl || pathToFileURL(rendererFile).href
  rendererAddress = new URL(rendererUrl).href
  const win = new BrowserWindow({
    title: 'SHERLOG', width: 1360, height: 860, minWidth: 1280, minHeight: 600,
    show: false, autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true
    }
  })
  mainWindow = win
  win.once('ready-to-show', () => win.show())
  win.on('closed', () => { mainWindow = null })
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  win.webContents.on('will-navigate', (event, url) => {
    if (url !== rendererUrl) event.preventDefault()
  })
  void win.loadURL(rendererUrl)
}

app.whenReady().then(() => {
  if (!primary) return
  // 설치본: resources/python(embeddable Python) + resources/backend (scripts/stage_embed_python.py)
  const backendDirectory = app.isPackaged ? join(process.resourcesPath, 'backend') : join(app.getAppPath(), '..', 'backend')
  const virtualPython = join(backendDirectory, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
  const configuredPython = process.env.SHERLOG_PYTHON_EXECUTABLE
  const command = app.isPackaged ? join(process.resourcesPath, 'python', 'python.exe') :
    configuredPython || (existsSync(virtualPython) ? virtualPython : 'python')
  backend = new BackendController({ command, args: ['-m', 'api'], cwd: backendDirectory,
    resultDirectory: join(app.getPath('userData'), 'results') })
  registerBackendIpc(ipcMain, backend, event => trustedFrame(event, mainWindow, rendererAddress))
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false))
  session.defaultSession.setPermissionCheckHandler(() => false)
  let selecting = false
  function registerPicker(channel: string, options: OpenDialogOptions, errorMessage: string) {
  ipcMain.handle(channel, async (event): Promise<FolderSelection> => {
    const win = mainWindow
    if (!win || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame) {
      throw new Error('허용되지 않은 요청이에요.')
    }
    if (selecting) return { status: 'cancelled' }
    selecting = true
    try {
      const result = await dialog.showOpenDialog(win, options)
      if (result.canceled || !result.filePaths[0]) return { status: 'cancelled' }
      return { status: 'selected', path: result.filePaths[0] }
    } catch {
      return { status: 'error', message: errorMessage }
    } finally { selecting = false }
  })
  }
  registerPicker(SELECT_FOLDER_CHANNEL, { title:'로그 폴더 선택', buttonLabel:'폴더 선택', properties:['openDirectory'] }, '폴더 선택창을 열지 못했어요. 잠시 후 다시 선택해 주세요.')
  registerPicker(SELECT_ALARM_FILE_CHANNEL, { title:'알람 로그 파일 선택', buttonLabel:'파일 선택', properties:['openFile'], filters:[{name:'로그 파일',extensions:['log','txt']}] }, '알람 파일 선택창을 열지 못했어요. 잠시 후 다시 선택해 주세요.')
  createWindow()
  void backend.start()
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow() })
})

app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit() })
app.on('before-quit', event => {
  if (quitReady || !backend) return
  event.preventDefault()
  if (quitting) return
  quitting = true
  void backend.stop().finally(() => { quitReady = true; app.quit() })
})
