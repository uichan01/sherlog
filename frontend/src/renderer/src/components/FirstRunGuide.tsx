import { Button } from './ui/button'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from './ui/dialog'
import './startup-guidance.css'

function GuideSteps() {
  return <ol className="startup-steps">
    <li><strong>설비와 로그 경로 등록</strong><p>분석 설정 › 모듈 추가: 설비 식별번호 입력 → 날짜 폴더들이 든 로그 루트 폴더 선택 → 찾은 모듈 선택 후 등록. 다른 PC의 모듈은 '다른 경로 추가'로 함께 등록. 알람 로그는 모듈마다 폴더 지정.</p></li>
    <li><strong>로그 선택과 읽는 방법 확인</strong><p>새 분석: 모듈과 날짜 선택(날짜 하나 = 분석 1건) → 파싱 프로파일 선택(기본 프로파일 제공, AI 없이 사용 가능)과 표본 검증 결과 확인.</p></li>
    <li><strong>설정 확인 후 분석 시작</strong><p>비교 기준(선택)과 선택 내용 확인 후 접수. 진행 상태는 홈에서 확인.</p></li>
  </ol>
}

export function UsageGuide({ realMode, onSettings }: { realMode: boolean; onSettings: () => void }) {
  return <Dialog><DialogTrigger asChild><Button variant="outline" size="icon" className="usage-guide-trigger" aria-label="사용 안내" title="사용 안내"><span className="usage-guide-question" aria-hidden="true">?</span></Button></DialogTrigger>
    <DialogContent className="startup-help"><DialogHeader><DialogTitle>SHERLOG 시작하기</DialogTitle><DialogDescription>Windows에 저장된 로그의 사후 분석 순서</DialogDescription></DialogHeader>
      {!realMode && <p className="body-2">브라우저 화면은 시연용 목업 · 실제 폴더 선택과 분석은 Electron 앱에서</p>}
      <GuideSteps /><p className="body-2">분석 엔진 연결이 끊기면 화면의 오류 안내에서 다시 연결</p>
      <DialogClose asChild><Button onClick={onSettings}>설비·로그 경로 등록</Button></DialogClose>
    </DialogContent></Dialog>
}
