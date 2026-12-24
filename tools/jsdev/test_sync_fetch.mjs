import { syncFetch } from './lib/sync-http.mjs';
const r=syncFetch('http://192.168.100.5:18090/api/runtime',{timeout:10000,headers:{'User-Agent':'tvbox-test'}});
console.log('code',r.code,'len',r.content.length,'err',r.error,'nodeRunner',r.content.includes('nodeRunner'));
