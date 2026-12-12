import { fireEvent, render, screen } from '@testing-library/react'
import { HistoryReplay } from './historyReplay'
import data from './data/historyReplaySlowingHikesReviewed.json'
it('补充稿分开呈现三个月的入选、采用、重点号缺口，阶段性发布不冒充验收', () => {
  const { container } = render(<HistoryReplay data={data} readingControls onBack={() => {}} />)
  expect(Array.from(container.querySelectorAll('[data-wechat-accepted]'), e => e.textContent)).toEqual(['36','35','35'])
  const grid = screen.getByRole('table', { name: '公众号正文采用与机构分布', hidden: true })
  expect(grid.querySelectorAll('tbody tr')).toHaveLength(3)
  expect(screen.getByRole('table', { name: '重点公众号逐号核对', hidden: true }).querySelectorAll('tbody tr')).toHaveLength(14)
  expect(container.textContent).toContain('阶段性已发布 · 重点号覆盖不足')
  expect(data.localReview.fullStageReady).toBe(false)
  expect(data.localReview.strictHistoricalEligible).toBe(false)
  expect(data.publicationAuthorized).toBe(true)
  expect(data.wechatReview35.monthly.map(row => row.used)).toEqual([27, 30, 31])
  expect(container.textContent).not.toMatch(/已父准来源储备|公众号已准|星球观点 → 现实 \/ 待验证 · 历史可得待确认|距8号/)
  expect(container.textContent).toContain('按本篇网页年月范围结项')
  expect(screen.getByRole('table', {name:'公众号逐篇用途',hidden:true}).querySelectorAll('tbody tr')).toHaveLength(106)
  expect(container.textContent).not.toMatch(/公众号45篇|正式来源每月15篇|父方已核限定研究|未获公网发布许可/)
  expect(data.sources.filter(x => x.kind === 'wechat')).toHaveLength(106)
  const citations = [...container.querySelectorAll('[data-citation-alias]')]
  expect(citations.length).toBeGreaterThan(200)
  for (const link of citations) expect(data.sources.some(x => x.citationAliases.includes(link.getAttribute('data-citation-alias')!))).toBe(true)
  fireEvent.change(screen.getByLabelText('按日期截止查看'), { target: { value: '2023-01-15' } })
  expect(container.textContent).not.toContain('开源证券')
  expect(grid.isConnected).toBe(false)
})
