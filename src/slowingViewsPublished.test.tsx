import { fireEvent, render, screen } from '@testing-library/react'
import App from './App'
import published from './data/historyReplaySlowingHikesReviewed.json'

const route = '#history/inflation-qt-repricing/slowing-hikes-terminal-rate'

it('深化发布：五主题每月逐问题给出处，原预期引用不丢，历史切换后恢复', () => {
  window.history.replaceState(null, '', route)
  const { container } = render(<App />)
  const seen = new Set<string>()
  const revised = () => {
    expect(container.textContent).toContain('阶段总结与现实深化 · 阶段性已发布')
    expect(container.textContent).not.toContain('本次修订仅供本地审阅')
    for (const [i, topic] of published.marketAnalysis.sections.entries()) {
      const column = container.querySelector(`#replay-topic-${i}-expectationTimeline`)!
      const entries = [...column.querySelectorAll('[data-analysis-entry]')]
      const months = entries.map(el => el.querySelector('time')?.dateTime)
      expect(months).toEqual([...months].sort())
      for (const base of topic.deepDive.expectationTimeline) {
        const group = entries.filter((_, n) => months[n] === base.month)
        expect(group.length).toBeGreaterThanOrEqual(3)
        const cited = new Set<string>()
        for (const entry of group) {
          expect(entry.querySelector('[data-reviewed-text]')).not.toBeNull()
          const links = entry.querySelectorAll<HTMLAnchorElement>('a[data-source-id]')
          expect(links.length).toBeGreaterThan(0)
          for (const link of links) {
            const id = link.dataset.sourceId!
            expect(link.hash).toBe(`#bibliography-${id}`)
            expect(document.getElementById(`bibliography-${id}`)).not.toBeNull()
            cited.add(id)
            if (id.startsWith('wx-')) seen.add(id)
          }
        }
        for (const id of base.sourceIds) expect(cited.has(id), `${topic.title} ${base.month} ${id}`).toBe(true)
      }
    }
    expect(seen.size).toBe(81)
    expect(window.location.hash).toBe(route)
  }
  revised()
  fireEvent.change(screen.getByLabelText('按日期截止查看'), { target: { value: '2023-01-15' } })
  expect(container.querySelector('[data-reviewed-text], [data-source-id], .replay-comments-panel')).toBeNull()
  fireEvent.click(screen.getByText('恢复资料截止日'))
  seen.clear()
  revised()
})