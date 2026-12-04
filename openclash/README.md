# OpenClash 分流：让「直连能通」的 TV 源站不走代理

你的网络现状（实测）：DNS 把 `www.1234sp.cc`、`hmgdm.com` 这类域名解析成 `198.18.x`（fake-IP），
请求被代理接管后节点又连不上，于是 TVBox 试播首页全空。
但同期百度、`qiushuitv.cn` 都能直连 200 —— 说明**不是所有站点都需要代理**。

这份配置做三件事：

1. 把这批源站域名**按域名规则直连**（优先级最高，压过 GEOIP/兜底）；
2. 把它们加进 **fake-ip-filter**，让 DNS 返回真实 IP（直连才连得到真地址）；
3. 给一个**实测收敛**的脚本：先全量加上，再测哪些真能直连，只保留能通的那部分。

---

## 零、先确认「直连真的能通」（1 分钟，别白忙）

在路由器 SSH 执行（OpenClash 会短暂停掉，期间所有流量走直连）：

~~~sh
/etc/init.d/openclash stop
sleep 2
for d in www.1234sp.cc hmgdm.com www.ghgdm.com; do
  printf "%s -> " "$d"
  curl -s -o /dev/null -w "%{http_code}/%{time_total}s\n" --max-time 8 "https://$d/"
done
/etc/init.d/openclash start
~~~

- 返回 **200**：直连能通 → 继续往下做，规则才有意义；
- 返回 **000**：这条线路直连也到不了这些站 → 别加直连规则，问题在节点/订阅，换节点才是正解。

> 只停几秒，风险可控。若不方便在路由器上操作，也可以让飞牛停一下 OpenClash 的前置代理再测，
> 但最准的还是路由器本地测（飞牛走的是路由器的分流）。

## 一、先确认 OpenClash 的 DNS 模式

LuCI → 服务 → OpenClash → 全局设置 → DNS 设置：

- 看「运行模式」是 `fake-ip` 还是 `redir-host`；
- 只有 `fake-ip` 才需要做第二步（fake-ip-filter）。

> 如果你的路由器实际上跑的是 xray/sing-box 的 fake-ip（198.18.0.0/15 是它们的默认段），
> 那「直连规则」要加在对应插件里；下面 OpenClash 的步骤对应 Mihomo 核心。

## 二、加直连规则（核心）

**LuCI → 服务 → OpenClash → 覆写设置 → 规则设置**：

1. 勾选「启用自定义规则 / Custom Clash Rules」；
2. 「优先级」选**最高（Top / 0）**——必须排在 `GEOIP,CN` 和最后那条 `MATCH` 之前；
3. 把 `custom_rules.list` 的全部内容粘进文本框；
4. 页面底部「保存配置」→ 回「运行状态」点「重载配置」（或重启 OpenClash）。

内容形如（共 170 条）：

```yaml
DOMAIN-SUFFIX,1234sp.cc,DIRECT
DOMAIN-SUFFIX,hmgdm.com,DIRECT
IP-CIDR,103.45.132.22/32,DIRECT,no-resolve
```

> 文件路径版（不想点 UI 的话）：`/etc/openclash/custom/openclash_custom_rules.list`，
> 写完 `uci commit openclash && /etc/init.d/openclash reload`。
> 不同版本路径可能略有差异，以 `ls /etc/openclash/custom/` 为准。

## 三、加 fake-ip-filter（DNS 返回真实 IP）

**覆写设置 → DNS 设置 → 自定义 Fake-IP Filter**（或文件
`/etc/openclash/custom/openclash_custom_fake_filter.list`），粘贴 `fake_filter.list` 内容：

```yaml
+.1234sp.cc
+.hmgdm.com
```

`+.` 前缀表示「该域名及其所有子域」。保存后同样重载配置。

验一下是否生效（在局域网任意机器上）：

```powershell
nslookup www.1234sp.cc 192.168.100.2     # 应该返回真实 IP，不再是 198.18.x
curl.exe -sS -o NUL -w "%{http_code}" --max-time 8 https://www.1234sp.cc/
```

## 四、实测收敛（关键一步）

170 个域名不可能全都直连得通。规则加好后，在飞牛上跑：

```bash
docker exec -it tvbox-admin sh          # 容器里有 python3；或直接在飞牛上用 python3
cd /srv/openclash
python3 probe_direct.py --workers 12
```

输出：

- `reachable.txt`：现在**真能直连**的域名；
- `blocked.txt`：仍然连不上（这些应该继续走代理）；
- `probe_report.tsv`：每个域名的状态码 / 耗时 / 错误。

然后只给能通的生成规则：

```bash
python3 gen_rules.py --only reachable.txt
```

把新的 `custom_rules.list` 粘回去、重载。这样就是「**能直连的直连，连不上的继续走代理**」，
而且是拿你这条线路实测出来的，不是拍脑袋。

> 站点换域名/换 CDN 后，重跑一次 probe + gen 即可。

## 五、方案 B：自动选路（不想维护域名列表时）

思路：建一个 `url-test` 组，把 `DIRECT` 和代理节点放一起，谁快/谁通用谁。
在「覆写设置 → 自定义策略组」或配置的 `proxy-groups` 里加：

```yaml
proxy-groups:
  - name: TV-AUTO
    type: url-test
    url: http://www.gstatic.com/generate_204
    interval: 300
    tolerance: 80
    proxies: [DIRECT, 你的节点1, 你的节点2]
```

再把 `custom_rules.list` 里的 `DIRECT` 换成 `TV-AUTO`：

```yaml
DOMAIN-SUFFIX,1234sp.cc,TV-AUTO
```

注意：`url-test` 只看健康检查 URL 的通断和延迟，**不等于**这个站点一定能直连；
站点被墙但 gstatic 通的时候它仍会选 DIRECT。所以方案 B 适合「节点质量不稳定」，
方案 A（实测收敛）更适合「明确知道哪些站能直连」。两者可以叠加：先 A 定名单，再用 B 兜底。

## 六、方案 C：规则集放到 NAS 上，自动跟着源列表走（进阶）

TVBox-LAN 的 nginx 已经在发文件，可以顺手把规则做成 `rule-provider`：

1. 把 `tvbox-direct.yaml` 放到 NAS 的 `www/openclash/`（本目录已生成一份）；
2. OpenClash 配置里加：

```yaml
rule-providers:
  tvbox-direct:
    type: http
    behavior: domain
    format: yaml
    url: http://192.168.100.5:18080/openclash/tvbox-direct.yaml
    path: ./ruleset/tvbox-direct.yaml
    interval: 86400

rules:
  - RULE-SET,tvbox-direct,DIRECT
```

好处：源列表一变，规则集自动更新，不用再粘 171 行；坏处：改的是配置文件本身，
要走「覆写模块/自定义配置」，比粘规则麻烦。先用方案 A，稳定了再上 C。

## 七、回滚

- 规则：清空「自定义规则」文本框，或把 `custom_rules.list` 里那段删掉；
- DNS：清空「自定义 Fake-IP Filter」；
- 重载配置即可，OpenClash 不会破坏你的订阅文件；
- 建议动手前在 LuCI 里「配置管理」备份一次当前配置。

## 八、注意

1. **优先级必须最高**，否则会被 `GEOIP,CN,DIRECT` 之后的那条 `MATCH,代理` 吃掉；
2. 域名规则匹配的是**域名**；如果某站点在代码里写死 IP，用 `IP-CIDR,x.x.x.x/32,DIRECT,no-resolve`；
3. 直连后如果播放很慢，说明该站直连质量差，把它从名单里去掉即可；
4. 加了 fake-ip-filter 的域名，DNS 会走真实解析，**被污染时可能解析到错误 IP**；
   如果发现某个域名的 DNS 结果不对，把它从 filter 里移除，继续用 fake-ip + 代理；
5. 这套规则只影响「这些域名」，不会改变你其它流量的分流。

---

## 九、这台路由器上的实际状态（2026-12-04 已装好）

| 项 | 状态 |
|---|---|
| 系统 | iStoreOS 25.12.6 x86_64 |
| 日常用 | **OpenClash**（默认关，临时切到 PassWall） |
| 已写入 | `/etc/openclash/custom/openclash_custom_rules.list` 第 20–73 行：52 条 `DOMAIN-SUFFIX,<域名>,DIRECT` |
| 已写入 | `/etc/openclash/custom/openclash_custom_fake_filter.list` 第 181–234 行：52 条 `+.<域名>` |
| 已开启 | `openclash.config.enable_custom_clash_rules=1`、`custom_fakeip_filter=1` |
| 备份 | `/root/openclash.uci.bak-20261204-205858`、`/root/openclash-custom-bak-20261204-205858.tgz` |

这 52 个域名是「路由器直连实测能通」的那批（2xx/3xx），其余 118 个直连不通，继续走代理。

⚠️ **PassWall 和 OpenClash 会抢同一套 nftables/TPROXY，切换时务必先停一个再起另一个**：

```sh
/etc/init.d/passwall stop && /etc/init.d/openclash start     # 切到 OpenClash
/etc/init.d/openclash stop && /etc/init.d/passwall start     # 切回 PassWall
```

回滚 OpenClash 这次改动：

```sh
cp /root/openclash.uci.bak-20261204-205858 /etc/config/openclash
tar xzf /root/openclash-custom-bak-20261204-205858.tgz -C /etc/openclash
/etc/init.d/openclash restart
```

或者只删两块内容：`openclash_custom_rules.list` 里 `## ==== TVBOX-LAN ... END ====` 之间，
`openclash_custom_fake_filter.list` 同理，然后把两个开关关掉。
