import { fireEvent, render, screen, within } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { EmploymentBarChart, UsEmploymentDetail } from './usEmployment'
import employmentData from './data/usEmploymentData.json'
import userEvent from '@testing-library/user-event'

type BarChart = ComponentProps<typeof EmploymentBarChart>['chart']
const original = employmentData.sections.officialSurveys.charts.find((item) => item.id === 'payroll-momentum')! as BarChart

// Synthetic fixture only: isolates geometry without changing source JSON or calculating means.
function fixture(): BarChart {
  const dates = ['20200101', '20200201', '20200301', '20200401', '20200501', '20200601']
  return {
    ...structuredClone(original), defaultRange: 'ALL',
    series: [{ ...structuredClone(original.series[0]), dates, values: [100, 2200, -3200, 200, 100, 100] }],
    totalSeries: { ...structuredClone(original.totalSeries!), dates, values: [50, 1200.25, -1800.75, 150, 80, 100] },
  }
}

test('新增非农默认常规尺度，全历史极值固定在±1000千人', () => {
  render(<UsEmploymentDetail onBack={() => {}} />)
  const card = screen.getByRole('heading', { name: '新增非农：月度增量与3个月均值' }).closest('article')!
  fireEvent.click(within(card).getByRole('button', { name: '全部' }))
  expect(within(card).getByRole('button', { name: '常规尺度' })).toHaveAttribute('aria-pressed', 'true')
  expect(within(card).getByRole('button', { name: '完整尺度' })).toHaveAttribute('aria-pressed', 'false')
  const svg = within(card).getByRole('img', { name: `${original.title}堆叠柱图` })
  expect(svg).toHaveAttribute('data-scale-min', '-1000')
  expect(svg).toHaveAttribute('data-scale-max', '1000')
})

test('常规尺度用SVG裁剪真实均线几何，不把极值夹紧成水平线', () => {
  const chart = fixture()
  const { container } = render(<EmploymentBarChart chart={chart} />)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  const line = svg.querySelector(`path[data-series-id="${chart.totalSeries!.id}"]`)!
  expect(line).not.toBeNull()
  const clip = container.querySelector('clipPath')!
  expect(clip).not.toBeNull()
  expect(line.closest('[clip-path]')).toHaveAttribute('clip-path', `url(#${clip.id})`)
  const ys = [...line.getAttribute('d')!.matchAll(/[ML] [\d.-]+ ([\d.-]+)/g)].map((match) => Number(match[1]))
  expect(Math.min(...ys)).toBeLessThan(20)
  expect(Math.max(...ys)).toBeGreaterThan(308)
  expect(svg.querySelector('rect > title')!.parentElement!.closest('[clip-path]')).not.toBeNull()
})

test('超界柱和均线标记分开并绑定原月份，悬停或键盘聚焦读取精确原值', () => {
  const chart = fixture()
  render(<EmploymentBarChart chart={chart} />)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  const markers = [...svg.querySelectorAll('[data-overflow-series]')]
  expect(markers).toHaveLength(4)
  const bar = svg.querySelector(`[data-overflow-series="${chart.series[0].id}"][data-overflow-date="20200201"]`)!
  const mean = svg.querySelector(`[data-overflow-series="${chart.totalSeries!.id}"][data-overflow-date="20200201"]`)!
  expect(bar.getAttribute('transform')).not.toBe(mean.getAttribute('transform'))
  expect(mean).toHaveAttribute('data-overflow-value', '1200.25')
  expect(mean.querySelector('title')).toHaveTextContent('1,200.25 千人')
  expect(mean.querySelector('path')!.getAttribute('d')).not.toBe(bar.querySelector('path')!.getAttribute('d'))
  Object.defineProperty(svg, 'getBoundingClientRect', { value: () => ({ left: 0, width: 920 }) })
  // Deliberately wrong x: the marker must win over the SVG's nearest-month handler.
  fireEvent.pointerMove(mean, { clientX: 896 })
  const readout = screen.getByRole('status', { name: '新增非农图表读数' })
  expect(readout).toHaveTextContent('2020-02-01')
  expect(readout).toHaveTextContent('1,200.25 千人')
  expect(readout).toHaveTextContent('2,200 千人')
  fireEvent.focus(bar)
  expect(readout).toHaveTextContent('2020-02-01')
  expect(screen.getByText(/部分极值超出纵轴范围，悬停查看原值/)).toHaveTextContent('4')
  expect(screen.getByText(/±100万/)).toHaveTextContent('±1000千人')
  expect(screen.getByText('单位：千人')).toBeInTheDocument()
})

test('密集极值提供可展开的逐月原值明细，切到完整尺度后移除', () => {
  const chart = fixture()
  const before = JSON.stringify(chart)
  render(<EmploymentBarChart chart={chart} />)
  const summary = screen.getByText('查看超界月份（2个月）')
  const disclosure = summary.closest('details')!
  expect(disclosure).not.toHaveAttribute('open')
  fireEvent.click(summary)
  expect(disclosure).toHaveAttribute('open')
  const table = screen.getByRole('table', { name: '新增非农超界月份明细' })
  expect(within(table).getAllByRole('row')).toHaveLength(3)
  expect(table).toHaveTextContent('2020-02-01')
  expect(table).toHaveTextContent('2020-03-01')
  expect(table).toHaveTextContent('2,200 千人')
  expect(table).toHaveTextContent('1,200.25 千人')
  expect(table).toHaveTextContent('-3,200 千人')
  expect(table).toHaveTextContent('-1,800.75 千人')
  expect(table).not.toHaveTextContent('2020-01-01')
  fireEvent.click(screen.getByRole('button', { name: '完整尺度' }))
  expect(screen.queryByRole('table', { name: '新增非农超界月份明细' })).not.toBeInTheDocument()
  expect(JSON.stringify(chart)).toBe(before)
})

test('非农缺失值不画假零柱，均线不跨null或缺失月份连接', () => {
  const chart = fixture()
  // Runtime missing-data fixture, including a completely absent April.
  const dates = ['20200101', '20200201', '20200301', '20200501', '20200601']
  chart.series[0].dates = dates
  chart.series[0].values = [100, null, 100, 100, 100] as unknown as number[]
  chart.totalSeries!.dates = dates
  chart.totalSeries!.values = [50, null, 80, 90, 100] as unknown as number[]
  render(<EmploymentBarChart chart={chart} />)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  expect(svg.querySelectorAll('rect > title')).toHaveLength(4)
  const line = svg.querySelector(`path[data-series-id="${chart.totalSeries!.id}"]`)!
  expect(line.getAttribute('d')!.match(/[ML]/g)).toEqual(['M', 'M', 'M', 'L'])
  expect(line.getAttribute('d')).not.toMatch(/NaN|Infinity/)
  Object.defineProperty(svg, 'getBoundingClientRect', { value: () => ({ left: 0, width: 920 }) })
  const x = 58 + (Date.UTC(2020, 1, 1) - Date.UTC(2020, 0, 1)) / (Date.UTC(2020, 5, 1) - Date.UTC(2020, 0, 1)) * 838
  fireEvent.pointerMove(svg, { clientX: x })
  const readout = screen.getByRole('status', { name: '新增非农图表读数' })
  expect(readout).toHaveTextContent('2020-02-01')
  expect(readout).toHaveTextContent('月度增量—')
  expect(readout).toHaveTextContent('3个月均值—')
  expect(readout).not.toHaveTextContent('0 千人')
})

test('完整尺度恢复原自动轴并移除截断，键盘可切回，输入不变', async () => {
  const chart = fixture()
  const before = JSON.stringify(chart)
  render(<EmploymentBarChart chart={chart} />)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  const regularXs = [...svg.querySelectorAll('rect > title')].map((title) => title.parentElement!.getAttribute('x'))
  const full = screen.getByRole('button', { name: '完整尺度' })
  full.focus()
  await userEvent.keyboard('{Enter}')
  expect(full).toHaveAttribute('aria-pressed', 'true')
  const values = [...chart.series[0].values, ...chart.totalSeries!.values, 0]
  const min = Math.min(...values), max = Math.max(...values)
  const padding = Math.max((max - min) * 0.1, 20)
  expect(svg).toHaveAttribute('data-scale-min', String(min - padding))
  expect(svg).toHaveAttribute('data-scale-max', String(max + padding))
  expect(svg.querySelector('clipPath')).toBeNull()
  expect(svg.querySelector('[data-overflow-series]')).toBeNull()
  expect(screen.queryByText(/部分极值超出纵轴范围/)).not.toBeInTheDocument()
  expect([...svg.querySelectorAll('rect > title')].map((title) => title.parentElement!.getAttribute('x'))).toEqual(regularXs)
  screen.getByRole('button', { name: '常规尺度' }).focus()
  await userEvent.keyboard(' ')
  expect(svg).toHaveAttribute('data-scale-min', '-1000')
  expect(JSON.stringify(chart)).toBe(before)
})

test('七档时间范围保留，尺度切换不改变各档月份与柱位置，短区间保持自动轴', () => {
  render(<EmploymentBarChart chart={original} />)
  const range = screen.getByRole('group', { name: `${original.title}时间范围` })
  const labels = ['1年', '3年', '5年', '10年', '20年', '30年', '全部']
  expect(within(range).getAllByRole('button').map((button) => button.textContent)).toEqual(labels)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  for (const label of labels) {
    fireEvent.click(within(range).getByRole('button', { name: label }))
    const readBars = () => [...svg.querySelectorAll('rect > title')].map((title) => [title.textContent, title.parentElement!.getAttribute('x')])
    const before = readBars()
    expect(before.length).toBeGreaterThan(0)
    const regularMin = svg.getAttribute('data-scale-min')
    const regularMax = svg.getAttribute('data-scale-max')
    if (label === '1年') {
      expect(svg.querySelector('clipPath')).toBeNull()
      expect(screen.queryByText(/部分极值超出纵轴范围/)).not.toBeInTheDocument()
    }
    fireEvent.click(screen.getByRole('button', { name: '完整尺度' }))
    expect(within(range).getByRole('button', { name: label })).toHaveClass('active')
    expect(readBars()).toEqual(before)
    if (label === '1年') {
      expect(svg).toHaveAttribute('data-scale-min', regularMin)
      expect(svg).toHaveAttribute('data-scale-max', regularMax)
    }
    fireEvent.click(screen.getByRole('button', { name: '常规尺度' }))
    expect(within(range).getByRole('button', { name: label })).toHaveClass('active')
    expect(readBars()).toEqual(before)
  }
})

test.each([1000, -1000, 1000.01, -1000.01])('均线单独达到边界%s：恰好±1000不超界', (value) => {
  const chart = fixture()
  chart.series[0].values = chart.series[0].values.map(() => 100)
  chart.totalSeries!.values = chart.totalSeries!.values.map(() => 50)
  chart.totalSeries!.values[2] = value
  render(<EmploymentBarChart chart={chart} />)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  if (Math.abs(value) > 1000) {
    expect(svg).toHaveAttribute('data-scale-min', '-1000')
    expect(svg).toHaveAttribute('data-scale-max', '1000')
    expect(svg.querySelectorAll('[data-overflow-series]')).toHaveLength(1)
    expect(svg.querySelector('[data-overflow-series]')).toHaveAttribute('data-overflow-series', chart.totalSeries!.id)
  } else {
    const values = [...chart.series[0].values, ...chart.totalSeries!.values, 0]
    const min = Math.min(...values), max = Math.max(...values)
    const padding = Math.max((max - min) * 0.1, 20)
    expect(svg).toHaveAttribute('data-scale-min', String(min - padding))
    expect(svg).toHaveAttribute('data-scale-max', String(max + padding))
    expect(svg.querySelector('[data-overflow-series]')).toBeNull()
  }
})

test('其他堆叠柱图维持原自动轴、堆叠几何和均线，不出现尺度控件', () => {
  const chart = fixture()
  chart.id = 'synthetic-other-bar'
  chart.series.push({ ...structuredClone(chart.series[0]), id: 'second-test-series', values: [50, 800, -200, -100, 20, 30] })
  render(<EmploymentBarChart chart={chart} />)
  const svg = screen.getByRole('img', { name: `${original.title}堆叠柱图` })
  expect(screen.queryByRole('button', { name: '常规尺度' })).not.toBeInTheDocument()
  expect(svg).not.toHaveAttribute('data-scale-mode')
  expect(svg.querySelector('clipPath')).toBeNull()
  expect(svg.querySelector('[data-overflow-series]')).toBeNull()
  const extrema = chart.series[0].dates.flatMap((_, index) => {
    const values = chart.series.map((series) => series.values[index])
    return [values.filter((value) => value > 0).reduce((a, b) => a + b, 0), values.filter((value) => value < 0).reduce((a, b) => a + b, 0), chart.totalSeries!.values[index]]
  })
  const rawMin = Math.min(0, ...extrema), rawMax = Math.max(0, ...extrema)
  const padding = Math.max((rawMax - rawMin) * 0.1, 20)
  const min = rawMin - padding, max = rawMax + padding
  const y = (value: number) => 20 + (max - value) / (max - min) * 288
  const bars = [...svg.querySelectorAll('rect > title')].map((title) => title.parentElement!)
  expect(bars).toHaveLength(chart.series.length * chart.series[0].dates.length)
  expect(Number(bars[3].getAttribute('y'))).toBeCloseTo(y(3000))
  expect(Number(bars[3].getAttribute('height'))).toBeCloseTo(y(2200) - y(3000))
  const path = svg.querySelector('path')!
  const expected = chart.series[0].dates.map((date, index) => {
    const timestamp = Date.UTC(Number(date.slice(0, 4)), Number(date.slice(4, 6)) - 1, 1)
    const x = 58 + (timestamp - Date.UTC(2020, 0, 1)) / (Date.UTC(2020, 5, 1) - Date.UTC(2020, 0, 1)) * 838
    return `${index ? 'L' : 'M'} ${x.toFixed(2)} ${y(chart.totalSeries!.values[index]).toFixed(2)}`
  }).join(' ')
  expect(path).toHaveAttribute('d', expected)
})
