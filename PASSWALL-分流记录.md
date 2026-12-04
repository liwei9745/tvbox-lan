# 软路由分流（PassWall）改动记录

> 结论先说：这台路由器跑的是 **PassWall + xray + chinadns-ng**，OpenClash 装了但**没启用**（`openclash.config.enable=0`）。
> 所以 `openclash/` 目录里那套 OpenClash 规则**不适用于这台机器**，实际生效的是本文。

## 环境

| 项 | 值 |
|---|---|
| 系统 | iStoreOS 25.12.6 (x86_64) |
| 代理 | PassWall（xray 透明代理 + chinadns-ng 分流 DNS） |
| 节点 | CF 优选 IP + VLESS/WS（`H04hAbsj:官方优选IP 104.25.0.1`） |
| 路由 | `passwall.Direct` = `geosite:cn`，其余走 `Proxy` = `geosite:geolocation-!cn` |

## 为什么要改

TV 源站里有一批**其实能直连**的域名（Cloudflare 之外的、或 CF 但你这线路通的），被 `geolocation-!cn` 抓去走代理；
节点一旦连不上，这些源在试播里就全是「首页什么都没返回」。

## 做了什么

1. 在路由器上（**路由器自身流量是直连的**，是干净的测试 vantage）对 170 个源站域名逐个 `curl`：
   ```sh
   # /tmp/probe.sh：10 个并发，6 秒超时
   ```
   结果：**52 个可直连（2xx/3xx）**，118 个直连也不通（继续走代理）。
2. 把这 52 个域名追加到 PassWall 的直连规则：
   ```sh
   uci set passwall.Direct.domain_list="$(cat /tmp/direct_new.txt)"   # geosite:cn + 52 个域名
   uci commit passwall
   /etc/init.d/passwall restart
   ```
3. 备份：`/root/passwall.bak-20261204-204453`，域名清单：`/root/passwall-direct-domains.txt`

## 效果（实测）

| 站点 | 改前 | 改后 |
|---|---|---|
| 短剧·28短剧 / 牛牛短剧 | 首页空 | **30 条** |
| 影视·一席 | 首页空 | **49 条** |
| 影视·美剧天堂 | 首页空 | **20 条** |
| freeok | 首页空 | **24 条** |
| 影视·1234影视 | 首页空 | **12 条** |

DNS 也变真实了：`28dj01.com → 23.224.149.12`、`www.meijutt.cc → 103.149.182.59`（不再是 `198.18.x` fake-IP）。

## 回滚

```sh
cp /root/passwall.bak-20261204-204453 /etc/config/passwall
/etc/init.d/passwall restart
```

只想去掉某个域名：编辑 LuCI → PassWall → 分流 → `Direct` 规则里的域名列表，删行保存即可。

## 复测

路由器上跑：

```sh
cat /tmp/domains.txt | ...   # 用 openclash/probe_direct.py 的思路，在路由器上并发探测
```

或在飞牛上跑 `openclash/probe_direct.py`（走的是路由器当前分流，结果同样有效）。
注意：规则只对**域名**生效，脚本里写死 IP 的源（如 `103.45.132.22`）需要另加 `IP-CIDR`/直连 IP 规则。
