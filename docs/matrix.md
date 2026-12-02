# Python 3.12 能力矩阵快照

> 本页由 `scripts/gen_matrix_doc.py` 从 `schemas/feature_matrix.v1.json` 生成，请勿手工编辑。
> 规则：仅当正向、负向、运行语义与安全测试全部通过才可标记 tested

- 条目总数：23
- implemented：7
- limited：1
- not_started：13
- rejected_by_policy：2
- blocked：0
- tested：0

| 能力标识 | 类别 | 目标语法 | 对应积木 | 语法 | 运行 | 安全分类 | 状态 | 已知限制 |
|---|---|---|---|---|---|---|---|---|
| lit.basic | literal_types | None/bool/int/float/str/list/tuple/dict/set | value.number | 是 | 是 | allowed | implemented | 循环主题仅暴露数值字面量积木 |
| name.container_access | container_access | 名称加载/赋值、下标、切片、解包 | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| operators.expression | operators | 算术/比较/布尔/条件表达式 | value.calc | 是 | 是 | allowed | implemented | 仅提供四则运算积木 |
| assignment.statement | assignment | 简单/链式/增强赋值、解包、del、海象 | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| control_flow.loop | control_flow | for/while/break/continue | control.repeat | 是 | 是 | allowed | implemented | 仅固定次数循环，不含 while |
| control_flow.branch | control_flow | if/else | control.if | 是 | 是 | allowed | implemented | 条件来自舞台判断积木，支持可选的否则分支 |
| control_flow.while | control_flow | while 条件循环 | control.repeat_until | 是 | 是 | allowed | implemented | 只提供「重复执行直到」，没有 break/continue；判断永远不成立时由运行超时兜底 |
| control_flow.condition | control_flow | 布尔条件表达式 | sense.front_obstacle | 是 | 是 | allowed | implemented | 四块判断积木（前面是/不是障碍物、在/不在标签上），没有变量与自由比较 |
| stage.elements | stage_environment | 运行环境对象状态 | — | 否 | 是 | allowed | implemented | 障碍物只按格子阻挡，撞上立即结束这次运行；有障碍物的题限定横平竖直 |
| comprehension.expression | comprehension | 列表/集合/字典推导式、生成器表达式 | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| function.definition | function | def/return/递归/全部参数形式 | — | 否 | 否 | limited | not_started | 运行器设置递归深度 200 上限 |
| lambda.closure | lambda_closure | lambda、闭包、nonlocal | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| decorator.syntax | decorator | 函数装饰器与多装饰器 | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| generator.iterator | generator_iterator | yield/yield from/next/iter | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| async.syntax | async_syntax | async def/await/async for | — | 否 | 否 | limited | not_started | 无事件循环与网络能力 |
| pattern.matching | pattern_matching | match/case 各模式 | — | 否 | 否 | limited | not_started | pattern 端口仅预留 |
| exception.try | exception | try/except/else/finally/raise/except* | — | 否 | 否 | limited | not_started | handler 端口仅预留 |
| context.with | context_manager | with/async with | — | 否 | 否 | limited | not_started | 不暴露文件/系统资源对象 |
| scope.declaration | scope_declaration | global/nonlocal | — | 否 | 否 | limited | not_started | 未提供对应积木 |
| annotation.type_alias | annotation | 注解、type Alias、类型参数 | — | 否 | 否 | limited | not_started | 类型能力不依赖类 |
| builtin.whitelist | builtin_types | 内置函数与内置类型 | text.print | 是 | 是 | limited | limited | 仅注入 print/len/range/str/int/float/abs/min/max/sum 等白名单，其余未提供 |
| rejected.class | rejected_class | class/继承/方法/属性描述符 | — | 否 | 否 | rejected | rejected_by_policy | 稳定错误码 PYTHON_FEATURE_BLOCKED |
| rejected.import | rejected_import | import/from ... import .../依赖模块 | — | 否 | 否 | rejected | rejected_by_policy | 稳定错误码 PYTHON_FEATURE_BLOCKED |

## 未完成与受限说明

- 未开始条目均没有对应积木与运行路径，不能宣称支持。
- 受限条目只开放受控白名单能力，文件、网络、进程与动态执行能力未开放。
- 类定义与导入相关能力为策略拒绝，稳定错误码 `PYTHON_FEATURE_BLOCKED`。
