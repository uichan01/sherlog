import { app, BrowserWindow, dialog, ipcMain, safeStorage, session, type OpenDialogOptions } from 'electron'
import { release, version } from 'node:os'
import { basename, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { SELECT_FOLDER_CHANNEL, SELECT_ALARM_FILE_CHANNEL, type FolderSelection } from '../shared/desktop'
import { loadAiConnection } from './ai-connection'
import { AiConnectionStore } from './ai-connection-storage'
import { registerAiConnectionIpc } from './ai-connection-ipc'
import { BackendController } from './backend-controller'
import { registerBackendIpc, trustedFrame } from './backend-ipc'
import { backendLaunch } from './backend-launch'
import { registerTimelineExportIpc } from './timeline-export-ipc'
import { RecentPickerDirectory } from './recent-picker-directory'
import { code, debugLog, errorFields, startDebugLog } from './debug-log'

let mainWindow: BrowserWindow | null = null
let rendererAddress = ''
let backend: BackendController | null = null
let quitReady = false
let quitting = false
process.on('uncaughtExceptionMonitor', error => debugLog('main_exception', errorFields(error)))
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
      throw new Error('개발 화면은 로컬 개발 서버에서만 열림')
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
  win.webContents.on('render-process-gone', (_event, details) => debugLog('renderer_gone', { reason: details.reason, code: details.exitCode }))
  win.webContents.on('did-fail-load', (_event, errorCode) => debugLog('renderer_load_failed', { code: errorCode }))
  win.webContents.on('preload-error', (_event, _path, error) => debugLog('preload_error', errorFields(error)))
  win.on('unresponsive', () => debugLog('renderer_unresponsive'))
  // Renderer errors: the error type and place only. The message text can carry screen data.
  win.webContents.on('console-message', (event, ...legacy: unknown[]) => {
    const [level, message, line, source] = legacy
    if (event.level !== 'error' && level !== 3) return
    const detail = event.message ?? (typeof message === 'string' ? message : '')
    const sourceId = event.sourceId ?? (typeof source === 'string' ? source : '')
    const type = /^Uncaught (\w+)/.exec(detail)?.[1]
    debugLog('renderer_error', { type: type ? code(type) : null, source: basename(sourceId.replace(/\\/g, '/')),
      line: event.lineNumber ?? (typeof line === 'number' ? line : null) })
  })
  win.webContents.on('will-navigate', (event, url) => {
    if (url !== rendererUrl) event.preventDefault()
  })
  void win.loadURL(rendererUrl)
}

app.whenReady().then(() => {
  if (!primary) return
  startDebugLog(join(app.getPath('userData'), 'logs'))
  debugLog('app_start', { version: app.getVersion(), electron: process.versions.electron, chrome: process.versions.chrome,
    os: `${version()} ${release()}`, arch: process.arch, packaged: app.isPackaged })
  backend = new BackendController({ ...backendLaunch({ isPackaged: app.isPackaged,
    resourcesPath: process.resourcesPath, appPath: app.getAppPath(), platform: process.platform,
    pythonExecutable: process.env.SHERLOG_PYTHON_EXECUTABLE, disableUserSite: process.versions.electron.startsWith('22.') }),
    resultDirectory: join(app.getPath('userData'), 'results'),
    aiConnection: () => loadAiConnection(app.getPath('userData')) })
  const aiStore = new AiConnectionStore(app.getPath('userData'), {
    isEncryptionAvailable:()=>safeStorage.isEncryptionAvailable() && (process.platform!=='linux'||safeStorage.getSelectedStorageBackend()!=='basic_text'),
    encryptString:value=>safeStorage.encryptString(value), decryptString:value=>safeStorage.decryptString(value)
  })
  const aiChanging = registerAiConnectionIpc(ipcMain,aiStore,backend,event=>trustedFrame(event,mainWindow,rendererAddress))
  registerBackendIpc(ipcMain, backend, event => trustedFrame(event, mainWindow, rendererAddress), aiChanging)
  const cancelExport=registerTimelineExportIpc(ipcMain,backend,event=>trustedFrame(event,mainWindow,rendererAddress),async()=>{
    const result=await dialog.showSaveDialog(mainWindow!,{title:'현재 타임라인 CSV 저장',defaultPath:'sherlog-timeline.csv',filters:[{name:'CSV',extensions:['csv']}]})
    return result.canceled?null:result.filePath||null
  })
  app.on('before-quit',cancelExport)
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false))
  session.defaultSession.setPermissionCheckHandler(() => false)
  let selecting = false
  const recentPickerDirectory = new RecentPickerDirectory(app.getPath('userData'))
  function registerPicker(channel: string, options: OpenDialogOptions, errorMessage: string) {
  ipcMain.handle(channel, async (event): Promise<FolderSelection> => {
    const win = mainWindow
    if (!win || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame) {
      throw new Error('허용되지 않은 요청')
    }
    if (selecting) return { status: 'cancelled' }
    selecting = true
    try {
      const defaultPath = recentPickerDirectory.get()
      const result = await dialog.showOpenDialog(win, defaultPath ? { ...options, defaultPath } : options)
      if (result.canceled || !result.filePaths[0]) return { status: 'cancelled' }
      recentPickerDirectory.remember(result.filePaths[0], options.properties?.includes('openDirectory') ?? false)
      return { status: 'selected', path: result.filePaths[0] }
    } catch {
      return { status: 'error', message: errorMessage }
    } finally { selecting = false }
  })
  }
  registerPicker(SELECT_FOLDER_CHANNEL, { title:'로그 폴더 선택', buttonLabel:'폴더 선택', properties:['openDirectory'] }, '폴더 선택창 열기 실패 · 잠시 후 다시 선택')
  registerPicker(SELECT_ALARM_FILE_CHANNEL, { title:'알람 로그 파일 선택', buttonLabel:'파일 선택', properties:['openFile'], filters:[{name:'로그 파일',extensions:['log','txt']}] }, '알람 파일 선택창 열기 실패 · 잠시 후 다시 선택')
  createWindow()
  void backend.start()
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow() })
})

app.on('child-process-gone', (_event, details) => debugLog('child_process_gone', { type: details.type, reason: details.reason, code: details.exitCode }))
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit() })
app.on('before-quit', event => {
  if (quitReady || !backend) return
  event.preventDefault()
  if (quitting) return
  quitting = true
  debugLog('app_quit')
  void backend.stop().finally(() => { quitReady = true; app.quit() })
})
