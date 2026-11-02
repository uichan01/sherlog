import { Button } from './ui/button'
import { CircleHelp } from 'lucide-react'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from './ui/dialog'
import './startup-guidance.css'

function GuideSteps() {
  return <ol className="startup-steps">
    <li><strong>설비와 로그 경로 등록</strong><p>분석 설정에서 설비 식별번호와 로그에 적힌 PM 이름을 입력하고 날짜 폴더를 선택하세요. 같은 PM 이름도 설비별로 구분해요.</p></li>
    <li><strong>로그 선택과 읽는 방법 확인</strong><p>새 분석에서 모듈과 날짜를 고르고, 파싱 프로파일을 선택해 표본을 검증·승인하세요.</p></li>
    <li><strong>설정 확인 후 분석 시작</strong><p>비교 기준과 선택 내용을 확인해 작업을 접수하세요. 접수된 작업은 홈에서 상태를 확인할 수 있어요.</p></li>
  </ol>
}

export function UsageGuide({ realMode, onSettings }: { realMode: boolean; onSettings: () => void }) {
  return <Dialog><DialogTrigger asChild><Button variant="outline" size="icon" className="usage-guide-trigger" aria-label="사용 안내" title="사용 안내"><CircleHelp aria-hidden="true" /></Button></DialogTrigger>
    <DialogContent className="startup-help"><DialogHeader><DialogTitle>SHERLOG 시작하기</DialogTitle><DialogDescription>Windows에 저장된 로그를 사후 분석하는 순서예요.</DialogDescription></DialogHeader>
      {!realMode && <p className="body-2">현재 브라우저 화면은 시연용 목업이에요. 실제 폴더 선택과 분석은 Electron 앱에서 진행해 주세요.</p>}
      <GuideSteps /><p className="body-2">분석 엔진이 연결되지 않으면 화면의 오류 안내에서 다시 연결할 수 있어요. 기존 결과 폴더는 삭제하거나 덮어쓰지 마세요.</p>
      <DialogClose asChild><Button onClick={onSettings}>설비·로그 경로 등록</Button></DialogClose>
    </DialogContent></Dialog>
}
