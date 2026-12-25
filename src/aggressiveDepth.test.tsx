import { createHash } from 'node:crypto'
import { cleanup, fireEvent, render } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { HistoryReplay, type HistoryReplayData, type ReplayAnalysisEntry } from './historyReplay'
import page from './data/historyReplayAggressiveHikesQt.json'
import prior from './data/policyRealityLegacy.fixture.json'
import policy from './data/policyRealityExpected.fixture.json'

const months = ['2022-06', '2022-07', '2022-08', '2022-09', '2022-10', '2022-11']
const leaves = (block: ReplayAnalysisEntry) => block.reviewedParagraphs ?? [block]
const route = 'history/inflation-qt-repricing/aggressive-hikes-qt'
afterEach(cleanup)

it('reconstructs each live question month by month without changing the historical evidence boundary', () => {
  expect(page.localReview.publicReleaseAllowed).toBe(true)
  expect(page.reviewProjection.publicationAuthorized).toBe(true)
  expect(page.localReview.fullStageReady || page.localReview.strictHistoricalEligible).toBe(false)
  expect(page.localReview.verifiedCoverage).toEqual(prior.localReview.verifiedCoverage)
  expect(page.marketPaths).toEqual(prior.marketPaths)
  expect(page.sources.slice(0, prior.sources.length)).toEqual(prior.sources)
  expect(page.sources.every(s => !s.historicalAsOfEligible && s.firstAvailableDate === null)).toBe(true)
  const sections = page.marketAnalysis.sections
  expect(sections.map(s => s.title)).toEqual(['货币政策', '通胀', '增长与就业', '美债收益率曲线', '美元'])
  for (const [i, s] of sections.entries()) {
    expect(Object.keys(s.deepDive)).toEqual(Object.keys(prior.marketAnalysis.sections[i].deepDive))
    const monthly = s.periodSummary.reviewedParagraphs.filter(p => p.month)
    expect([...new Set(monthly.map(p => p.month))]).toEqual(months)
    expect(monthly).toEqual(page.reviewProjection.monthlyProgress[i].paragraphs)
    expect(s.periodSummary.paragraphs).toEqual(s.periodSummary.reviewedParagraphs.map(p => p.text))
    for (const blocks of [s.deepDive.expectationTimeline, s.deepDive.realityTimeline]) {
      expect(blocks.map(b => b.month)).toEqual(months)
      for (const block of blocks) {
        expect(block.title.length).toBeGreaterThan(4)
        const items = leaves(block)
        expect(items.map(p => p.text).join('\n\n')).toBe(block.text)
        expect([...new Set(items.flatMap(p => p.sourceIds))]).toEqual(block.sourceIds)
      }
    }
    if (i < 3) expect(s.deepDive.realityTimeline.every(b => leaves(b).length >= 3)).toBe(true)
    if (i === 1 || i === 2) for (const m of months) {
      const sources = monthly.filter(p => p.month === m).flatMap(p => p.sourceIds)
      const used = page.sources.filter(r => sources.includes(r.id))
      expect(used.some(r => r.kind === '机构研究' && r.date.startsWith(m))).toBe(true)
      expect(used.some(r => ['BLS', 'BEA'].includes(r.publisher) && r.date.startsWith(m))).toBe(true)
    }
  }
  for (const [i, b] of policy.months.entries()) {
    const current = leaves(sections[0].deepDive.realityTimeline[i])
    expect(current.filter(p => p.id.startsWith('PR01-'))).toEqual(b.reviewedParagraphs)
  }
  const all = sections.map(s => s.deepDive.realityTimeline.map(b => b.text).join(''))
  expect(all[0]).toMatch(/准备金/)
  expect(all[1]).toMatch(/业主等价租金/)
  expect(all[2]).toMatch(/国内总收入|GDI/)
  expect(all[3]).toMatch(/通胀补偿/)
  expect(all[4]).toMatch(/掉期/)
  expect(createHash('sha256').update(JSON.stringify(page.marketPaths)).digest('hex')).toEqual(createHash('sha256').update(JSON.stringify(prior.marketPaths)).digest('hex'))
})

it('shows the new reading edition, with independent citations and history isolation', () => {
  const data: HistoryReplayData = page
  const { container } = render(<HistoryReplay data={data} readingControls commentRoute={route} onBack={() => {}} />)
  expect(container.textContent).toContain('五主题深化 · 阶段性已发布')
  expect(container.textContent).toContain('本篇已获阶段性公网发布授权')
  expect(container.textContent).not.toMatch(/本地审阅|尚未替换线上稿|未获公网发布许可|真实行情路径|市场预期与现实路径对照|来源未映射/)
  const texts = [...container.querySelectorAll<HTMLElement>('[data-reviewed-text]')]
  const all = [...page.reviewProjection.conclusion, ...page.marketAnalysis.sections.flatMap(s => [
    ...s.periodSummary.reviewedParagraphs, ...Object.values(s.deepDive).flat().flatMap(leaves),
    ...Object.entries(s.aspectSummaries).map(([key,p]) => ({id:`aspect-${s.id}-${key}`, ...p})),
  ])]
  const byId = new Map(all.map(p => [p.id, p]))
  expect(byId.size).toEqual(all.length)
  expect(texts.length).toEqual(all.length)
  for (const el of texts) {
    const p = byId.get(el.dataset.reviewedText!)!
    const heading = el.previousElementSibling?.matches('[data-reviewed-heading]') ? el.previousElementSibling.textContent + '｜' : ''
    expect(heading + el.textContent).toBe(p.text.replace(/\*\*([^*]+)\*\*/g, '$1'))
    expect(p.sourceIds.length).toBeGreaterThan(0)
    expect([...el.nextElementSibling!.querySelectorAll('a[data-source-id]')].map(e => e.getAttribute('data-source-id'))).toEqual(p.sourceIds)
  }
  expect(container.querySelector('.replay-comments-panel')).not.toBeNull()
  const books = [...container.querySelectorAll('.replay-source')].map(el => el.id)
  expect(books.sort()).toEqual(page.sources.map(s => `bibliography-${s.id}`).sort())
  expect(new Set(books).size).toBe(books.length)
  const select = container.querySelector('#replay-cutoff')!
  fireEvent.change(select, {target:{value:'2022-09-12'}})
  expect(container.querySelector('[data-reviewed-text], [data-source-id], .replay-comments-panel, [data-month-mirror], [data-wind-accepted], .replay-source')).toBeNull()
  fireEvent.change(select, {target:{value:page.asOf}})
  expect(container.querySelectorAll('[data-reviewed-text]')).toHaveLength(all.length)
  expect(container.querySelectorAll('.replay-source')).toHaveLength(books.length)
  expect(container.textContent).not.toMatch(/真实行情路径|市场预期与现实路径对照/)
})
