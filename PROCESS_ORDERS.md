# 工序纸办理接口

两台服务沿用 README 的 JSON POST 包装、纸号和整步格式。运行清单启动双台服务，发行台的 `GET /health` 返回 `result.issue` 和 `result.press` 两个环回地址。启动夹具的两个库用临时目录。需保留同一库重开时，使用 README 中分别启动发行台和压印台的方式，并保留原数据库路径。`verify` 为可失败退出的业务核验，`demo` 输出实际办理记录。

## 发行台

- `POST /process.freeze` 接收 `layout`、`edition` 和 `operations`。`operations` 是工序对象数组。每项包含稿内唯一的 `id`、整步 `step` 和直接前置工序号数组 `after`。没有前置时用 `[]`。整步须在该工作稿的落位表内。成功结果含 `edition`、`layout` 和完整的 `operations`。工序稿与普通稿共用正式稿号。固定后，编辑工作稿不会改动已发行的工序内容。
- `POST /edition` 可按 `edition` 查此固定稿。工序纸仍经 `/issue` 发单及 `/order` 查单，字段沿用原接口，`/order` 的 `edition` 对象内含完整工序稿。
- 工序纸沿 `/ticket` 传 `paper` 和 `step`，省略 `position`。出票与 `/ticket.read` 的原票至少含 `ticket_id`、`paper`、`edition` 和 `step`。工序票的 `position` 可省略或为空。现场下一步是否合法由台端判定。同一个整步有多道工序时，可凭不同原票分别实压。`/receive` 和 `/received` 用原字段收办及查阅台端实际位次和原回执。

## 压印台与交件

- 来纸、上台、实压和查原执继续使用 `/stage`、`/press` 和 `/receipt`。同一原票已实压时，重办 `/press` 返回该票原执。原执中的 `position` 为实际实压位次，从 1 开始。
- `POST /process.confirm` 接收 `paper`、已实压的 `ticket_id` 和 `operation_id`。结果中的 `confirmed` 是该纸当前已签归属，以工序号为键、原实压票号为值。`POST /process.progress` 接收 `paper`，结果含 `confirmed`、`next_steps`、`impressions` 和 `confirmation_scope`。`next_steps` 列出当前所有可压的不同整步，`impressions` 沿用原实压查询内容并按实际序排列。`confirmation_scope` 用 `prefix` 表示同签当时全部已压归属，用 `selected` 表示只签所点一印。
- 退台后仍经 `/release` 签件和 `/pickup` 按件号领取。工序件保留原有的实压顺序、来源和件号，另以 `operation_sources` 按工序号列出对应的原来源对象。每个来源对象沿用 `sources` 条目中的字段，包括 `ticket_id`、`receipt_id`、实际 `position`、整步、稿号及任次。

## 样例

先用 `/layout` 提交 `process_sample.json` 的 `layout` 对象。启动夹具已登记 A、B、C、D 的版号。从空库办理时，可先沿 `/plate` 登记这些版号。工序稿请求使用样例的 `process.freeze` 对象。U、V 都是 A/top，B 在 U 后，C 在 V 后，D 没有前置。

`course-u` 和 `course-v` 各先实压 A、D。用各纸的第一笔 A 原票核认 U 或 V，再各持 C 票请求实压。核认 U 的纸须先补压第二笔 A，核认 V 的纸可立即在第 3 位压 C。后一张可按 A、D、C、A、B 做完，再凭件号查到第一笔 A 归 V、第二笔 A 归 U。

`course-d` 也先实压 A、D，这次只点 D 原票核认工序 D。`selected` 口径下，B 和 C 都可以成为紧接的一印。`prefix` 口径下，当时同时签出了 A 的归属，只有该底印所对应的 B 或 C 可以先压，另一道须等第二笔 A。两种口径都允许把第二笔 A 作为下一印。
