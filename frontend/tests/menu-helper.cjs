// -532: the side menu starts collapsed (display:none) and opens on hover or when pinned.
// Tests that move between screens pin it once with the header toggle; the pin is kept in localStorage.
async function pinMenu(page){const toggle=page.locator('.app-navigation-toggle');if(await toggle.getAttribute('aria-pressed')!=='true')await toggle.click()}
async function analysisMenu(scope){await pinMenu(scope.page?scope.page():scope);return scope.getByRole('navigation',{name:'분석 메뉴',exact:true})}
module.exports={pinMenu,analysisMenu}
