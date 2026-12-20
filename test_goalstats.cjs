const fs=require('fs'),vm=require('vm'),assert=require('assert'),crypto=require('crypto');
const html=fs.readFileSync('GripObsidian.html','utf8'),elements={},data={},timers=[],events=[];const base=Date.UTC(2026,11,20,12);let now=base,failStats=false;
const canvas={clearRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},fillText(){},arc(){},fill(){},fillRect(){},setLineDash(){}};
function element(){return {textContent:'',value:'',checked:false,disabled:false,style:{},children:[],hidden:false,replaceChildren(){this.children=[]},appendChild(x){this.children.push(x)},getContext(){return canvas},showModal(){this.open=true},close(){this.open=false}}}
const document={getElementById(id){return elements[id]??=element()},createElement(){return element()}};
const localStorage=new Proxy({getItem(k){return data[k]??null},setItem(k,v){if(failStats&&k==='gripWorkoutSummariesV1')throw Error('quota');data[k]=String(v)},removeItem(k){delete data[k]}},{get(o,p){return p in o?o[p]:data[p]},set(o,p,v){data[p]=String(v);return true}});
class FakeDate extends Date{constructor(...a){super(...(a.length?a:[now]))}static now(){return now}}
const ctx={document,window:{addEventListener(n,f){events.push({n,f})},confirm(){return true}},localStorage,crypto,console,Date:FakeDate,performance:{now(){return now-base}},setInterval(fn,ms){timers.push({fn,ms});return timers.length},clearInterval(){},navigator:{}};
vm.createContext(ctx);vm.runInContext(html.split('<script>')[1].split('</script>')[0],ctx);const run=s=>vm.runInContext(s,ctx);
assert.equal(elements.planSensorControl.checked,false,'default mode must be free');
elements.managePlans.onclick();elements.newPlan.onclick();elements.planName.value='达标统计';elements.planTarget.value='40';elements.planTolerance.value='1';elements.planPull.value='10';elements.planRepRest.value='2';elements.planReps.value='2';elements.planSets.value='1';elements.planSetRest.value='0';elements.savePlan.onclick();elements.closePlanEditor.onclick();

assert.equal(run('currentPlan().sensorControl'),false);elements.planStart.onclick();now+=10000;run('tickWorkout()');assert(elements.heroPhase.textContent.includes('等待'));
let t=0;function feed(v,dt=100){now+=dt;t+=dt;run(`latestForce=${v};latestForceAt=Date.now();trackGoalSample(${t},${v});tickWorkout();workoutSample(${t},${v});if(workout&&workout.goalLastT===null)trackGoalSample(${t},${v})`)}
feed(39);feed(40);feed(40);feed(41);feed(39);feed(40);feed(40);assert.equal(run('workout.goalAboveMs'),300);assert(elements.heroGoal.textContent.includes('00:00.3'));
feed(40,500);assert.equal(run('workout.goalAboveMs'),300,'gap excluded');feed(40);assert.equal(run('workout.goalAboveMs'),400);
let day=run('localDay(new Date())'),id=run('workout.id');failStats=true;run("queueWorkoutSummary(workout,'进行中')");assert.equal(run('pendingWorkoutSummaries.length'),1);failStats=false;run("queueWorkoutSummary(workout,'进行中')");assert.equal(JSON.parse(data.gripWorkoutSummariesV1).find(x=>x.id===id).aboveMs,400);
elements.planPause.onclick();now+=5000;feed(40);feed(40);assert.equal(run('workout.goalAboveMs'),400);elements.planPause.onclick();feed(40);feed(40);assert.equal(run('workout.goalAboveMs'),500);
run("queueWorkoutSummary(workout,'进行中')");run(`selectedDay='${day}';renderTraining()`);assert.equal(elements.dayGoalTime.textContent,'00:00.5');feed(0,100);feed(0,100);feed(0,100);feed(0,100);assert.equal(elements.planPhase.textContent,'次数间休息');assert.equal(run('workout.goalAboveMs'),500);elements.planStop.onclick();assert.equal(JSON.parse(data.gripWorkoutSummariesV1).find(x=>x.id===id).status,'已结束');
// Actual serial samples update stats; simulated samples are never recorded.
run('k=100;off=0;prev=-1;buf=[];autoZeroPending=false;demo=false');elements.planStart.onclick();now+=10000;run('tickWorkout()');for(let i=0;i<=20;i++){now+=100;run(`sample(${i*100},4000)`)}assert(run('workout.goalAboveMs')>=1700);elements.planStop.onclick();elements.planStart.onclick();now+=10000;run('tickWorkout()');run('demo=true');for(let i=21;i<=30;i++){now+=100;run(`sample(${i*100},4000)`)}assert.equal(run('workout.goalObservedMs'),0);run('demo=false');elements.planStop.onclick();
console.log('goal statistics, sample gaps, pause, local persistence and real measurement passed');
