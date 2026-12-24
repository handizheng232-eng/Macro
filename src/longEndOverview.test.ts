import { inflationSubperiods } from './inflationOverview'

it('长端重估卡阶段性发布，保留核心问题并区分政策、长短端和美元', () => {
  const stage = inflationSubperiods.find(item => item.number === '09.5')!
  expect(stage).toMatchObject({
    title: '高利率维持与长端重估',
    period: '2023-07-01至2023-10-31',
    status: '阶段性已发布 · Wind数量例外',
    question: '金融条件收紧与政策利率上调，何时可能形成替代或叠加？',
  })
  expect(stage.fed).toMatch(/7月26日.*25个基点.*5\.25%—5\.50%.*9月.*维持.*10月19日.*金融条件.*持续/)
  expect(stage.treasury).toMatch(/6月30日.*10月31日.*十年期.*3\.81%.*4\.88%.*两年期.*4\.87%.*5\.07%/)
  expect(stage.treasury).toMatch(/实际收益率.*87个基点.*通胀补偿.*20个基点/)
  expect(stage.dollar).toMatch(/7月.*升.*美元指数.*跌.*9月.*同升.*10月.*周.*背离/)
  expect([stage.source, ...stage.extraSources!.map(item => item.href)].map(href => href.split('/').pop())).toEqual([
    'monetary20230726a.htm', 'monetary20230920a.htm', 'powell20231019a.htm',
  ])
})
