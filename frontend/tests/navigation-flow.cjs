const {expect}=require('@playwright/test')
const {pinMenu}=require('./menu-helper.cjs')
// Uses the current result and changes only an unsaved draft; never writes settings.
exports.navigationFlow=async function(page,{actual=false}={}){
 await pinMenu(page);const nav=()=>page.getByRole('navigation',{name:'분석 메뉴',exact:true})
 const settings=page.locator('.settings-main'),main=page.locator(actual?'.actual-result-main':'[data-analysis-page="results"] .result-main')
 await nav().getByRole('button',{name:'분석 설정',exact:true}).click()
 await expect(settings).toBeVisible()
 for(const name of ['공정 분석','이상 분석'])await expect(nav().getByRole('button',{name,exact:true})).toBeEnabled()
 if(actual){for(const name of ['모듈 비교','정상 기준'])await expect(nav().getByRole('button',{name,exact:true})).toBeEnabled()}
 // Real settings now have equipment-scoped alarms. Use a draft-only policy field
 // so this navigation check also works when no equipment has been registered.
 if(actual)await settings.getByRole('tab',{name:'분석 기본값',exact:true}).click()
 const path=settings.getByRole(actual?'spinbutton':'textbox',{name:actual?'보관할 분석 결과 수':'알람 로그 파일',exact:true}),original=await path.inputValue()
 const edited=actual?String(Number(original)+1):'D:\\UNSAVED_NAVIGATION_TEST\\{날짜}.log'
 await path.fill(edited)
 const anomaly=nav().getByRole('button',{name:'이상 분석',exact:true})
 await anomaly.focus();await anomaly.press('Enter')
 const dialog=page.getByRole('dialog',{name:'저장하지 않은 변경',exact:true})
 await expect(dialog).toBeVisible();await dialog.getByRole('button',{name:'계속 편집',exact:true}).click()
 await expect(dialog).not.toBeVisible();await expect(path).toHaveValue(edited);await expect(anomaly).toBeFocused()
 await anomaly.press('Enter');await dialog.getByRole('button',{name:'변경 버리고 계속',exact:true}).click()
 await expect(main).toBeVisible();await expect(nav().getByRole('button',{name:'이상 분석',exact:true})).toHaveAttribute('aria-current','page')
 await nav().getByRole('button',{name:'홈',exact:true}).click();await nav().getByRole('button',{name:'이상 분석',exact:true}).click()
 await expect(main).toBeVisible();await expect(nav().getByRole('button',{name:'이상 분석',exact:true})).toHaveAttribute('aria-current','page')
 await nav().getByRole('button',{name:'분석 설정',exact:true}).click();if(actual)await settings.getByRole('tab',{name:'분석 기본값',exact:true}).click();await expect(path).toHaveValue(original)
 const sections=actual?['공정 분석','이상 분석']:['공정 분석','이상 분석','모듈 비교','정상 기준']
 for(const name of sections){await nav().getByRole('button',{name,exact:true}).click();await expect(main).toBeVisible();await expect(nav().getByRole('button',{name,exact:true})).toHaveAttribute('aria-current','page');await nav().getByRole('button',{name:'분석 설정',exact:true}).click()}
 await nav().getByRole('button',{name:'홈',exact:true}).click();await nav().getByRole('button',{name:'공정 분석',exact:true}).click()
 await expect(main).toBeVisible();await expect(nav().getByRole('button',{name:'공정 분석',exact:true})).toHaveAttribute('aria-current','page')
}
