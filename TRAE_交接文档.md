# TVBox-LAN / OK影视 兼容性研发交接文档

> 交接对象：TRAE / 后续开发 AI
>
> 项目目录：`/vol1/1000/docker/tvbox-lan`
>
> 目标：继续解决 OK影视 Android 端的真实播放兼容性，重点验证请求头、Cookie、Referer、Java/Chaquopy、localProxy，以及 NAS 侧播放结果与电视端实际播放之间的差异。

---

## 1. 先说结论

当前“只有 3 个源”的状态**不是最终结论**，只是之前过度保守的安全筛选结果。

已经完成一次完整 200 源服务端链路复测：

```text
home → category → detail → playerContent
```

结果：

| 分类 | 数量 | 含义 |
|---|---:|---|
| `ok` | 54 | 服务端能完整走到播放结果，但还不等于 Android 客户端已播放 |
| `weak` | 116 | 首页/分类空、详情空、没线路，或需要网页解析 |
| `fail` | 30 | 异常、超时、播放地址为空、JSON/类型错误等 |

随后对 54 个 `ok` 源做了单集媒体响应检查：

```text
19 个：HTTP 200/206 媒体字节或合法 #EXTM3U 响应
```

这 19 个属于 **NAS 侧 L4 证据**，不是 Android OK影视 的 L5 实机播放证据。

**截至交接时 Android L5 实机确认数为 0**：本轮没有在爸爸的 OK影视 Android 设备上采集播放器日志或实际分片请求，因此不能声称这 19 个都能在该 App 播放。L4=服务器能收到媒体/播放列表响应；L5=真实 OK影视 播放器成功解码采样集数。

当前配置视图：

| 配置 | 当前数量 | 地址 | 说明 |
|---|---:|---|---|
| 平衡默认版 | 19 | `http://192.168.100.5:18080/ok.json` | 媒体响应已确认、且源站未判 dead |
| 保守版 | 8 | `http://192.168.100.5:18080/ok-safe.json` | 19 中再排除 parse/local/http_server 风险 |
| 全量实验版 | 200 | `http://192.168.100.5:18090/api/cfg/ok-lab` | 全量源，包含未验证和 Android 运行时依赖源 |

### 非常重要的证据边界

- NAS 能用 `requests` 拉到 m3u8、mp4、flv，不等于 OK影视 Android 播放器能解码。
- NAS 能跑 py 源，不等于 OK影视 Chaquopy 能跑同一个源。
- `playerContent` 返回 URL，不等于 URL 是媒体；可能是网页、解析页、需 Cookie 的临时链接。
- `parse=1` / `jx=1` 不等于源已死，而是需要 WebView/解析器/壳能力。
- `import java`、`http.server`、`localProxy`、写死 `127.0.0.1` 的源，必须做 Android 端 L5 验证。

---

## 2. 当前部署结构

```text
18080  tvbox-lan / nginx
       ├── /ok.json          默认平衡版 19
       ├── /ok-safe.json     保守版 8
       ├── /tvbox.json       当前静态平衡版 19
       ├── /tgyy.json        平衡版 19
       └── /py/*.py          200 个源文件

18090  tvbox-admin
       ├── /api/cfg/ok-lab       全量 200 源
       ├── /api/cfg/catvod       CMS 桥配置
       ├── /api/checkcfg         全量静态可达检查
       └── /api/publish          发布策略

18091  tvbox-player
       ├── /health
       ├── /api/home
       ├── /api/detail
       ├── /api/play
       ├── /api/probe/start
       ├── /api/probe/status
       ├── /parse
       ├── /r
       ├── /p
       └── /cms

18092  tvbox-parse-bridge.service
       └── FongMi/OK影视 parses.type=1 JSON 桥
```

当前 systemd 服务：

```bash
systemctl is-active tvbox-parse-bridge.service
systemctl is-active tvbox-static-guard.timer
```

两个都应为 `active`。

Docker 当前三容器均应为 `healthy`：

```bash
docker ps --filter name=tvbox --format '{{.Names}}\t{{.Status}}'
```

---

## 3. 当前真实媒体证据

证据文件：

```text
data/playback_verified.json
```

当前 `count=19`，每条记录包含：

- `key`
- `name`
- `result`
- `http_status`
- `content_type`
- `url`
- `bytes_sampled`
- `evidence`

当前 19 个源：

| key | 源名 | NAS 响应证据 | 静态风险/备注 |
|---|---|---|---|
| `py_c87a8c56` | 听书·喜马拉雅 | 206 `audio/mp4` | 无静态风险 |
| `py_25f89d1f` | 移动4k(1) | 200 HLS，`#EXTM3U` | 无静态风险 |
| `py_18f4c223` | 豆花影视 | 206 HLS | `parse1`，Android L5 待测 |
| `py_963de1ab` | 影视·LIBVIO | 206 `image/jpeg` | **Content-Type 与媒体不符，先人工确认，不能当确定可播** |
| `py_72f17210` | 影视·一起刷 | 206 HLS | `parse1` |
| `py_83a0e81a` | 影视·魔法影视 | 206 HLS | 写有 localhost/local 风险 |
| `py_9271e7eb` | 体育·咖啡直播 | 206 HLS | 无静态风险 |
| `py_39c2baa8` | 短剧·28短剧 | 200 HLS | `parse1` |
| `py_6f23dc26` | 短剧·牛牛短剧 | 200 HLS | `parse1` |
| `py_31791117` | 音乐·DJ呦呦 | 206 `audio/x-m4a` | 无静态风险 |
| `py_0fab082c` | 音乐·DJ哟呦 | 206 `audio/x-m4a` | 无静态风险 |
| `py_40d16187` | 音乐·千千音乐 | 206 `application/octet-stream` | `parse1` |
| `py_a11a59dc` | 音乐·音乐聚合 | 206 `audio/mpeg` | 无静态风险 |
| `py_6eca27995d` | 爱豆研究所 | 200 HLS 列表 | 自起 `http.server`，Android L5 待测 |
| `py_73b0886ef2` | 看剧AI | 206 HLS | `parse1` |
| `py_0bd5d7defb` | 色花堂🔞 | 200 HLS 列表 | local/localhost 风险 |
| `py_42d82a1a` | 听书·易听书网 | 206 `audio/mp4` | 无静态风险 |
| `py_d3d05af5` | 动漫·哈密瓜 | 206 HLS | `parse1` |
| `py_e190d269` | 糯米短剧(2) | 206 `application/octet-stream` | HLS 内容需 Android 播放器验证 |

> 这张表只证明 NAS 端单个采样集数的 HTTP 媒体/播放列表响应。`image/jpeg`、`octet-stream`、`parse1`、local、`http_server` 项不能仅凭 200/206 标成 Android 可播，必须做 L5。

其中静态扫描命中约：7 个 `parse1`、3 个 `local`、1 个 `http_server`；各类有交叉。19 个中约 8 个没有这些静态风险。

---

## 4. 重点待验证源

### 4.1 hongguo

当前信息：

```text
key:     py_2f001426ca
name:    hongguo
probe:   ok
liveness: ok
risk:    http_server + parse1
默认版:   未进入 playback_verified.json
```

问题点：

- 约 260 KB 的大脚本
- 使用 `http.server` / 本地 HTTP 服务逻辑
- 返回 `parse=1`
- 可能需要源内本地代理、特定 Referer、Cookie 或 Android 运行环境
- NAS 的服务端兼容层不能代表 Android Chaquopy 行为

优先级：**最高**。

### 4.2 免登录夸克系列

当前脚本：

```text
多多免登录夸克  py_7e1fc2f24e
二小免登录夸克  py_a8fd2ec2c5
虎斑免登录夸克  py_514424afff
花卷免登录夸克  py_eb046cc4bb
快映免登录夸克  py_8bb6498cbf
木偶免登录夸克  py_ff679e9834
欧歌免登录夸克  py_4f4db101ae
玩偶免登录夸克  py_ed68ac6829
```

共同风险：

```text
http.server = true
parse1      = true
jx1         = true
```

当前服务端探测：

- 多多、虎斑、快映、欧歌、玩偶：部分链路 `ok`
- 二小、花卷、木偶：当前首页/分类为空
- 全部都没有进入 19 个媒体响应确认白名单

这些源最可能出现：

- NAS 服务端返回地址，但 Android 端缺 Cookie/Token
- `jx=1` 需要 OK影视自己的解析器
- 本地代理端口指向电视设备自身
- 夸克临时链接过期、地区/UA/Referer 不匹配
- Java/Chaquopy 与服务端兼容层行为不一致

---

## 5. Android / OK影视 L5 验证方法

### 5.1 不要只看 NAS `/api/play`

必须在真实 OK影视 Android 设备上点一次具体集数，并记录：

```text
配置加载是否成功
py 文件是否成功下载
源是否能显示分类
详情是否有剧集
选择集数后是否调用 playerContent
最终播放器收到的 URL
播放器报错
```

NAS 端只能确认 L4：

```text
HTTP 200/206 媒体响应或合法 HLS
```

Android 端要确认 L5：

```text
真实 OK影视 播放器能打开并播放采样集数
```

### 5.2 请求头验证矩阵

每个重点源至少记录这些字段，值涉及 Cookie/Token 时必须脱敏：

| 字段 | NAS 服务端 | OK影视 Android | 是否一致 |
|---|---|---|---|
| User-Agent | 例如 Python/自定义 UA | Android/OK影视 UA |  |
| Referer | playerContent 返回值 | Android 实际请求 |  |
| Origin | 若有 | Android 实际请求 |  |
| Cookie | 脱敏后记录是否存在 | Android 是否有 |  |
| Authorization | 只记录存在/不存在 | Android 是否有 |  |
| Range | `bytes=0-1023` | 播放器实际 Range |  |
| Accept | 请求头 | Android 实际请求 |  |
| Content-Type | 响应头 | Android 实际响应 |  |
| TLS/HTTPS | Python TLS | Android TLS |  |
| 重定向 | 302 链 | Android 是否跟随 |  |

重点不是只比较 UA。很多站点会根据：

- Cookie
- TLS 指纹
- Android WebView
- Referer/Origin
- Range 请求
- 临时 Token
- 地区和出口 IP

做访问控制。

### 5.3 Android 日志采集

不知道 OK影视包名时先查：

```bash
adb devices
adb shell pm list packages | grep -Ei 'ok|tvbox|fongmi|catvod|影视'
```

清日志后操作一次失败源：

```bash
adb logcat -c
adb logcat -v time > /tmp/ok影视-play.log
```

也可以筛关键词：

```bash
adb logcat -v time | grep -Ei \
'chaquopy|python|base\.spider|localProxy|proxyM3u8|proxyMedia|jx|parse|okhttp|exoplayer|ijk|ssl|cookie|token|exception|error'
```

TRAE 分析日志时重点查：

```text
ModuleNotFoundError
No module named
ImportError
JavaException
NameError
localProxy
getProxyUrl
parse=1
jx=1
HTTP 403/401/404/410/5xx
SSL handshake
```

不要把完整 Cookie、Authorization、夸克 Token 写进交接报告或代码仓库。

### 5.4 每个源的最小 Android 测试表

```text
源名：
key：
OK影视版本：
Android 版本：
设备型号：
网络出口：
配置地址：

[加载]
配置能否刷新：
py 是否下载：
分类是否出现：

[详情]
搜索是否有结果：
详情是否有剧集：
线路数量：

[播放]
playerContent 是否调用：
parse：
jx：
playUrl：
返回 URL 类型：直链 / m3u8 / 网页 / localProxy
播放器结果：成功 / 黑屏 / 转圈 / 报错

[请求]
UA：已脱敏
Referer：已脱敏
Cookie：有/无，值不记录
Origin：有/无
HTTP 状态：
Content-Type：

[结论]
L5 Android 已确认 / 需要解析器 / 缺依赖 / 网络失败 / 源站失败
```

---

## 6. Android 重点专项

### 6.1 `import java` 源

当前有 3 个源依赖 Java/Android 桥：

```text
影视·咸鱼影视
短剧·红果短剧最终版
短剧·红果短剧加了个排行榜
```

这类源：

- 不应该用 NAS `tvbox-player` 的 Python 兼容层判断最终可用性
- 必须在 Android OK影视 Python/Chaquopy 环境测试
- 非 Android 壳、非 py 版壳不要放默认配置

### 6.2 `http.server / localProxy` 源

如果源中出现：

```python
from http.server import ...
from socketserver import ...
def localProxy(...)
def getProxyUrl(...)
```

必须确认：

1. 本地服务是由谁启动：源脚本、OK影视，还是 NAS
2. 返回地址是不是 `127.0.0.1`
3. 如果是 `127.0.0.1`，这个地址在 Android 上代表电视本机，不代表 NAS
4. `localProxy` 的 `m3u8/media/ts` 参数是否真的被 OK影视 App 调用
5. m3u8 的分片和 `#EXT-X-KEY` 是否也走同一个代理
6. 代理是否带上原始 Referer/UA/Cookie

### 6.3 夸克免登录源

重点观察：

```text
是否需要 Cookie
Token 是否每次刷新
分享链接是否过期
playerContent 返回 parse/jx 是否正确
直链是否是 302
直链是否带 Referer
m3u8/分片是否仍需要夸克请求头
```

测试时不能只验证 `/api/home`。必须点一集并等待真实播放器请求分片。

---

## 7. TRAE 开发任务顺序

### P0：先读取并保护当前状态

```bash
cd /vol1/1000/docker/tvbox-lan
python3 - <<'PY'
import json,glob
for f in ['data/sites.json','data/playback_verified.json','data/usability.json','data/publish.json']:
    print(f)
    print(json.load(open(f,encoding='utf-8')).keys())
print('py files',len(glob.glob('www/py/*.py')))
PY
```

不要删除、重命名或重新生成 `www/py/py_*.py`。

### P1：做 Android L5 测试工具

建议 TRAE 增加一个 Android 端测试模式，把每个源的：

- playerContent 原始结果
- header 键名
- parse/jx/playUrl
- localProxy 参数键名
- 最终媒体请求状态
- 播放器错误

写入独立的：

```text
data/android_playback_verified.json
```

不要覆盖：

```text
data/usability.json
data/playback_verified.json
```

它们分别代表服务端探测和 NAS L4 证据。

### P2：建立五级证据

```text
L0  py 文件能下载/import
L1  首页/分类有内容
L2  详情有剧集
L3  playerContent 返回 URL
L4  NAS 收到媒体字节或合法 HLS
L5  OK影视 Android 播放器真实播放成功
```

默认 OK 配置只应该使用 L4；如果要宣传“OK影视可播”，必须进入 L5。

### P3：分配置视图

```text
ok.json       当前 19 个 L4 媒体响应确认源
ok-safe.json  当前 8 个 L4 且静态风险较低源
ok-lab        200 个全量实验源
```

等 Android L5 证据产生后，再增加：

```text
ok-android.json
```

### P4：解析候选单独处理

全量复测目前有 7 个明确提示“播放页需要专用网页解析器”的候选：

```text
影视·FoFo影院
影视·优酷
影视·君念影院
影视·初见影视
影视·影巢
影视·手机影院
影视·第九短剧
```

不要直接放入 L4 默认平衡版。每个源分别测试：

- OK影视 WebView 能否嗅探
- `parses.type=1` 桥能否返回真实媒体
- Android 播放器是否跟随 302
- 目标媒体的分片/密钥是否需要头部

### P5：只有明确授权才重启/重建

当前容器已经健康。后续改 Python 代码后，必须明确告诉用户：

```text
代码已经落盘，但需要重启 tvbox-admin/tvbox-player 才会进入进程
```

禁止自行执行 `compose down/up` 或重建容器。

---

## 8. 当前验证命令

### 配置数量

```bash
curl -s http://192.168.100.5:18080/ok.json | python3 -c 'import sys,json;print(len(json.load(sys.stdin)["sites"]))'
curl -s http://192.168.100.5:18080/ok-safe.json | python3 -c 'import sys,json;print(len(json.load(sys.stdin)["sites"]))'
curl -s http://192.168.100.5:18090/api/cfg/ok-lab | python3 -c 'import sys,json;print(len(json.load(sys.stdin)["sites"]))'
```

预期：

```text
19
8
200
```

### 解析桥

```bash
curl -s http://192.168.100.5:18092/health
curl -s 'http://192.168.100.5:18092/parse?url=https%3A%2F%2Fexample.com%2Findex.m3u8'
curl -s 'http://192.168.100.5:18092/parse?url=https%3A%2F%2Fexample.com%2Fplay.html%3Fa%3D1%26b%3D2'
```

网页回退结果中的 `/r` 地址必须是：

```text
http://192.168.100.5:18091/r?u=...
```

不能是：

```text
http://127.0.0.1:18091/...
```

### 后台全量静态检查

```bash
curl -s http://192.168.100.5:18090/api/checkcfg | python3 -m json.tool
```

当前预期：

```text
tvbox: sites=19, py_checked=19, ok=true
ok:    sites=19, py_checked=19, ok=true
tgyy:  sites=19, py_checked=19, ok=true
catvod: ok=true, port=18090
player: ok=true
```

### 服务状态

```bash
systemctl is-active tvbox-parse-bridge.service tvbox-static-guard.timer
docker ps --filter name=tvbox --format '{{.Names}}\t{{.Status}}'
```

---

## 9. 重要备份

改动前完整备份：

```text
/vol1/1000/docker/tvbox-lan/backup/ok-compat-20261206-160517
```

重启前运行数据备份：

```text
/vol1/1000/docker/tvbox-lan/backup/pre-restart-20261206-203607
```

播放扩展阶段备份：

```text
/vol1/1000/docker/tvbox-lan/backup/playback-expansion-20261206-230939
```

最终媒体证据：

```text
/vol1/1000/docker/tvbox-lan/data/playback_verified.json
```

全量探测快照：

```text
/vol1/1000/docker/tvbox-lan/data/usability.json
```

播放审计材料：

```text
/vol1/1000/docker/tvbox-lan/data/playback_audit/
```

---

## 10. 交接时不要误判

不要写：

```text
“只有 3 个源能播”
```

正确写法：

```text
当前有 19 个源通过 NAS 侧媒体响应证据；
其中 Android OK影视 L5 尚未完成，hongguo 与免登录夸克必须优先做实机验证；
默认平衡版不是 Android 最终保证版。
```

TRAE 的第一优先级不是继续扩大静态白名单，而是建立 Android 端 L5 证据链：

```text
OK影视 App 实际 Python/Chaquopy 运行
→ 实际请求头/Cookie/Referer
→ localProxy/Java 能力
→ 真实播放器分片请求
→ Android 解码结果
```

只有这条链路完整，才能把 `hongguo` 和免登录夸克真正加入 Android 默认配置。
