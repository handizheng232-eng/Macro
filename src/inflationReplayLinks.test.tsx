import { fireEvent, render, screen, within } from '@testing-library/react'
import { vi } from 'vitest'
import App from './App'

const parent = '#history/inflation-qt-repricing'
const oldSearch = '?release=pandemic-f6115e59ed2a'

it('分期页首列出已可阅读的直链，不再称八段均待复盘', () => {
  window.history.replaceState(null, '', oldSearch + parent)
  const { container } = render(<App />)
  expect(container.textContent).not.toMatch(/八段均待复盘|未开始详细研究|分期方案 · 待复盘/)
  const links = within(screen.getByRole('navigation', { name: '可阅读的通胀反击复盘' }))
  for (const [title, stage] of [
    ['加息降速与终点之争', 'slowing-hikes-terminal-rate'],
    ['银行压力与紧缩权衡', 'bank-stress-tightening'],
    ['高利率维持与长端重估', 'higher-for-longer'],
  ]) {
    const link = links.getByRole('link', { name: title }) as HTMLAnchorElement
    expect(link.href).toBe(`${window.location.origin}${window.location.pathname}${oldSearch}${parent}/${stage}`)
  }
  for (const title of ['通胀降温与降息路径浮现', '通胀反复与降息等待', 'QT减速与降息准备']) {
    expect(links.queryByText(title)).toBeNull()
  }
})

it('在分期卡片进入正文后回到文首，不沿用总览的滚动位置', () => {
  window.history.replaceState(null, '', oldSearch + parent)
  const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
  vi.stubGlobal('scrollY', 1800)
  try {
    render(<App />)
    scroll.mockClear()
    fireEvent.click(screen.getByRole('button', { name: '进入加息降速与终点之争阶段性研究版' }))
    expect(window.location.hash).toBe(`${parent}/slowing-hikes-terminal-rate`)
    expect(scroll).toHaveBeenCalledWith({ top: 0, left: 0, behavior: 'instant' })
    scroll.mockClear()
    fireEvent.click(screen.getByRole('button', { name: '返回父阶段复盘' }))
    expect(window.location.hash).toBe(parent)
    expect(scroll).toHaveBeenCalledWith({ top: 0, left: 0, behavior: 'instant' })
  } finally {
    scroll.mockRestore()
    vi.unstubAllGlobals()
  }
})
