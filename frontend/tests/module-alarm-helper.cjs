const {expect}=require('@playwright/test')
async function skipModuleAlarms(page){
 const dialog=page.getByRole('dialog',{name:/^알람 경로 연결/})
 await expect(dialog).toBeVisible()
 for(let i=0;i<50;i++){
  if(!await dialog.isVisible())return
  await dialog.getByRole('button',{name:'건너뛰기',exact:true}).click()
 }
 await expect(dialog).not.toBeVisible()
}
module.exports={skipModuleAlarms}
