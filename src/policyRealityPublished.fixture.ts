// Reconstruct the exact previous release from the two checked-in public fixtures.
// The previous policy introduction was not part of the 35 paragraph fixture.
import legacy from './data/policyRealityLegacy.fixture.json'
import policy from './data/policyRealityExpected.fixture.json'

const intro = {
  "text": "6月至11月，联储面对的矛盾从供给迟迟不恢复、通胀预期出现警讯，逐渐转为需求已经降温、核心价格却仍缺少持续下降证据。政策因此先加快退出低利率，随后继续提高所需的限制性水平，到11月才把累计紧缩和传导时滞明确写入决定未来步幅的声明。速度可以放慢，终点仍可能提高，高利率还可能保持更久；这三件事需要分开判断。声明记录委员会已经决定什么，记者会说明主席当时如何解释，纪要则在公开日补充前次会议内部的判断，不能把后两者混成当日已知的全员承诺。9月实际动作没有落入中信7月底的50个基点情景，但作者本就保留通胀未明显下降时75个基点的可能，不能据此把整项条件预测判为相反方向。",
  "sourceIds": [
    "6928012e1260f9c6",
    "a140cf97c2675d70",
    "58df42f38c93efcc",
    "aa3f7b32efaea03d",
    "wx-tn2WnbPIN33o",
    "policy-FOMCpresconf20220615",
    "ec26db92465df671",
    "policy-FOMCpresconf20221102",
    "d67897515629ccc6"
  ],
  "reportIds": [],
  "evidenceRefs": [
    "OF016",
    "OF044",
    "OF091",
    "OF126",
    "WXR05-C00",
    "PR01-2022-06-P02",
    "PR01-2022-08-P04",
    "PR01-2022-11-P01",
    "PR01-2022-11-P02",
    "PR01-2022-11-P05"
  ]
}
const prior = legacy.marketAnalysis.sections[0]
const policySection = {
  ...prior,
  reality: intro.text,
  sourceIds: [...new Set([...prior.sourceIds, ...policy.months.flatMap(m => m.sourceIds)])],
  aspectSummaries: { ...prior.aspectSummaries, realityTimeline: intro },
  deepDive: { ...prior.deepDive, realityTimeline: policy.months },
}

export default {
  ...legacy,
  sources: [...legacy.sources, ...policy.sources],
  marketAnalysis: {
    ...legacy.marketAnalysis,
    sections: [policySection, ...legacy.marketAnalysis.sections.slice(1)],
  },
}
