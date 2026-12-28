"""Read-only source diagnosis helper for the P2 Agent MVP.

This deterministic first version consumes structured evidence only. It never changes
CFG/health/evidence and never returns a final verdict: every action is advice.
"""


def _out(title, hypothesis, evidence, actions, priority="normal"):
    return {"ok": True, "mode": "rules-v1", "scope": "advice_only", "autoApply": False,
            "title": title, "hypothesis": hypothesis, "evidence": evidence,
            "actions": actions, "priority": priority}


def _evidence(x):
    e = []
    for key, label in (("status", "统一状态"), ("searchState", "搜索状态"), ("searchItems", "自搜命中"),
                       ("pollutionItems", "垃圾词命中"), ("searchError", "搜索错误"), ("engine_ok", "engine_ok"),
                       ("media_ok", "media_ok"), ("tier", "deep tier"), ("tv", "tv"),
                       ("playbackOk", "本机实播通过"), ("viaDoh", "DoH 复验"),
                       ("mediaError", "媒体错误")):
        v = x.get(key)
        if v not in (None, ""): e.append("%s=%s" % (label, v))
    return e


def diagnose(item):
    x = item if isinstance(item, dict) else {}
    st = str(x.get("status") or "untested")
    ss = str(x.get("searchState") or "")
    ev = _evidence(x)
    if st == "unknown":
        return _out("待确认（不判死）", "网络超时、限流或搜索验证未完成；尚无证据表明源已死亡。", ev,
                    ["等待 5–10 分钟后再检测", "仍失败可用外部多节点复核", "保持 unknown，不计入 failStreak；不要自动转正或标失效"], "high")
    if st == "searchbad":
        if ss == "polluting":
            return _out("搜索污染", "源忽略搜索词：不存在的词仍返回内容，会污染搜索结果。", ev,
                        ["已从 promoted 降为 candidate（可恢复隔离）", "不要手动转正；源站修复并重新检测通过后可恢复", "若需要，测试备用搜索参数或在客户端确认"], "high")
        if ss == "unsearchable":
            return _out("搜索不可用：搜不到自己的标题", "源列表正常，但用源自己的标题都搜不到内容。", ev,
                        ["先换真实热词再测一次确认", "重试后仍为 unsearchable → 保持隔离，暂不标失效", "记录为搜索质量异常，修复后复测"], "high")
        if ss == "list_only":
            return _out("搜索接口不可用", "列表请求成功，但搜索请求返回非 JSON、HTTP 错误或空响应。", ev,
                        ["稍后重测一次；429/超时不会判死", "若持续失败可试 ac=detail&wd= 或 POST 搜索（需用户确认后再实现）", "保持隔离状态，不要标为死源"], "high")
        return _out("搜索质量异常", "源的搜索可用性未通过，但目前证据不足以判断为失效。", ev, ["复测并查看 searchError", "保持隔离，优先修复"], "high")
    if st == "client":
        if x.get("hasPlaybackCandidate"):
            return _out("有候选 URL；请用本机实播确认", "服务端只能拿到列表/详情，没有确认客户端真实起播；已有最终 URL 候选。", ev,
                        ["回到本页点「本机实播」用 FongMi /device,/media 确认", "确认后证据会写回 health summary", "本机实播通过前不要升级为可用"], "normal")
        return _out("需客户端/代理验证", "该源是 CSP/JAR/特殊解析或服务端网络不可达，不能由 HTTP 直接判定。", ev,
                    ["优先在已安装的 FongMi / OK影视 客户端人工搜索试播", "等待后续 CSP 客户端级验证或补齐更可靠的解析接口", "不要把当前状态当失效"], "normal")
    if st == "dead":
        return _out("已确认失效", "源返回明确错误/空数据或长期确认失败。", ev,
                    ["先复测一次，避免偶发故障", "仍确认失败时保持隔离，不要删除源记录", "7 天内可恢复证据会自动回到可用"], "high")
    if st == "ok":
        if not x.get("playbackOk"):
            return _out("媒体探测通过，但尚未本机实播", "引擎拿到了可探测的媒体地址；还没有 FongMi 实际起播证据。", ev,
                        ["点「本机实播」获取 state=3 / position>0 的设备证据", "本机实播通过前，仅视为媒体层通过"], "normal")
        return _out("已有实播证据", "搜索验证与媒体层通过，且已有本机 FongMi 起播证据。", ev,
                    ["进入后续的稳定性复测；不要只凭一次成功长期免检"], "low")
    if st == "pan":
        return _out("网盘源", "需要客户端登录/解析，HTTP 直连不能证明可用。", ev, ["在客户端网盘解析中验证"], "normal")
    return _out("尚无检测证据", "源还没被检测过，无法给出判断。", ev, ["先运行 CMS / JS / 本机实播检测"], "normal")
