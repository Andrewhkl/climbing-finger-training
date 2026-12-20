const fs=require('fs'),vm=require('vm'),assert=require('assert'),crypto=require('crypto');
const elements={},storage={gripRequiresVerifyV1:'1'},timers=[];
const canvas={clearRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},fillText(){},arc(){},fill(){},fillRect(){}};
function element(){return {textContent:'',value:'',disabled:false,children:[],replaceChildren(){this.children=[]},appendChild(child){this.children.push(child)},getContext(){return canvas}}}
const document={getElementById(id){return elements[id]??=element()},createElement(){return element()}};
const localStorage={getItem(k){return storage[k]??null},setItem(k,v){storage[k]=v},removeItem(k){delete storage[k]}};
localStorage.gripLiteV1='250.5';
const ctx={document,window:{addEventListener(){}},localStorage,crypto,console,Date,setInterval(fn,ms){timers.push({fn,ms});return timers.length},clearInterval(){},navigator:{},indexedDB:{open(){throw Error('test no DB')}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync('GripObsidian.html','utf8').split('<script>')[1].split('</script>')[0],ctx);
const evaluate=source=>vm.runInContext(source,ctx);
assert.equal(storage.gripRequiresVerifyV1,undefined,'old review lock must be cleared');
assert.equal(evaluate('k'),250.5,'saved calibration must survive the upgrade');
assert.equal(localStorage.gripLiteV1,'250.5','saved calibration must not be modified');
ctx.short=Array.from({length:10},(_,i)=>[i*100,40]);
ctx.oneSecond=Array.from({length:11},(_,i)=>[i*100,40+(i%2)*0.5]);
ctx.withSpike=[[0,90],...Array.from({length:12},(_,i)=>[100+i*100,40+(i%2)*0.5])];
ctx.withGap=[[0,40],[100,40],[200,40],[300,40],[400,40],[500,40],[900,40],[1000,40],[1100,40],[1200,40],[1300,40],[1400,40]];
ctx.unstable=Array.from({length:15},(_,i)=>[i*100,i%2?40:41.01]);
ctx.boundary=Array.from({length:11},(_,i)=>[i*100,i%2?40:41]);
assert.equal(evaluate('stableMetric(short)'),null,'0.9 seconds is not sufficient');
assert.equal(evaluate('stableMetric(oneSecond).value'),40.5);assert.equal(evaluate('stableMetric(oneSecond).hold'),1);
assert.equal(evaluate('stableMetric(withSpike).value'),40.5,'short spike must not win');
assert.equal(evaluate('stableMetric(withGap)'),null,'gap must break continuous interval');
assert.equal(evaluate('stableMetric(unstable)'),null,'more than 1kg spread must fail');
assert.equal(evaluate('stableMetric(boundary).value'),41,'exactly 1kg spread is accepted');
assert.equal(evaluate('stableMetric([])'),null);
function brute(points){let best=null;for(let i=0;i<points.length;i++){let lo=Infinity,hi=-Infinity;for(let j=i;j<points.length;j++){if(j>i&&(points[j][0]<=points[j-1][0]||points[j][0]-points[j-1][0]>250))break;lo=Math.min(lo,points[j][1]);hi=Math.max(hi,points[j][1]);if(hi-lo>1+1e-9)break;let duration=points[j][0]-points[i][0];if(duration>=1000&&(!best||hi>best.value||(hi===best.value&&duration/1000>best.hold)))best={value:hi,hold:duration/1000}}}return best}
let seed=42;function random(){seed=(1664525*seed+1013904223)>>>0;return seed/2**32}
for(let trial=0;trial<100;trial++){let t=0,v=40,points=[];for(let i=0;i<80;i++){t+=random()<.04?300:100;v=Math.round((v+(random()-.5)*.4)*100)/100;points.push([t,v])}ctx.candidate=points;let got=evaluate('stableMetric(candidate)'),want=brute(points);assert.equal(got?.value,want?.value);assert.equal(got?.hold,want?.hold)}
const items=[
 {id:'actual',day:'2026-12-18',time:'12:00:00',peak:'90.00',curve:ctx.withSpike,demo:false},
 {id:'short',day:'2026-12-18',time:'13:00:00',peak:'80.00',curve:ctx.short,demo:false},
 {id:'bad',day:'2026-12-18',time:'15:00:00',peak:'3821.81',curve:Array.from({length:12},(_,i)=>[i*100,3821]),demo:false},
 {id:'simulation',day:'2026-12-18',time:'14:00:00',peak:'99.00',curve:Array.from({length:12},(_,i)=>[i*100,99]),demo:true},
 {id:'simonly',day:'2026-12-19',time:'14:00:00',peak:'12.00',curve:Array.from({length:12},(_,i)=>[i*100,12]),demo:true}
];
localStorage.gripSessionsV1=JSON.stringify(items);
evaluate("calendarMonth=new Date(2026,11,1);selectedDay='2026-12-18';selectedSessionId=null;renderTraining()");
let dec18=elements.calendarGrid.children.find(x=>x.title?.startsWith('2026-12-18'));
assert(dec18.className.includes('has-data'));assert(dec18.className.includes('selected'));
assert.equal(elements.dayPeak.textContent,'40.50');assert.equal(elements.dayHold.textContent,'1.1');assert.equal(elements.peakLabel.textContent,'当天最高指力');
assert(elements.sessionSelect.children.find(x=>x.value==='bad').textContent.includes('异常'));
elements.calendarGrid.children.find(x=>x.title?.startsWith('2026-12-19')).onclick();
assert.equal(elements.dayPeak.textContent,'—');assert(elements.dayInfo.textContent.includes('模拟数据不计入'));
elements.calendarGrid.children.find(x=>x.title?.startsWith('2026-12-20')).onclick();assert.equal(elements.dayPeak.textContent,'—');assert(elements.sessionSelect.disabled);
elements.prevMonth.onclick();assert.equal(elements.monthTitle.textContent,'2026 年 11 月');
evaluate("demo=false;autoZeroPending=false;k=100;off=0;buf=[];prev=-1;session=[];roundMeta=null;sessionStart=null;lastSessionT=-1;peak=null;rawPeak=null;roundRevision=0;savedRevision=0");
for(let i=0;i<=20;i++)evaluate(`sample(${i*100},4000)`);
assert.equal(elements.peak.textContent,'40.00','live peak requires a continuous second');
for(let i=21;i<=24;i++)evaluate(`sample(${i*100},20000)`);
assert.equal(evaluate('k'),100,'overrange must preserve calibration');
assert.equal(evaluate('off'),0,'overrange must not remove the zero offset');
assert.equal(storage.gripRequiresVerifyV1,undefined,'overrange must not lock calibration');
assert(evaluate('session.some(p=>p[1]===null)'),'abnormal samples create a gap');
for(let i=25;i<=45;i++)evaluate(`sample(${i*100},1000)`);
assert.equal(elements.live.textContent,'10.00','normal measurements automatically resume');
assert.equal(elements.peak.textContent,'40.00','prior peak remains available');
assert.equal(evaluate('session.some(p=>p[1]>100)'),false,'overrange values are not stored');
assert.equal(evaluate("stableMetric([[0,40],[100,40],[200,40],[300,40],[400,40],[500,null],[600,40],[700,40],[800,40],[900,40],[1000,40]])"),null,'discarded sample breaks continuity');
assert(evaluate("focusCurve([[0,40],[100,40],[200,null],[300,40],[400,40]]).some(p=>p[1]===null)"),'saved curve must retain a gap');
console.log('1-second stable maximum, spikes, gaps, invalid ranges and calendar passed');
