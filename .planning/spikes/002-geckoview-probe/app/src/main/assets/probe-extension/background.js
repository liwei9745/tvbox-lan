// Experiment: every request is checked before it reaches the network stack.
const ORIGIN = "http://127.0.0.1:46761";
const ALLOWED = new Set([
  ORIGIN + "/probe.html",
  ORIGIN + "/index.m3u8",
  ORIGIN + "/manifest.mpd",
  ORIGIN + "/fake.m3u8",
  ORIGIN + "/denied.m3u8",
  ORIGIN + "/redirect.m3u8"
]);

function send(message) {
  const pending = browser.runtime.sendNativeMessage("browser", message);
  if (pending && typeof pending.catch === "function") pending.catch(() => {});
}

browser.webRequest.onBeforeRequest.addListener((details) => {
  if (ALLOWED.has(details.url)) return {};
  let host = "", port = "", path = "invalid";
  try {
    const parsed = new URL(details.url);
    host = parsed.hostname;
    port = parsed.port;
    path = parsed.pathname;
  } catch (_) {}
  send({type: "blocked", host, port, path, method: String(details.method || ""), resource: String(details.type || "")});
  return {cancel: true};
}, {urls: ["<all_urls>"]}, ["blocking"]);

send({type: "ready"});
