import { fireEvent, render, screen } from '@testing-library/react'
import App from './App'

const parent = '#history/inflation-qt-repricing'
const route = `${parent}/bank-stress-tightening`

it('从原分期卡片进入银行压力复盘，返回同一父时期', () => {
  window.history.replaceState(null, '', parent)
  render(<App />)
  fireEvent.click(screen.getByRole('button', { name: '进入银行压力与紧缩权衡复盘' }))
  expect(window.location.hash).toBe(route)
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('银行压力与紧缩权衡')
  fireEvent.click(screen.getByRole('button', { name: '返回父阶段复盘' }))
  expect(window.location.hash).toBe(parent)
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('通胀反击、QT与利率体系重估')
})

it('直接访问深化发布稿：逐段引文、五主题八栏和公共讨论，历史截止与恢复不泄漏', () => {
  window.history.replaceState(null, '', `?release=pandemic-f6115e59ed2a${route}`)
  const { container } = render(<App />)
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('银行压力与紧缩权衡')
  const checkOmitted = () => {
    expect(container.textContent).not.toMatch(/真实行情路径|市场预期与现实路径对照|来源未映射/)
    expect(container.querySelector('#reading-paths,#reading-comparison,[data-reading-target="reading-paths"],[data-reading-target="reading-comparison"]')).toBeNull()
  }
  const checkReading = () => {
    expect(screen.getByLabelText('复盘公共讨论')).toBeInTheDocument()
    expect(container.querySelectorAll('[data-reviewed-heading]')).toHaveLength(6)
    const paragraphs = Array.from(container.querySelectorAll('[data-reviewed-text]'))
    expect(paragraphs.length).toBe(356)
    expect(paragraphs.every(p => p.nextElementSibling?.querySelector('a[data-source-id]'))).toBe(true)
    const balance = paragraphs.filter(p => p.textContent?.includes('113.01亿美元'))
    expect(balance).toHaveLength(1)
    expect(container.textContent).toContain('只把当月变化归结为增长转好')
    expect(container.textContent).toContain('同版4月实际可支配收入')
    expect(container.textContent).toContain('三个月折年却降到4.26%')
    expect(container.querySelectorAll('[data-reviewed-text] + * a[data-source-id]')).toHaveLength(911)
    expect(balance[0]).toHaveTextContent('9.77亿美元')
    expect(balance[0]).toHaveTextContent('第一共和银行')
    expect(Array.from(balance[0].nextElementSibling!.querySelectorAll('a[data-source-id]'), a => a.getAttribute('data-source-id'))).toEqual(['bs-h41may04', 'bs-h41may11'])
    const outlook = paragraphs.filter(p => p.textContent?.includes('7月是否重启加息'))
    expect(outlook).toHaveLength(1)
    expect(outlook[0]).toHaveTextContent('6月12日')
    expect(outlook[0]).toHaveTextContent('6月15日')
    expect(outlook[0]).toHaveTextContent('会前')
    expect(outlook[0]).toHaveTextContent('会后')
    expect(Array.from(outlook[0].nextElementSibling!.querySelectorAll('a[data-source-id]'), a => a.getAttribute('data-source-id'))).toEqual(['WX-b172871e46b663c8', 'WX-869a906b5dd2a2a0'])
    const forecastCheck = paragraphs.filter(p => p.textContent?.includes('5月整体PCE价格指数环比'))
    expect(forecastCheck).toHaveLength(1)
    expect(forecastCheck[0]).toHaveTextContent('上涨0.1%')
    expect(forecastCheck[0]).toHaveTextContent('7月的决定')
    expect(Array.from(forecastCheck[0].nextElementSibling!.querySelectorAll('a[data-source-id]'), a => a.getAttribute('data-source-id'))).toEqual(['WX-869a906b5dd2a2a0', 'bs-pce06'])
    expect(Array.from(screen.getByLabelText('审阅稿逐月渠道数量').querySelectorAll('[data-wechat-accepted]'), n => n.textContent)).toEqual(['36', '35', '40', '36'])
    const scope = screen.getByLabelText('本地真实数量与未知状态')
    expect(scope).toHaveTextContent('6月按11份结项')
    expect(scope).not.toHaveTextContent('每月12份可读候选')
    expect(scope).not.toHaveTextContent('只完成本地存档')
    expect(scope).not.toHaveTextContent('未获公网发布许可')
    expect(scope).toHaveTextContent('本篇已获阶段性公网发布授权')
    expect(container.textContent).toContain('2023年3月至6月 · 阶段总结与现实深化 · 阶段性已发布')
    expect(container.textContent).not.toMatch(/上线前审阅版|本地审阅稿，尚未发布/)
    for (let i = 0; i < 5; i++) expect(container.querySelectorAll(`[data-reading-target^="replay-topic-${i}-"]`)).toHaveLength(8)
    expect(screen.getByLabelText('审阅稿逐月渠道数量').querySelectorAll('[data-wind-accepted]')).toHaveLength(4)
    const counts = screen.getByLabelText('审阅稿逐月渠道数量')
    expect(Array.from(counts.querySelectorAll('[data-wind-accepted]'), n => n.textContent)).toEqual(['12', '12', '12', '11'])
    expect(counts.querySelector('tbody tr:last-child')).toHaveTextContent('12 / 1')
    expect(counts).not.toHaveTextContent('待核')
    expect(container.querySelectorAll('[data-reviewed-text] + * a[data-source-id^="W-B"]').length).toBeGreaterThan(8)
    expect(screen.getByLabelText('重点公众号逐号核对').querySelectorAll('tbody tr')).toHaveLength(14)
    checkOmitted()
  }
  checkReading()
  fireEvent.change(screen.getByLabelText('按日期截止查看'), { target: { value: '2023-04-11' } })
  expect(container.querySelector('[data-reviewed-text],[data-source-id],.replay-comments-panel,[data-wind-accepted]')).toBeNull()
  checkOmitted()
  fireEvent.click(screen.getByText('恢复资料截止日'))
  checkReading()
})

it('五主题预期逐月列明机构、推理与出处，历史切换不泄漏扩写内容', () => {
  window.history.replaceState(null, '', route)
  const { container } = render(<App />)
  const verify = () => {
    const cited = new Set<string>()
    for (const name of ['policy', 'inflation', 'growth', 'bonds', 'dollar']) {
      const entries = Array.from(container.querySelectorAll(`[data-analysis-entry^="block-BS-${name}-expectationTimeline-"]`))
      const months = entries.map(e => e.querySelector('time')?.dateTime)
      expect(months).toEqual([...months].sort())
      for (const month of ['2023-03', '2023-04', '2023-05', '2023-06']) {
        const reports = new Set<string>()
        for (const e of entries.filter((_, i) => months[i] === month)) {
          for (const link of e.querySelectorAll<HTMLAnchorElement>('a[data-source-id^="WX-"]')) {
            const id = link.dataset.sourceId!
            expect(link.getAttribute('href')).toBe(`#bibliography-${id}`)
            expect(document.getElementById(`bibliography-${id}`)).not.toBeNull()
            reports.add(id)
            cited.add(id)
          }
        }
        expect(reports.size, `${name} ${month}`).toBeGreaterThanOrEqual(2)
      }
    }
    expect(cited.size).toBeGreaterThanOrEqual(50)
  }
  verify()
  fireEvent.change(screen.getByLabelText('按日期截止查看'), { target: { value: '2023-03-14' } })
  expect(container.querySelector('[data-reviewed-text], [data-analysis-entry*="expectationTimeline-view-"]')).toBeNull()
  fireEvent.click(screen.getByText('恢复资料截止日'))
  verify()
})
