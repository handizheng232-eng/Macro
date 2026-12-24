import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import App from './App'

const parent = '#history/inflation-qt-repricing'
const route = `${parent}/higher-for-longer`
const title = '高利率维持与长端重估'

it('从长端重估卡进入阶段性发布稿，返回通胀反击分期', () => {
  window.history.replaceState(null, '', parent)
  const { container } = render(<App />)
  fireEvent.click(screen.getByRole('button', { name: `进入${title}复盘` }))
  expect(window.location.hash).toBe(route)
  expect(container.querySelector('h1')).toHaveTextContent(title)
  fireEvent.click(screen.getByLabelText('返回父阶段复盘'))
  expect(window.location.hash).toBe(parent)
  expect(container.querySelector('h1')).toHaveTextContent('通胀反击、QT与利率体系重估')
})

it('直链复用五主题八栏和公共讨论，历史截止卸载研究、来源与留言', () => {
  window.history.replaceState(null, '', `?release=local${route}`)
  const { container } = render(<App />)
  expect(container.querySelector('h1')).toHaveTextContent(title)
  const checkReading = () => {
    expect(screen.getByLabelText('复盘公共讨论')).toBeInTheDocument()
    expect(screen.getByLabelText('本地真实数量与未知状态')).toHaveTextContent('本篇已获阶段性公网发布授权')
    expect(container.textContent).not.toMatch(/本地审阅|未获公网发布许可|上线前审阅版|来源未映射/)
    expect(container).toHaveTextContent('阶段性已发布')
    const topics = container.querySelectorAll('[data-depth="1"] > [data-reading-target] .replay-heading-text')
    expect(Array.from(topics, node => node.textContent)).toEqual(['货币政策', '通胀', '增长与就业', '美债收益率曲线', '美元'])
    topics.forEach((_, i) => {
      const fields = container.querySelectorAll(`[data-reading-target^="replay-topic-${i}-"] .replay-heading-text`)
      expect(Array.from(fields, node => node.textContent)).toEqual([
        '阶段总结', '观点 / 事前预期', '现实', '机制', '分歧 / 预期差', '市场含义', '实例 / 原文与数据', '验证条件',
      ])
    })
    const paragraphs = Array.from(container.querySelectorAll('[data-reviewed-text]'))
    expect(paragraphs).toHaveLength(334)
    expect(container.querySelectorAll('[data-month-mirror]')).toHaveLength(36)
    expect(paragraphs.every(p => p.nextElementSibling?.querySelector('a[data-source-id]'))).toBe(true)
    expect(container.textContent).not.toMatch(/真实行情路径|市场预期与现实路径对照/)
  }
  checkReading()
  fireEvent.change(screen.getByLabelText('按日期截止查看'), { target: { value: '2023-09-20' } })
  expect(container.querySelector('#reading-analysis,[data-reviewed-text],[data-source-id],[id^="bibliography-"],.replay-comments-panel,[data-wind-accepted]')).toBeNull()
  expect(container.textContent).not.toMatch(/真实行情路径|市场预期与现实路径对照/)
  fireEvent.click(screen.getByText('恢复资料截止日'))
  checkReading()
})

it('开篇引文跳转到对应书目，返回原引文且不改路由', async () => {
  window.history.replaceState(null, '', route)
  const { container } = render(<App />)
  const original = HTMLElement.prototype.scrollIntoView
  HTMLElement.prototype.scrollIntoView = vi.fn()
  const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
  try {
    fireEvent.click(screen.getByText('展开全篇大板块'))
    const link = container.querySelector<HTMLAnchorElement>('.replay-analysis-conclusion a[data-source-id]')!
    expect(link).toBeInTheDocument()
    expect(link.hash).toBe(`#bibliography-${link.dataset.sourceId}`)
    fireEvent.click(link)
    expect(document.getElementById(`bibliography-${link.dataset.sourceId}`)).toHaveFocus()
    fireEvent.click(screen.getByText('返回刚才位置'))
    await waitFor(() => expect(link).toHaveFocus())
    expect(window.location.hash).toBe(route)
  } finally {
    HTMLElement.prototype.scrollIntoView = original
    scroll.mockRestore()
  }
})
