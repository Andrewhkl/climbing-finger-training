const fs = require('fs'), vm = require('vm'), assert = require('assert'), crypto = require('crypto');
const html = fs.readFileSync('GripObsidian.html', 'utf8');
const settingsStart = html.indexOf('<dialog id="settings"');
const settings = html.slice(settingsStart, html.indexOf('</dialog>',settingsStart));
for (const id of ['cal', 'check', 'forget', 'demo', 'restForce', 'restSeconds']) assert(settings.includes(`id="${id}"`));
assert(!settings.includes('id="zero"'));

const elements = {}, storage = {}, timers = [], serialEvents = {};
const drawing = { clearRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, fillText(){}, arc(){}, fill(){}, fillRect(){} };
const document = { getElementById(id) { return elements[id] ??= {textContent:'', value:'', disabled:false, replaceChildren(){}, appendChild(){}, getContext(){return drawing}, showModal(){this.open=true}, close(){this.open=false}} }, createElement(){return {}} };
const localStorage = { getItem(k){return storage[k]??null}, setItem(k,v){storage[k]=v}, removeItem(k){delete storage[k]} };
let ports = [], opens = 0, closes = 0, pending;
const device = {
 getInfo(){return {usbVendorId:0x1a86,usbProductId:0x7523}},
 async open(){opens++}, async close(){closes++},
 readable: {getReader(){return {read(){return new Promise((resolve,reject)=>{pending={resolve,reject}})}, cancel(){pending.resolve({done:true});return Promise.resolve()}, releaseLock(){}}}}
};
const serial = {async getPorts(){return ports}, async requestPort(){return device}, addEventListener(n,fn){serialEvents[n]=fn}};
const ctx = {document, window:{addEventListener(){}}, localStorage, crypto, console, Date, TextDecoder, setInterval(fn,ms){timers.push({fn,ms});return timers.length}, clearInterval(){}, navigator:{serial}, indexedDB:{open(){throw Error('no db')}}};
vm.createContext(ctx);
vm.runInContext(html.split('<script>')[1].split('</script>')[0],ctx);
const tick = () => new Promise(r=>setTimeout(r,0));
(async()=>{
 await tick(); assert.equal(opens,0);
 elements.openSettings.onclick(); assert(elements.settings.open); elements.closeSettings.onclick(); assert(!elements.settings.open);
 ports=[device]; serialEvents.connect(); await tick(); assert.equal(opens,1); assert.equal(elements.connect.textContent,'断开');
 assert.match(elements.msg.textContent,/自动归零/);
 vm.runInContext('for(let t=0;t<=2100;t+=100) sample(t,100000+(t%200?10:-10))',ctx);
 assert.match(elements.msg.textContent,/自动归零完成/); assert.equal(vm.runInContext('autoZeroPending',ctx),false); assert(Math.abs(vm.runInContext('off',ctx)-100000)<20);
 pending.reject(new Error('unplugged')); ports=[]; await tick(); assert.equal(closes,1); assert.equal(elements.connect.textContent,'连接 USB');
 ports=[device]; timers.find(t=>t.ms===4000).fn(); await tick(); assert.equal(opens,2); assert.equal(vm.runInContext('autoZeroPending',ctx),true);
 vm.runInContext('for(let t=0;t<=2100;t+=100) sample(t,200000+(t%200?2000:-2000))',ctx); assert.equal(vm.runInContext('autoZeroPending',ctx),true); assert.match(elements.msg.textContent,/保持静止/);
 vm.runInContext('for(let t=2200;t<=4500;t+=100) sample(t,200000)',ctx); assert.equal(vm.runInContext('autoZeroPending',ctx),false); assert(Math.abs(vm.runInContext('off',ctx)-200000)<20);
 await elements.connect.onclick(); await tick(); assert.equal(closes,2);
 timers.find(t=>t.ms===4000).fn(); await tick(); assert.equal(opens,2,'manual disconnect must pause automatic reconnect');
 await elements.connect.onclick(); await tick(); assert.equal(opens,3,'manual reconnect works');
 await elements.connect.onclick(); await tick();
 elements.demo.onclick(); assert.equal(elements.demo.textContent,'结束模拟'); assert(elements.connect.disabled); elements.demo.onclick();
 assert(!elements.connect.disabled);
 console.log('settings, auto-connect, unplug/reconnect, manual disconnect, simulation passed');
})().catch(e=>{console.error(e);process.exit(1)});
