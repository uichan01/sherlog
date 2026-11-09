// Isolated Electron common-shell QA; S02 paths and synthetic registration metadata, no AI calls.
const {
  _electron: electron,
  expect
} = require('@playwright/test');
const {
  resolve,
  join
} = require('node:path');
const {
  mkdtempSync,
  mkdirSync,
  writeFileSync
} = require('node:fs');
const root = resolve(__dirname, '..');
mkdirSync(join(root, 'test-results'), {recursive:true});
const dir = mkdtempSync(join(root, 'test-results/common-navigation-383-'));
const env = {
  ...process.env,
  SHERLOG_PYTHON_EXECUTABLE: process.env.SHERLOG_PYTHON_EXECUTABLE || resolve(root, '../.build/windows/dev-python/python.exe')
};
delete env.ELECTRON_RUN_AS_NODE;
delete env.ELECTRON_RENDERER_URL;
let app, page;
const findings = [];
const shot = async name => page.screenshot({
  path: join(dir, name + '.png')
});
(async () => {
  app = await electron.launch({
    args: [root, '--user-data-dir=' + join(dir, 'userData')],
    env
  });
  page = await app.firstWindow();
  await expect.poll(() => page.evaluate(() => window.sherlog.backend.getConnectionStatus()), {
    timeout: 25000
  }).toMatchObject({
    state: 'ready'
  });
  await page.setViewportSize({
    width: 1366,
    height: 768
  });
  const nav = () => page.getByRole('navigation', {
    name: '분석 메뉴',
    exact: true
  });
  for (const name of ['공정 분석', '이상 분석', '모듈 비교', '패치 비교', '기준 비교']) {
    await nav().getByRole('button', {
      name,
      exact: true
    }).click();
    await expect(nav().getByRole('button', {
      name,
      exact: true
    })).toHaveAttribute('aria-current', 'page');
    if (['공정 분석', '이상 분석'].includes(name)) await expect(page.locator('[data-analysis-page="empty-results"]')).toContainText('확인할 분석 선택');
    await nav().getByRole('button', {
      name: '홈',
      exact: true
    }).click();
  }
  const team = resolve(root, '../synthetic_logs/team');
  const seeded = await page.evaluate(async team => {
    const api = window.sherlog.backend,
      c = await api.getSettings({});
    return api.replaceSettings({
      if_match: c.etag,
      body: {
        ...c.data,
        modules: Array.from({
          length: 12
        }, (_, i) => ({
          module_id: null,
          equipment_id: 'QA-EQUIPMENT-' + String(i + 1).padStart(2, '0') + (i === 11 ? 'L'.repeat(80) : ''),
          pm: i === 11 ? 'Module1_' + 'A'.repeat(96) : 'Module1',
          aliases: ['PM1'],
          root: {
            path_template: team + '/{날짜}/PM1',
            source_type: 'SYNTHETIC',
            masking_scope: 'team synthetic, registration metadata QA only'
          },
          alarm_root: {
            path_template: team + '/Module1_alarm/{날짜}.log',
            source_type: 'SYNTHETIC',
            masking_scope: 'team synthetic'
          },
          default_profile_version: null,
          default_baselines: []
        })),
        default_module_id: null,
        alarm_roots: {}
      }
    });
  }, team);
  expect(seeded.ok).toBeTruthy();
  await page.reload();
  await expect.poll(() => page.evaluate(() => window.sherlog.backend.getConnectionStatus())).toMatchObject({
    state: 'ready'
  });
  const search = page.getByRole('combobox', {
    name: '화면 및 모듈 검색',
    exact: true
  });
  await search.fill('없는화면XYZ');
  await expect(page.getByRole('listbox')).toContainText('일치하는 화면이나 모듈이 없음');
  await search.press('Escape');
  await expect(page.getByRole('listbox')).toHaveCount(0);
  await search.fill('Module1');
  await expect(page.getByRole('option')).toHaveCount(8);
  const options = await page.getByRole('option').allTextContents();
  expect(new Set(options).size).toBe(8);
  expect(options.every(text => text.includes('설비: QA-EQUIPMENT-'))).toBeTruthy();
  findings.push({
    check: 'same PM on different equipment',
    options
  });
  await shot('duplicate-equipment-search');
  await search.press('Escape');
  await search.press('Escape');
  await search.fill('QA-EQUIPMENT-12');
  await expect(page.getByRole('option')).toHaveCount(1);
  const longOption = page.getByRole('option');
  await expect(longOption.locator('span').first()).toHaveAttribute('title', /QA-EQUIPMENT-12L{80}/);
  expect(await longOption.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await shot('long-module-search');
  findings.push({check:'long equipment and PM labels remain inside the search panel',passed:true});
  await search.press('Escape');
  await search.press('Escape');
  await search.fill('QA-EQUIPMENT-02');
  await expect(page.getByRole('option')).toHaveCount(1);
  await expect(page.getByRole('option')).toContainText('Module1');
  await search.press('Enter');
  await expect(page.locator('.settings-main')).toBeVisible();
  await expect(search).toHaveValue('');
  await nav().getByRole('button', {
    name: '홈',
    exact: true
  }).click();
  await search.fill('PM1');
  await expect(page.getByRole('option')).toHaveCount(8);
  await search.press('ArrowDown');
  await expect(page.getByRole('option').nth(1)).toHaveAttribute('aria-selected', 'true');
  await search.press('ArrowUp');
  await expect(page.getByRole('option').nth(0)).toHaveAttribute('aria-selected', 'true');
  await search.press('ArrowUp');
  await expect(page.getByRole('option').nth(7)).toHaveAttribute('aria-selected', 'true');
  await search.press('Escape');
  await expect(page.getByRole('listbox')).toHaveCount(0);
  await search.press('Escape');
  await expect(search).toHaveValue('');
  await search.fill('분석');
  const resultCount = await page.getByRole('option').count();
  findings.push({
    check: 'empty result badges',
    resultCount,
    badges: await page.getByRole('option').filter({
      hasText: '결과 필요'
    }).count()
  });
  await search.press('Escape');
  await search.press('Escape');
  await expect(search).toHaveValue('');
  const help = page.getByRole('button', {
    name: '사용 안내',
    exact: true
  });
  await help.click();
  const dialog = page.getByRole('dialog', {
    name: 'SHERLOG 시작하기',
    exact: true
  });
  await expect(dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(help).toBeFocused();
  await help.click();
  await dialog.getByRole('button', {
    name: '설비·로그 경로 등록',
    exact: true
  }).click();
  await expect(page.locator('.settings-main')).toBeVisible();
  await page.getByRole('tab', {
    name: '분석 기본값',
    exact: true
  }).click();
  const retention = page.getByRole('spinbutton', {
    name: '보관할 분석 결과 수',
    exact: true
  });
  const original = await retention.inputValue();
  await retention.fill(String(Number(original) + 1));
  await page.getByRole('banner').getByRole('button', {
    name: '홈',
    exact: true
  }).click();
  const leave = page.getByRole('dialog', {
    name: '저장하지 않은 변경',
    exact: true
  });
  await expect(leave).toBeVisible();
  await leave.getByRole('button', {
    name: '계속 편집',
    exact: true
  }).click();
  await expect(retention).toHaveValue(String(Number(original) + 1));
  await search.fill('홈');
  await search.press('Enter');
  await expect(leave).toBeVisible();
  await leave.getByRole('button', {
    name: '변경 버리고 계속',
    exact: true
  }).click();
  await expect(page.locator('[data-analysis-page="home"]')).toBeVisible();
  findings.push({
    check: 'guide CTA, breadcrumb/search unsaved-change guards',
    passed: true
  });
  for (const [width, height] of [[1366, 768], [1920, 1080]]) {
    await page.setViewportSize({
      width,
      height
    });
    for (const theme of ['light', 'dark']) {
      const actual = await page.locator('html').getAttribute('data-theme');
      if (actual !== theme) await page.getByRole('button', {
        name: theme === 'dark' ? '다크 테마로 전환' : '라이트 테마로 전환',
        exact: true
      }).click();
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      const rects = await page.getByRole('navigation', {
        name: '분석 메뉴',
        exact: true
      }).evaluate(el => {
        const r = el.getBoundingClientRect();
        return {
          nav: {
            top: r.top,
            bottom: r.bottom,
            height: r.height
          },
          items: [...el.querySelectorAll('button')].map(b => {
            const q = b.getBoundingClientRect();
            return {
              label: b.getAttribute('aria-label'),
              top: q.top,
              bottom: q.bottom,
              clipped: q.top < r.top || q.bottom > r.bottom
            };
          })
        };
      });
      expect(rects.items.every(i => !i.clipped)).toBeTruthy();
      await expect(nav()).toHaveCSS('background-color', theme === 'dark' ? 'rgb(20, 21, 24)' : 'rgb(255, 255, 255)');
      findings.push({
        width,
        height,
        theme,
        ...rects
      });
      await shot(`home-${width}-${theme}`);
    }
  }
  await nav().getByRole('button', {
    name: '분석 설정',
    exact: true
  }).click();
  await page.getByRole('tablist', {
    name: '분석 설정 탭',
    exact: true
  }).getByRole('tab').first().click();
  await expect(page.locator('.settings-main').getByText('확인 중', {
    exact: true
  })).toHaveCount(0, {
    timeout: 30000
  });
  await nav().getByRole('button', {
    name: '홈',
    exact: true
  }).click();
  const submitted = await page.evaluate(async moduleId => {
    const api = window.sherlog.backend,
      profiles = await api.listProfiles({
        query: {
          limit: 100
        }
      });
    if (!profiles.ok) throw Error(profiles.error.code);
    const profile = profiles.data.items.find(p => p.builtin === 'latest');
    if (!profile) throw Error('Missing built-in profile');
    return api.createJob({
      body: {
        module_id: moduleId,
        target_date: '20261006',
        profile_version: profile.profile_version,
        mode: 'full'
      }
    });
  }, seeded.data.modules[0].module_id);
  if (!submitted.ok) throw Error(JSON.stringify({
    code: submitted.error.code,
    details: submitted.error.details
  }));
  let actualJob;
  await expect.poll(async () => {
    const r = await page.evaluate(id => window.sherlog.backend.getJob({
      path: {
        job_id: id
      }
    }), submitted.data.job_id);
    expect(r.ok).toBeTruthy();
    actualJob = r.data;
    return ['completed', 'failed', 'cancelled'].includes(actualJob.status);
  }, {
    timeout: 120000,
    intervals: [250, 500, 1000]
  }).toBe(true);
  expect(actualJob.status).toBe('completed');
  await page.reload();
  await page.getByRole('button', {
    name: actualJob.job_id + ' 결과 보기',
    exact: true
  }).click();
  await nav().getByRole('button', {
    name: '이상 분석',
    exact: true
  }).click();
  await expect(nav().getByRole('button', {
    name: '이상 분석',
    exact: true
  })).toContainText('전체');
  await expect(page.locator('.selection-breadcrumb')).toContainText('이상 분석');
  await shot('s02-anomaly-scope');
  findings.push({
    check: 'S02 real completed analysis, anomaly scope and breadcrumb',
    job_id: actualJob.job_id,
    files: actualJob.files_total,
    lines: actualJob.lines_read,
    passed: true
  });
  await nav().getByRole('button', {
    name: '홈',
    exact: true
  }).click();
  await app.close();
  app = null;
  app = await electron.launch({
    args: [root, '--user-data-dir=' + join(dir, 'userData')],
    env
  });
  page = await app.firstWindow();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  findings.push({
    check: 'theme persisted',
    passed: true
  });
  await app.close();
  app = null;
  app = await electron.launch({
    args: [root, '--user-data-dir=' + join(dir, 'engine-off')],
    env: {
      ...env,
      SHERLOG_PYTHON_EXECUTABLE: join(dir, 'missing-python.exe')
    }
  });
  page = await app.firstWindow();
  await expect(page.getByRole('alert', {
    name: '분석 엔진 연결',
    exact: true
  })).toBeVisible();
  await page.getByRole('button', {
    name: '사용 안내',
    exact: true
  }).click();
  await expect(page.getByRole('dialog', {
    name: 'SHERLOG 시작하기',
    exact: true
  })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('combobox', {
    name: '화면 및 모듈 검색',
    exact: true
  }).fill('분석 설정');
  await page.getByRole('combobox', {
    name: '화면 및 모듈 검색',
    exact: true
  }).press('Enter');
  await expect(page.locator('.settings-main')).toBeVisible();
  findings.push({
    check: 'engine failed: help and navigation remain usable',
    passed: true
  });
  await shot('engine-off-settings');
  writeFileSync(join(dir, 'audit.json'), JSON.stringify(findings, null, 2));
  console.log(JSON.stringify({
    directory: dir,
    findings
  }));
})().catch(e => {
  console.error(e);
  process.exitCode = 1;
}).finally(async () => {
  await app?.close();
});
