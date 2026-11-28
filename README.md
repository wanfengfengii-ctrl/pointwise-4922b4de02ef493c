# 科学馆固定稿触读导览

周末触读班按冻结发行带访客走展项。编排员登记提示和路线，发行员核验分支，值班席发单并记录访客实际走过的步骤，馆务凭冻结卷交班。服务使用 Python 3.11 标准库、SQLite 和本机 JSON HTTP。

## 启动与核验

在项目根目录运行。启动会创建数据库并导入名单。重复启动补登缺失名单，保留库中已登记的名单、草稿、发行及值班记录。

```sh
python3 -B -m desk.http --db workday.sqlite3 --rosters examples/fixed_route.json --port 8080
python3 -B check_project.py
python3 -B -m tests.test_workday
```

第一条命令开启监听 `127.0.0.1` 的服务。后两条命令各自启动测试用 HTTP 主机并使用临时库。全套回归包含实交提交后扣回包、重开复领，以及 SQLite 首执写入失败后回滚。演示按 `examples/workday_requests.json` 处理实际请求，核对独立手算的结果后输出实测场景。样例中的 `$名称.字段` 引用先前返回值，`$fixture` 引用 `examples/fixed_route.json`。

## 出口交接

指定出口的收板放行与后轮登记见 `EXIT_HANDOFF.md`。两端各自独立启动、各用一份 SQLite，均监听 `127.0.0.1`：

```sh
python3 -B -m desk.http --db guide.sqlite3 --rosters examples/fixed_route.json --port 8080
python3 -B -m board.http --db exit.sqlite3 --exit-id north --port 8081
```

导览端 `--exits` 与出口端 `--exits` 可选，指向同一份 `{"exits": {"north": "共享密钥"}}` JSON；未配置时按 `exit_id` 派生默认密钥，两端一致即可离线验单。两端都可停掉对端后重开同一库继续办理。断联收板、凭据到场和按卷查回的实测见 `python3 -B -m tests.exit_demo`。

## 工作日

1. 值班主机从名单文件导入周末班。名单可用于不同导览轮。
2. 编排员登记 A 页陨石边缘、B 页熔壳和 E 页结束提示。A 有复摸回 A、继续到 B、退出到 E。B 的继续到 E。
3. 发行员核对全部配置引用。服务沿正向边找入口可达页，再沿反向边找能到终点的页。两集合的差是可达但无法完结的页。引用错误包含相关页及动作，合法回路随原文和出处冻结。
4. 值班员凭固定发行号和名单开轮。甲、乙到场后获得各自任次，缺席的丙仍在名单中。
5. 甲复领 A 得到原单。乙先走 A 到 B，甲复摸回 A。每次成功操作只消费一张单并增加一笔实交。
6. 失答时重投同号同参，读取首次实交结果。两位访客沿固定稿走到 E，终页可读，单为空。
7. 值班员办理离场，签卷前服务列出未离场或仍有欠办路线的到场者。
8. 馆务重开同一库查卷，按实际提交序看到每一步的发单页、动作、到达页、冻结原文和内容出处。

## HTTP 请求

POST 接收 `Content-Type: application/json`，字段如表。发行号、任次、单号和卷号为服务分配的正整数。其余标识为非空字符串。成功返回 HTTP 200 和 `result` 对象。错误返回 `error` 对象，含 `code` 及适用的定位字段。

| 路径 | 请求字段 | 成功结果 |
| --- | --- | --- |
| `POST /draft` | `draft_id`, `prompts`, `pages`, `actions` | 草稿号和当前页、动作及引用的原件 |
| `POST /publish_release` | `draft_id`, `entry_page_id`, `terminal_page_ids` | `release_id` 和冻结稿 `release` |
| `GET /releases/<release_id>` | 路径中的发行号 | 发行号和冻结稿 |
| `POST /open_round` | `round_id`, `release_id`, `roster_id` | 固定发行、名单和入口 |
| `POST /arrive` | `round_id`, `entry_id` | 任次及到离场事实 |
| `POST /fetch_page` | `round_id`, `visit_id` | 固定稿的 `page` 及 `ticket`，完结页的 `ticket` 为 `null` |
| `POST /submit_action` | `round_id`, `visit_id`, `ticket_id`, `action_code`, `request_id` | 原页、后继、实交序、原请求号和 `finished` |
| `POST /depart` | `round_id`, `visit_id` | 固定离场任次、发行和终页 |
| `POST /seal_record` | `round_id`, `request_id` | `record_id`、首个签卷请求号、访客名单及实交卷页 |
| `POST /read_record` | `record_id` | 同一冻结卷 |

名单文件的 `rosters` 数组以 `roster_id` 标识名单，每项 `entries` 含 `entry_id` 和 `name`。草稿的 `prompts` 含 `content_id` 和 `text`，`pages` 含 `page_id` 和 `content_id`，`actions` 含 `source_page_id`、`code` 和 `target_page_id`。编辑整批替换指定草稿的页和动作，同时更新本次提供的提示原件。页面可引用库中已登记的稳定内容号。已发稿始终保存发行时的内容。

发行的终页由非空 `terminal_page_ids` 指定，且无出边。任何页的缺失目标都会挡住发行，包括入口不可达页上的目标。目标齐备后，只有入口实际可达的页面需要存在到某一终页的路径。

任次只在所属轮生效。开放轮重复登记已有条目会复用该任次。首次操作按发单页解释，同一动作码可在不同页走向不同目标。操作提交请求号在同库内唯一，同号同参可在离场或签卷后取回首执。实交序由数据库分配，允许有间隔，按序号还原活动内的成功提交先后。封卷同时结束活动，重复签卷返回该活动首卷。

形状或参数类型错误返回 400。未知稿、名单、访客、单或卷返回 404。轮号冲突、越人用单、同号异参、已消费单、欠办及关闭活动返回 409。草稿、发行或动作规则退回返回 422。`route_not_ready` 带 `problems`，`journey_unfinished` 带欠办页，`close_blocked` 带 `blockers`。写入失败返回 `storage_error` 并回滚本次办理。
