/* Sissy Me - temporizador local por exercício. Sem rede e sem armazenamento. */
(() => {
  "use strict";
  const state = new WeakMap();
  function pretty(seconds) {
    const value = Math.max(0, Math.ceil(seconds));
    return String(Math.floor(value/60)).padStart(2,"0") + ":" + String(value%60).padStart(2,"0");
  }
  function refresh(box) {
    const item=state.get(box);
    if (!item) return;
    const display=box.querySelector("[data-timer-display]");
    display.textContent=pretty(item.remaining);
    const start=box.querySelector('[data-timer-action="start"]');
    if (start) start.textContent=item.running?"Pausar":(item.remaining<item.duration?"Continuar":"Iniciar");
    box.setAttribute("data-timer-running",String(item.running));
    const progress=box.querySelector("[data-timer-progress]");
    if(progress) progress.value=item.duration>0?Math.max(0,(item.duration-item.remaining)/item.duration*100):0;
  }
  function stop(box,item) {
    if (item.interval !== null) { clearInterval(item.interval); item.interval=null; }
    item.running=false;
    refresh(box);
  }
  function tick(box) {
    const item=state.get(box);if(!item || !item.running)return;
    item.remaining=Math.max(0,item.duration-(Date.now()-item.startedAt)/1000);
    if (item.remaining<=0){
      stop(box,item);item.remaining=0;
      const status=box.querySelector("[data-timer-status]");
      if(status)status.textContent="Tempo concluído! Faça sua pausa quando necessário.";
      refresh(box);return;
    }
    refresh(box);
  }
  document.querySelectorAll("[data-coach-timer]").forEach(box=>{
    const initial=Number(box.getAttribute("data-seconds"))||45;
    const item={duration:initial,remaining:initial,running:false,interval:null,startedAt:0};
    state.set(box,item);refresh(box);
    box.addEventListener("click",event=>{
      const button=event.target.closest("[data-timer-action]");
      if(!button || !box.contains(button))return;
      const action=button.getAttribute("data-timer-action");
      if(action==="start"){
        if(item.running){item.remaining=Math.max(0,item.duration-(Date.now()-item.startedAt)/1000);stop(box,item);}
        else {if(item.remaining<=0)item.remaining=item.duration;item.startedAt=Date.now()-(item.duration-item.remaining)*1000;item.running=true;item.interval=setInterval(()=>tick(box),150);refresh(box);}
      }else if(action==="reset"){
        stop(box,item);item.remaining=item.duration;refresh(box);
      }else if(action==="work" || action==="rest"){
        stop(box,item);item.duration=(action==="rest"?60:45);item.remaining=item.duration;refresh(box);
      }else if(action==="longer" || action==="shorter"){
        stop(box,item);item.duration=Math.max(15,Math.min(300,item.duration+(action==="longer"?15:-15)));item.remaining=item.duration;refresh(box);
      }
      const status=box.querySelector("[data-timer-status]");
      if(status && action!=="start")status.textContent="";
    });
  });
  window.addEventListener("pagehide",()=>{
    document.querySelectorAll("[data-coach-timer]").forEach(box=>{const item=state.get(box);if(item&&item.interval!==null)clearInterval(item.interval);});
  });
})();