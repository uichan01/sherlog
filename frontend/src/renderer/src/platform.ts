import type { FolderSelection } from '../../shared/desktop'

export const isDesktop = Boolean(window.sherlog)

export async function selectFolder(): Promise<FolderSelection> {
  if (window.sherlog) return window.sherlog.selectFolder()
  // 브라우저는 로컬 절대 경로를 읽지 않는다. 실제 선택과 구분하는 고정 목업이다.
  return { status: 'selected', path: 'MOCK:/SHERLOG/20261014/Module1' }
}

export async function selectAlarmFile(): Promise<FolderSelection> {
  if (window.sherlog) return window.sherlog.selectAlarmFile()
  return { status: 'selected', path: 'D:\\SCAMS\\Alarm\\20261014.log' }
}
