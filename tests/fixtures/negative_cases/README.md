# 同终点反例用例集

判题可以只看终点，教学不能。本目录把「终点对、写法错」的程序固化成可执行的回归用例，
供判题与教学反馈两条链路同时引用：每一例都写清它**为什么终点相同却不算学会**，
以及系统**应当**给出什么结论。

## 用途

- 回归：`tests/test_negative_cases.py` 逐例提交到真实运行器，断言 `success` 与错因码。
- 文档：项目文档「同终点反例的识别与负样本构造方法」一节直接引用本目录，
  每条反例的构造方式、命中判据、期望结论都可以在这里查到出处。

## 文件与字段

按题目分文件（`walk.json` / `square.json` / `crossroad.json` / `obstacle.json`）：

```json
{
  "suite": "same-endpoint-negative-cases",
  "version": 1,
  "courseId": "demo-loop",
  "taskId": "main",
  "cases": [
    {
      "id": "walk-flat-four",
      "kind": "same_endpoint",
      "note": "为什么这个写法是反例",
      "expectSuccess": true,
      "expectPattern": "action_outside_loop",
      "strictPattern": true,
      "program": { }
    }
  ]
}
```

- `kind`：`same_endpoint`（终点对、写法错）、`wrong_route`（路线或时机错）、`crash`（运行中断）。
- `expectSuccess`：该写法**是否算完成**。分两档的判题里，结构类反例「算完成、留提示」也是正确结论。
- `expectPattern`：期望的错因码；`strictPattern` 为 `false` 时只锁「判不过」，不锁错因码。
- `program`：完整作品 JSON（与 `/api/v1/runs` 的 `program` 字段同构）。

## 期望值是怎么来的

不是先写答案再让系统通过：先构造反例、用真实运行器跑一遍、人工确认结论符合教学口径，
再把实测值固化进 `expectPattern`。因此每个 `expectPattern` 都能追溯到一次真实运行。

`square-clockwise`（顺时针画正方形）的错因码仍暂未锁定：路线判据判它不通过，
教学结论已修正为 `routeMet=false`、`outcome=goal_missed`，不再回 `goal_met`
（修复前 `success=false` 与错因码语义冲突）。目前错因落到 `unknown`，这一条留在
`strictPattern: false`，等独立「路线不符」错因加入后再收紧——它本身就是这个用例集要暴露的问题之一。

## 增补规则

1. 新反例必须**终点与标准解一致**，否则它只是错题，不是「同终点反例」。
2. 每例都要写 `note`，说清差在哪一条判据上（动作类型 / 所在容器 / 发生位置与次数）。
3. 加例后跑 `python -m pytest tests/test_negative_cases.py -q`，先看实测结果再写期望值。
4. 不要为了过测试去改期望值；期望值与代码冲突时，先判断哪个才是教学上正确的。
