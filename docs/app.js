"use strict";
const $ = id => document.getElementById(id);
const number = n => n.toLocaleString("en-US");
const seconds = n => n < 1000 ? Math.round(n)+" ms" : (n/1000).toFixed(2)+" s";
const used = t => t.input+t.output;
const total = turns => turns.reduce((sum,t)=>sum+used(t),0);
const views = {ledger:"40 seats",compact:"Open by row",groups:"Valid groups"};
const proof = {"compact/example":"compact.jpg","compact/swap":"comparison.jpg","compact/schema":"quote.jpg","groups/schema":"groups.jpg"};
const reasons = {
  taken:["Taken","At least one seat is already taken."],
  aisle:["Aisle","Seats 5 and 6 are consecutive on paper. The aisle separates them."],
  wrong_count:["Party size","The number of seats doesn’t match the size of the party."],
  budget:["Budget","This group would cost more than the total budget."],
  missed_group:["False no-fit","The model gave up while a group was still available."],
  format:["Invalid JSON","The reply could not be parsed as quote arguments."],
  split_row:["Different rows","Everyone needs to sit in the same row."],
  not_consecutive:["Not adjacent","The group needs distinct consecutive seats."],
  bad_label:["Seat label","This seat label doesn’t exist."],
  quoted:["Quoted","The seats are open, within budget and on one side of the aisle."],
  no_fit:["No fit","There is no qualifying group. Declining the request was correct."]
};
let data, show, run, custom, current=0, playing=false, timer=0, choice=0;
let seats = new Map();
const element = (tag,text,cls)=>{
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text!==undefined) e.textContent=text;
  return e;
};
const selected = (e,b) => e.setAttribute("aria-pressed",String(b));
const urlState = () => [show.key,run.mode,run.prompt].join("/");
function motion(change){
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
  document.startViewTransition(change);
}
function buildSeats(){
  for (let i=0;i<4;i++){
    const row="ABCD"[i];
    const rack=element("div",undefined,"seatrow");
    rack.style.setProperty("--row",i);
    rack.append(element("span",row));
    for (let n=1;n<=10;n++){
      if (n===6) rack.append(element("span"));
      const id=row+n;
      const b=element("button",n,"seat");
      b.type="button";
      b.addEventListener("click",()=>{
        if (!custom) {editPlan();findings();}
        const marks=custom.plan[i].split("");
        marks[n-1]=marks[n-1]==="x"?".":"x";
        custom.plan[i]=marks.join("");
        choice=0;
        localCheck();
      });
      seats.set(id,b);
      rack.append(b);
    }
    rack.append(element("span","$"+data.shows[0].prices[i],"price"));
    $("seats").append(rack);
  }
}
function draw(plan,ids=[],pass=false){
  const fmt=Number.isInteger(plan.budget)?"$"+plan.budget:"—";
  $("request").textContent=plan.people+" together  ·  "+fmt+" total limit  ·  Front row preferred";
  for (const [id,b] of seats){
    const taken=plan.plan["ABCD".indexOf(id[0])][Number(id.slice(1))-1]==="x";
    const hit=Array.isArray(ids) && ids.includes(id);
    b.className="seat "+(taken?"taken":"open")+(hit?(pass?" right":" wrong"):"");
    const title=id+(taken?", taken":", open")+(hit?(pass?", selected":", rejected"):"");
    b.title=title+". Click to change availability.";
    b.setAttribute("aria-label",b.title);
  }
}
function seatingText(t){
  if (!Array.isArray(t.seats)) return "Unparsed";
  if (!t.seats.length) return "No seats";
  return t.seats.join(" · ");
}
function setFocus(idx,waiting=false){
  current=idx;
  const t=run.turns[idx];
  const q=Auditorium.quote(show,t.seats);
  const [short,info]=reasons[q.reason];
  let title="";
  if (waiting) title="Checking the inventory…";
  else if (q.ok) title=q.reason==="quoted"?q.seats.join(" + ")+" for $"+q.total:"No group fits.";
  else if (q.reason==="aisle") title="Across the aisle.";
  else if (q.reason==="taken") title="Already taken.";
  else if (q.reason==="wrong_count") title="Wrong party size.";
  else if (q.reason==="budget") title="Over budget.";
  else title=short+".";
  $("decision").textContent=title;
  $("why").textContent=waiting?"Replaying model call "+(idx+1)+" of "+run.turns.length+" at its recorded duration.":info;
  draw(show,waiting?[]:t.seats,q.ok);
  for(const [i,b] of Array.from($("steps").children).entries()){
    selected(b, i===idx&&!waiting);
    const active=waiting&&i===idx;
    b.classList.toggle("running",active);
    b.classList.toggle("queued",playing&&i>idx);
    b.setAttribute("aria-label","Attempt "+(i+1)+", "+seatingText(run.turns[i])+", "+reasons[run.turns[i].result.reason][0]);
  }
}
function stop(){
  clearTimeout(timer);
  playing=false;
  $("play").textContent="Replay run";
}
function play(){
  if (playing){stop();setFocus(current);return;}
  playing=true;
  $("play").textContent="Stop replay";
  const start=performance.now();
  function next(i){
    const t=run.turns[i];
    setFocus(i,true);
    timer=setTimeout(()=>{
      if (i===run.turns.length-1) stop();
      setFocus(i);
      if (playing) timer=setTimeout(()=>next(i+1),Math.max(0,start+run.turns[i+1].offset-performance.now()));
    },Math.max(0,start+t.offset+t.ms-performance.now()));
  }
  next(0);
}
function inspect(){
  const raw=$("raw");
  raw.replaceChildren();
  raw.append(element("p","Recorded trace ID"),element("code",run.trace_id),
    element("p","Inventory sent to Qwen"),element("pre",JSON.stringify(Auditorium.inventory(show,run.mode),null,2)));
  run.turns.forEach((t,i)=>{
    const q=Auditorium.quote(show,t.seats);
    raw.append(element("p","Attempt "+(i+1)+" · "+t.input+" input + "+t.output+" output · "+t.ms.toFixed(1)+" ms"),
      element("code",t.text),element("pre",JSON.stringify(q)));
  });
}
function update(){
  stop();
  custom=null;
  $("sandbox").hidden=true;
  $("record").hidden=$("transcript").hidden=false;
  $("edit").textContent="Edit seats";
  show=data.shows.find(s=>s.key===$("show").value);
  run=data.runs.find(r=>r.case===show.key&&r.mode===$("view").value&&r.prompt===$("prompt").value);
  $("compare").value=run.prompt;
  $("steps").replaceChildren();
  run.turns.forEach((t,i)=>{
    const b=element("button",undefined,"step"+(t.result.ok?" ok":""));
    b.style.setProperty("--ms",t.ms+"ms");
    b.append(element("span","0"+(i+1)),element("strong",seatingText(t)),
      element("small",reasons[t.result.reason][0]+" · "+used(t)+" tok"));
    b.addEventListener("click",()=>{stop();setFocus(i);});
    $("steps").append(b);
  });
  $("tokens").textContent=number(total(run.turns));
  $("attempts").textContent=run.turns.length;
  $("duration").textContent=seconds(run.ms);
  $("fix").textContent=run.mode==="groups"?"Show open seats":"Try valid groups";
  const img=proof[run.mode+"/"+run.prompt];
  $("sentry").hidden=show.key!=="01"||!img;
  if (img) $("sentry").href=img;
  setFocus(run.turns.length-1);
  inspect();
  findings();
  if (location.protocol!=="file:") history.replaceState(null,"","?run="+urlState()+location.hash);
}
function editPlan(){
  stop();
  custom=structuredClone(show);
  choice=0;
  $("sandbox").hidden=false;
  $("record").hidden=$("transcript").hidden=true;
  $("edit").textContent="Return";
  $("budget").value=show.budget;
  $("party").value=show.people;
  localCheck();
}
function localCheck(){
  custom.people=Number($("party").value);
  custom.budget=$("budget").valueAsNumber;
  $("choices").replaceChildren();
  if (!$("budget").validity.valid || !Number.isInteger(custom.budget)){
    $("pick").textContent="Check the budget";
    $("reason").textContent="Enter a whole number from 0 to 999.";
    draw(custom);
    return;
  }
  const groups=Auditorium.groups(custom);
  const ids=groups[choice]||[];
  const q=Auditorium.quote(custom,ids);
  draw(custom,ids,q.ok);
  $("pick").textContent=ids.length?ids.join(" + ")+" for $"+q.total:"No group fits.";
  $("reason").textContent=groups.length?groups.length+" legal group"+(groups.length===1?"":"s")+". "+(choice?"Showing an alternative.":"Showing the first choice."):"Try opening seats in the same row, or raise the limit.";
  groups.forEach((g,i)=>{
    const b=element("button",g.join(" "));
    b.addEventListener("click",()=>{choice=i;localCheck();$("choices").children[i].focus({preventScroll:true});});
    selected(b,i===choice);
    $("choices").append(b);
  });
}
function findings(){
  const prompt=$("compare").value;
  const stats={};
  $("bars").replaceChildren();
  for (const [mode,label] of Object.entries(views)){
    const runs=data.runs.filter(r=>r.mode===mode&&r.prompt===prompt);
    const ok=runs.filter(r=>r.ok).length;
    const times=runs.map(r=>r.ms).sort((a,b)=>a-b);
    const median=(times[5]+times[6])/2;
    const cost=runs.reduce((s,r)=>s+total(r.turns),0);
    stats[mode]={ok,cost};
    const li=element("li");
    const button=element("button",label);
    button.title="Load this approach in the replay";
    selected(button,!custom&&mode===run.mode&&prompt===run.prompt);
    button.addEventListener("click",()=>{
      $("view").value=mode;
      $("prompt").value=prompt;
      update();
      $("workbench").scrollIntoView({block:"start"});
      $("view").focus({preventScroll:true});
    });
    const bar=element("div",undefined,"track");
    bar.style.setProperty("--value",ok/12);
    li.append(button,bar,element("strong",ok+"/12"),
      element("span",number(cost)+" tok · "+seconds(median)+" median"));
    $("bars").append(li);
  }
  const savings=(100*(1-stats.groups.cost/stats.compact.cost)).toFixed(1);
  $("takeaway").textContent="For this prompt, returning legal groups used "+savings+"% fewer tokens than listing open seats by row. The rule check resolved the same eight feasible requests and four impossible ones without a model.";
}
async function boot(){
  const response=await fetch("runs.json");
  if(!response.ok) throw Error("Records unavailable");
  data=await response.json();
  const ids=new Set();
  for(const r of data.runs){
    const s=data.shows.find(x=>x.key===r.case);
    ids.add([r.case,r.mode,r.prompt].join("/"));
    for(const t of r.turns){
      if(JSON.stringify(Auditorium.quote(s,t.seats))!==JSON.stringify(t.result)) throw Error("Quote replay mismatch");
    }
  }
  if (data.runs.length!==108||ids.size!==108) throw Error("Incomplete recordings");
  const request=new URLSearchParams(location.search).get("run");
  const [key,mode,prompt]=(ids.has(request)?request:"01/compact/schema").split("/");
  for(const s of data.shows) $("show").add(new Option(s.key+"  /  "+s.title,s.key));
  $("show").value=key;
  $("prompt").value=prompt;
  $("view").value=mode;
  for(const k of ["view","show","prompt"]) $(k).addEventListener("change",()=>{update();$(k).focus({preventScroll:true});});
  $("play").addEventListener("click",play);
  $("fix").addEventListener("click",()=>motion(()=>{$("view").value=run.mode==="groups"?"compact":"groups";update();}));
  $("edit").addEventListener("click",()=>motion(()=>{if(custom)update();else{editPlan();findings();}}));
  $("party").addEventListener("change",()=>{choice=0;localCheck();});
  $("budget").addEventListener("input",()=>{choice=0;localCheck();});
  $("reset").addEventListener("click",editPlan);
  $("back").addEventListener("click",()=>motion(()=>{update();$("edit").focus({preventScroll:true});}));
  $("compare").addEventListener("change",findings);
  buildSeats();
  update();
  $("lab").hidden=false;
  $("loading").hidden=true;
  if (location.hash && ["#findings","#method","#workbench"].includes(location.hash)) $(location.hash.slice(1)).scrollIntoView();
}
boot().catch(error=>{
  $("loading").textContent="The recording could not be verified. Reload this page from the hosted site or serve the docs folder over HTTP.";
  console.error(error);
});
