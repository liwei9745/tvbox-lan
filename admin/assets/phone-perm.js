/* ============ phone-perm.js：手机版 Android 运行保障 ============ */
// Android INTERNET 是安装时自动授予的普通权限；MIUI 的「联网控制」需用户另行放行。
// 通知权限（Android 13+）与忽略电池优化可以通过系统对话框申请。

function host(){ return window.TVBoxHost && typeof window.TVBoxHost.permissionState === 'function' ? window.TVBoxHost : null; }
function state(){
  try { const h=host(); if(!h) return null; const s=JSON.parse(h.permissionState()); return s && s.mobile ? s : null; } catch(e){ return null; }
}
function item(title, detail, label, action){
  return '<div class="phone-perm-item"><div class="phone-perm-txt"><b>'+title+'</b><span>'+detail+'</span></div>'+
    (label ? '<button type="button" class="btn sm ghost" data-perm="'+action+'">'+label+'</button>' : '')+'</div>';
}
export function initPhonePerm(){
  const box=document.getElementById('phonePerm'); if(!box) return;
  function render(){
    const s=state(); if(!s){ box.hidden=true; box.innerHTML=''; return; }
    const parts=[];
    if(!s.network) parts.push(item('无法联网','手机版下载预设源、检测源和拉取客户端配置都需要联网。小米手机请在「联网控制」中放行 TVBox-LAN。','打开网络设置','network'));
    else if(!s.validated) parts.push(item('网络可能不可用','已连接网络，但系统尚未确认可以访问互联网。请检查 WLAN / 移动数据或代理设置。','打开网络设置','network'));
    if(!s.battery) parts.push(item('后台可能被系统休眠','请允许忽略电池优化，避免手机锁屏后本机服务被系统清理。','去允许','battery'));
    if(!s.notification) parts.push(item('服务通知未开启','Android 13+ 需要通知权限显示前台服务运行状态。','允许通知','notification'));
    if(!parts.length){ box.hidden=true; box.innerHTML=''; return; }
    box.hidden=false;
    box.innerHTML='<div class="phone-perm-head"><b>手机版运行保障</b><span class="hint">完成以下授权，避免联网和后台服务受限</span></div>'+parts.join('')
      +'<div class="phone-perm-note">小米 / 红米若后台仍被清理：请在「应用信息 → 省电策略 / 自启动」设为无限制。 <button type="button" class="btn ghost sm" data-perm="appinfo">应用信息</button></div>';
  }
  box.addEventListener('click',e=>{
    const b=e.target.closest('[data-perm]'); if(!b) return; const h=host(); if(!h) return;
    try{
      if(b.dataset.perm==='notification') h.requestNotificationPermission();
      else if(b.dataset.perm==='battery') h.requestIgnoreBatteryOptimization();
      else if(b.dataset.perm==='network') h.openNetworkSettings();
      else if(b.dataset.perm==='appinfo') h.openAppDetails();
    }catch(e){}
    setTimeout(render,600); setTimeout(render,1600);
  });
  window.addEventListener('tvbox-resume',render);
  window.addEventListener('focus',render);
  document.addEventListener('visibilitychange',()=>{ if(!document.hidden) render(); });
  render(); setInterval(render,15000);
}
