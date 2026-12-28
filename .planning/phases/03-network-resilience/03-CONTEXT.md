# Phase 3 Context: P0-3 抗误判网络层

## Scope

增强 JSON/CMS 探测的网络鲁棒性：gzip 解压、截断重试、有限退避重试、DoH 钉 IP 复验，并让 CMS 探测在 DoH 通道上保持一致；不改变成功/失败之外的判定语义。

## Facts (verified in code)

- `_fetch_json`（admin.py:2186）只用 urllib Request + read；无 gzip、无截断校验、无重试。
- `_fetch_head`（2702）跟随重定向、读取 8192 字节；无重试/截断校验。
- `cms_probe` 直接失败会尝试代理（`fetch_json_proxy`），失败后按 `is_net_failure` 标 net；列表为空也直接返回 net。
- `source_network.py` 自行解析 DNS 后连接（固定地址），可作为实现参考；目前无 DoH。
- 测试 `test_cms_search_gate.py` 对搜索 500 期望 `search_state == "list_only"`，不得改变；timeout 期望 unknown。

## Decisions

1. `_fetch_json(url, timeout=20, retries=1, backoff=0.35, headers=None)`（默认 1 次重试 = 最多 2 次请求；可显式调高）：发送 Accept-Encoding: gzip；若响应 Content-Encoding gzip 则解压；对 429/408/5xx、socket timeout、connection reset、IncompleteRead、RemoteDisconnected、URLError 重试；4xx（除 408/429）不重试；Retry-After 秒数生效但封顶（默认 2 秒）；退避 0.35×2^n；最终失败抛出最后的异常，保持原异常类型/语义。
2. 截断：http.client.IncompleteRead 视为瞬时并重试；若 read 长度小于有效 Content-Length 且未达 limit，也重试一次；记录是否截断（内部可观测）。URL 返回 bytes 上限保持 5MB。
3. DoH 模块 `admin/doh_pin.py`：`resolve(host)` 依次请求 doh.pub（Cloudflare 备选）的 JSON API，返回 A 记录 IP；`fetch(url, timeout, headers, max_bytes, max_hops)` 使用 pinned HTTP(S)Connection，保留 Host/SNI，跟随 301/302/303/307/308 并对跨域重新解析；支持 gzip；返回 {status, headers, body, final, via, ip}。
4. `cms_probe` 集成：直接 `ac=list` 抛网络类异常且代理也失败时尝试 DoH；直接/代理返回空列表时也尝试 DoH；DoH 成功后 `via_doh=True`，后续搜索/详情使用 DoH fetch；结果保留 `via_doh` 与 `doh` 证据字段；DoH 失败不改变原 net/transient 语义。HTTP 4xx/5xx 不当成网络失败去走 DoH（429 由重试处理）。
5. 安全/边界：DoH 仅用于故障复验；不写死 IP；只在用户请求检测时发起；设置超时与重定向上限；不打印敏感头。
6. 测试全部用本地 HTTP mock + monkeypatch resolver/DoH，不访问真实外网；保证测试快速（重试 backoff 可注入 0）。

## Out of scope

- 全局把代理切换成 DoH；不影响更新下载/订阅其他链路。
- DoH 结果缓存与持久化历史。
- 将 DoH 复验结果自动转成可发布状态（由现有逻辑按正常证据处理）。
