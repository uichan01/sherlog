import { Button } from './ui/button'
import { Dialog, DialogClose, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from './ui/dialog'
import './startup-guidance.css'

function GuideSteps() {
  return <ol className="startup-steps">
    <li><strong>설비와 로그 경로 등록</strong></li>
    <li><strong>로그 선택과 파싱 기준 확인</strong></li>
    <li><strong>설정 확인 후 분석 시작</strong></li>
  </ol>
}

export function UsageGuide({ onSettings }: { onSettings: () => void }) {
  return <Dialog><DialogTrigger asChild><Button variant="outline" size="icon" className="usage-guide-trigger" aria-label="사용 안내" title="사용 안내"><span className="usage-guide-question" aria-hidden="true">?</span></Button></DialogTrigger>
    <DialogContent className="startup-help" aria-describedby={undefined}><DialogHeader><DialogTitle>SHERLOG 시작하기</DialogTitle></DialogHeader>
      <GuideSteps />
      <DialogClose asChild><Button onClick={onSettings}>설비·로그 경로 등록</Button></DialogClose>
    </DialogContent></Dialog>
}
