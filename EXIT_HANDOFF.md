# 收板放行与后轮登记

周末班各轮仍按 `README.md` 编排和领单。指定出口的前轮访客走到冻结终页后，由馆员收回触读板并办理放行。访客可以把放行凭据带去后轮，出口也可稍后向导览主机提交同一凭据。

## 两端请求

两端各启 HTTP 服务、各开自己的 SQLite 文件，沿用 `README.md` 的 JSON 请求及 `result`、`error` 包装。开班前可在两端配置指定出口和验真所需材料。馆员通过出口请求登记实际收板。持单人可携带或改动请求材料，出口只接受导览主机发给本站的真实出场单，主机只接受指定出口按该单实办的真实凭据。出口验单和放行时无需主机在线。主机凭材料核回时无需出口在线。

| 服务及 POST 路径 | 请求对象字段 | 成功结果 |
| --- | --- | --- |
| 导览 `/pair_rounds` | `prior_round_id`, `next_round_id`, `exit_id` | 相同三项组成的固定配对 |
| 导览 `/issue_exit` | `round_id`, `visit_id` | `exit_ticket`, `round_id`, `visit_id`, `release_id`, `page_id`, `exit_id` |
| 出口 `/release_board` | `exit_ticket`, `request_id` | `exit_id`, `request_id`, `proof` |
| 导览 `/reconcile_exit` | `round_id`, `visit_id`, `proof` | `round_id`, `visit_id`, `release_id`, `page_id`, `exit_id`, `exit_request_id` |
| 导览 `/arrive_with_exit` | `round_id`, `entry_id`, `proof` | 原 `/arrive` 的任次字段，另含 `prior_exit`，值为同一笔 `/reconcile_exit` 的成功结果 |

`exit_ticket` 和 `proof` 都是非空字符串，调用者原样传递。`request_id` 是馆员为出口本次操作填写的原号，在该出口库内唯一，作为 `exit_request_id` 在主机侧查认。`release_id`、`visit_id` 沿用正整数，其余号为非空字符串。拒绝时沿用 4xx 和 `error.code`，并在已知时给出相关轮、任次或请求号。

- 配对限不同、开放、同名单且尚无人到场的两轮。本次只需支持一对，配对一旦成立即固定，重复配置同一对返回原配置。
- 仅配对前轮实际到达冻结终页的任次可首次领出场单。每个任次只有一张固定出场单，再领返回同一张。领单不登记离场。
- 出口每张合法单只实办一次。请求号和出场单都相同可复领首次放行返回，重开后同样可取。原号改单或已办出场单换新号退回。
- 配对前轮的旧 `/depart` 和配对后轮的旧 `/arrive` 须拒绝无凭据的首次办理。`/arrive_with_exit` 只受理该配对的后轮，凭据必须对应同名单条目实际到过前轮的任次。错误、未兑现或串用的材料退回，离场和到场都不改变。已核回的前轮可以凭同一材料事后登记。凭据到场成功后再次提交相同材料，返回同一后轮任次和前轮出处。
- 单独核回以请求的前轮和任次为准。两种核回入口共用一次离场认定，已核回的同一凭据在前轮签卷后仍可取回原结论。前轮签卷仍列出未核实放行的到场者，已签卷的 `visitors[].visit.departure` 除原发行和终页外还含 `exit_id` 及 `exit_request_id`。`pages` 沿用原实交序和冻结出处。普通轮、历史卷及原动作首执照旧。

## 周末班演练

用 `examples/fixed_route.json` 的 `draft` 和 `publish` 发稿，以下 `$release` 取发行响应的 `release_id`。依次向导览端提交这些请求。

```text
POST /open_round {"round_id":"am","release_id":$release,"roster_id":"weekend"}
POST /open_round {"round_id":"pm","release_id":$release,"roster_id":"weekend"}
POST /pair_rounds {"prior_round_id":"am","next_round_id":"pm","exit_id":"north"}
POST /arrive {"round_id":"am","entry_id":"alice"}
POST /fetch_page {"round_id":"am","visit_id":$alice}
POST /submit_action {"round_id":"am","visit_id":$alice,"ticket_id":$action_ticket,"action_code":"exit","request_id":"walk-alice"}
POST /issue_exit {"round_id":"am","visit_id":$alice}
```

`$alice` 取上午到场的 `visit_id`，`$action_ticket` 取 A 页的 `ticket.ticket_id`。甲实交 A→E，出场单返回 `exit_ticket`，记为 `$ticket`。这时旧入口的上午离场和下午到场均应退回，下午凭据入口用 `$ticket` 或终页实交首执作材料也应退回。以 `{"round_id":"am","request_id":"seal-am"}` 签卷仍列甲待离场。

先停导览主机。出口调用 `/release_board`，请求 `{"exit_ticket":$ticket,"request_id":"G7"}`，扣掉成功回复。出口重开并重发同参，获得包含 `G7` 的原凭据 `$proof`。改送另一张出场单须退回，再次用原单取回的结果保持一致。停出口，重开导览主机。向 `/arrive_with_exit` 送 `{"round_id":"pm","entry_id":"bob","proof":$proof}` 应退回，乙即使也已走到同版 E 也一样。用 `alice` 重送应获得下午任次，`prior_exit` 指向上午甲、E 和 G7。向 `/reconcile_exit` 送 `{"round_id":"am","visit_id":$alice,"proof":$proof}` 取得同一来源。另以干净业务数据交换这两步的顺序，按相同材料重投后轮登记应一直得到最初的下午任次。

甲为唯一到场者时，或其余到场者也都已核回时，上午可以签卷。保存 `record_id`，重开主机后迟送甲的 `/reconcile_exit`，再以 `{"record_id":$record}` 调 `/read_record`。甲的离场包含 `north`、`G7`、原发行和 E。卷页中的 `walk-alice` 仍是原 A→E 实交，整份卷与首次签成时相同。留下乙也到达 E 的独立试次时，他在收板核回前仍是签卷的欠办项。

## 运行入口

从项目根目录保留 `python3 -B check_project.py` 和 `python3 -B -m tests.test_workday`。在 `.pointwise-runtime.json` 沿用现有清单版本及命令模式，`verify` 运行完整原回归和本功能核验，业务断言失败须非零退出。`demo` 用实际请求展示断联收板、凭据登记及按卷号查回的结果。请记录两端独立启动的方法，两端都监听 `127.0.0.1`，各自接受测试选择的端口并能按原库重开。

`tests.exit_fixture.LocalSite(argv_for_port)` 可用指定端口启动、停止及重开独立服务。`discard_reply(site, operation, payload)` 通过环回中转在收到上游 HTTP 200 后截掉调用方回复。停止对端再提交请求可演练断联。`python3 -B -m tests.exit_fixture` 用两份独立导览库核验夹具的扣回包、库隔离和重开。夹具的原库重开不代替本功能的出口核验。
