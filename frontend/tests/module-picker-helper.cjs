async function chooseModule(page,name){
 const label=name.split(' · ').at(-1)
 await page.getByRole('combobox',{name:'모듈',exact:true}).click()
 await page.getByRole('combobox',{name:'모듈 검색',exact:true}).fill(label)
 await page.getByRole('option',{name:label,exact:true}).click()
}
module.exports={chooseModule}
