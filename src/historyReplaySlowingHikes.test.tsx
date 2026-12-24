import { fireEvent, render, screen } from '@testing-library/react'
import App from './App'
import { ReplayCommentsLayout } from './replayComments'
import { HistoryReplay } from './historyReplay'
import slowingData from './data/historyReplaySlowingHikesReviewed.json'

it('官方统计引用显示指标、数据期与发布日，不显示私有处理标识', () => {
  const sources = slowingData.sources.filter(source => /^(BEA-(GDP|PCE)|BLS-(CPI|employment))-/.test(source.id))
  expect(sources).toHaveLength(13)
  for (const source of sources) {
    expect(source.title).not.toMatch(/BEA-|BLS-|vintages|advance|second|third/)
    expect(source.title).toContain('发布')
    expect(source.historicalAsOfEligible).toBe(false)
  }
  expect(sources.find(source => source.id === 'BEA-GDP-2023-01-26-advance')?.title).toBe('美国GDP：2022年第四季度初估（2023年1月26日发布）')
  expect(slowingData.sources.some(source => ['PDF', 'HTML', 'Press Conference Transcript (PDF)', 'Implementation Note'].includes(source.title))).toBe(false)
  expect(slowingData.sources.find(source => source.id === 'minutes-2023-01-04-1db69592')?.title).toBe('2022年12月FOMC会议纪要（2023年1月4日公布）')
})

it('开篇复用获准样板的小标题，标题独立存储时不得截掉正文', () => {
  const { container } = render(<HistoryReplay data={slowingData} onBack={() => {}} />)
  expect(Array.from(container.querySelectorAll('[data-reviewed-heading]'), node => node.textContent)).toEqual(slowingData.marketAnalysis.conclusionHeadings)
  for (const entry of slowingData.reviewProjection.conclusion) {
    expect(container.querySelector(`[data-reviewed-text="${entry.id}"]`)?.textContent).toBe(entry.text)
  }
})

const route = '#history/inflation-qt-repricing/slowing-hikes-terminal-rate'

it('本篇与新篇不挂载行情或路径对照板块，目录和历史恢复也不再出现', () => {
  window.history.replaceState(null, '', route)
  const { container, unmount } = render(<App />)
  function checkRemoved(root: HTMLElement) {
    expect(root.querySelectorAll('#reading-paths, #reading-comparison, [data-reading-target="reading-paths"], [data-reading-target="reading-comparison"], .replay-market-paths, [aria-label="市场路径对照"], [data-chart-spec]')).toHaveLength(0)
    expect(root.textContent).not.toMatch(/真实行情路径|市场预期与现实路径对照|及市场路径对照/)
    expect(root.querySelector('[data-reading-target="reading-library"]')).not.toBeNull()
  }
  checkRemoved(container)
  const checkArticle = () => {
    const entries = container.querySelectorAll('[id$="-expectationTimeline"] [data-analysis-entry] [data-reviewed-text]')
    expect(entries).toHaveLength(67)
    expect(container.querySelectorAll('[data-reviewed-text] + * a[data-source-id]')).toHaveLength(1014)
    expect(container.textContent).toContain('1月升至33.03美元，月增0.3%')
    expect(container.textContent).toContain('库存由拖累1.19个百分点变成贡献1.46个百分点')
    expect(container.querySelectorAll('[data-reviewed-text]')).toHaveLength(237 + entries.length)
  }
  checkArticle()
  fireEvent.change(screen.getByLabelText('按日期截止查看'), { target: { value: '2023-01-15' } })
  checkRemoved(container)
  expect(container.querySelectorAll('[data-reviewed-text]')).toHaveLength(0)
  fireEvent.click(screen.getByText('恢复资料截止日'))
  checkRemoved(container)
  checkArticle()
  unmount()
  const next = render(<HistoryReplay data={{ ...slowingData, title: '后续复盘测试', startDate: '2022-12-02' }} readingControls onBack={() => {}} />)
  checkRemoved(next.container)
})

it('opens the slowing-hikes replay directly without falling back to an older period', () => {
  window.history.replaceState(null, '', route)
  render(<App />)
  expect(screen.getByRole('heading', { level: 1, name: '加息降速与终点之争' })).toBeInTheDocument()
  expect(window.location.hash).toBe(route)
})

it('navigates from the parent card into the reading layout and back to the same parent', () => {
  window.history.replaceState(null, '', '#history/inflation-qt-repricing')
  const { container } = render(<App />)
  fireEvent.click(screen.getByRole('button', { name: '进入加息降速与终点之争阶段性研究版' }))
  expect(window.location.hash).toBe(route)
  expect(container.querySelector('nav[aria-label="本篇目录"]')).not.toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '返回父阶段复盘' }))
  expect(window.location.hash).toBe('#history/inflation-qt-repricing')
  expect(screen.getByRole('button', { name: '进入加息降速与终点之争阶段性研究版' })).toBeInTheDocument()
})

it('reuses the existing public discussion and removes it in historical mode', () => {
  const { container, rerender } = render(<ReplayCommentsLayout route={route.slice(1)} historical={false}>research</ReplayCommentsLayout>)
  expect(container.querySelector('.replay-comments-panel a')?.getAttribute('href')).toBe('https://github.com/handizheng232-eng/Macro/discussions/1')
  rerender(<ReplayCommentsLayout route={route.slice(1)} historical>research</ReplayCommentsLayout>)
  expect(container.querySelector('.replay-comments-panel')).toBeNull()
})

it('uses this local article status and source boundaries rather than a published sibling notice', () => {
  const localPresentation = {
    researchStatus: '本地研究稿 · 待语义复核',
    sourceScopeNote: '知识星球按本篇网页年月范围无可选资料结项，实际0份；Wind保留20份，公众号45篇。',
    institutionNote: '机构按原始刊期署名识别，同一机构更新不增加机构票。',
  }
  const { container } = render(<HistoryReplay data={{ ...slowingData, localPresentation }} onBack={() => {}} />)
  expect(container.textContent).toContain(localPresentation.researchStatus)
  expect(container.textContent).toContain(localPresentation.sourceScopeNote)
  expect(container.textContent).toContain(localPresentation.institutionNote)
  expect(container.textContent).not.toContain('阶段性研究已发布')
  expect(container.textContent).not.toContain('知识星球历史可得待确认；不填零')
  expect(container.textContent).not.toContain('招商宏观静思录页头对应的同期研究归西部证券')
})

it('legacy chart rendering preserves DXY units and a path break for each missing observation', () => {
  const chartSpecs = slowingData.marketPaths.chartSpecs.map(spec => spec.id === 'dxy' ? { ...spec, title: '美元指数（DXY）', unit: '指数点' } : spec)
  const { container } = render(<HistoryReplay legacyMarketSections data={{ ...slowingData, marketPaths: { ...slowingData.marketPaths, chartSpecs } }} onBack={() => {}} />)
  const chart = container.querySelector('[data-chart-spec="dxy"]')!
  expect(chart.querySelector('h3')).toHaveTextContent('美元指数（DXY）')
  expect(chart.textContent).toContain('纵轴：指数点')
  const observations = slowingData.marketPaths.series.find(series => series.id === 'DXY')!.observations
  const starts = observations.filter((point, index) => point.value !== null && (index === 0 || observations[index - 1].value === null)).length
  expect(chart.querySelectorAll('circle')).toHaveLength(observations.filter(point => point.value !== null).length)
  expect(chart.querySelector('[data-series-id="DXY"]')!.getAttribute('d')!.match(/M /g)).toHaveLength(starts)
})
