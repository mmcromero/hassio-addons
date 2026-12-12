/* Central UI: purposeful feedback, native forms, media and accessible motion. */
(() => {
  'use strict';
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const mobile=matchMedia('(max-width: 760px)');
  const pending=new Map(),held=new Map(),dialogs=new WeakMap();
  const tabs=new Map(),leaveGuards=new Map();
  let submitting=false;
  let reauthPending=false;
  function sessionRequired(){
    if(reauthPending)return;
    reauthPending=true;
    // Do not bypass the existing unsaved-form protection on forced navigation.
    if([...leaveGuards.values()].some(check=>check()) &&
      !window.confirm('Sua sessão expirou. Há alterações não salvas. Entre em outra aba para preservar esta edição, ou confirme para voltar ao login.')){
      reauthPending=false;return;
    }
    // The server validates the return path. Never replay an interrupted POST.
    const target=location.pathname+location.search+location.hash;
    submitting=true;
    location.replace('/panel?'+new URLSearchParams({return_to:target}));
  }
  const nativeFetch=window.fetch.bind(window);
  window.fetch=async(...args)=>{
    const response=await nativeFetch(...args);
    if(response.url && new URL(response.url).origin===location.origin &&
      response.headers.get('X-Central-Session-Required')==='1'){
      sessionRequired();
      throw new Error('Sua sessão expirou. Entre novamente para continuar.');
    }
    return response;
  };
  // A fragment is not sent over HTTP; preserve the Editorial view through login.
  document.addEventListener('DOMContentLoaded',()=>{
    const target=document.querySelector('form[action="/auth/login"] input[name="return_to"]');
    if(target && location.hash && !target.value.includes('#'))target.value+=location.hash;
  },{once:true});
  let feedback,caption,bar,fill,live,hideTimer,sequence=0,paneSequence=0,menuSequence=0;
  const instant=()=>reduced.matches || document.documentElement.dataset.uiInput==='keyboard';
  const make=(tag,cls,text)=>{const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node;};
  function ensureFeedback(){
    if(feedback)return;
    feedback=make('div','ui-feedback');feedback.id='ui-feedback';feedback.dataset.active='false';
    caption=make('p','ui-feedback-label');caption.setAttribute('aria-hidden','true');
    bar=make('div','ui-progress');bar.setAttribute('role','progressbar');bar.setAttribute('aria-label','Andamento da operação');
    fill=make('span','ui-progress-fill');bar.append(fill);feedback.append(caption,bar);
    live=make('div','ui-sr-only');live.id='ui-announcement';live.setAttribute('role','status');live.setAttribute('aria-live','polite');
    document.body.append(feedback,live);
  }
  function announce(text){ensureFeedback();if(live.textContent!==text)live.textContent=text;}
  function start(label){
    ensureFeedback();clearTimeout(hideTimer);const id=++sequence;pending.set(id,label);
    feedback.dataset.active='true';caption.textContent=label;bar.dataset.indeterminate='true';bar.removeAttribute('aria-valuenow');bar.setAttribute('aria-valuetext',label);announce(label);
    return {
      update(text,value){
        if(!pending.has(id))return;pending.set(id,text);caption.textContent=text;
        if(typeof value==='number' && Number.isFinite(value)){
          const amount=Math.max(0,Math.min(100,value));bar.dataset.indeterminate='false';
          bar.setAttribute('aria-valuemin','0');bar.setAttribute('aria-valuemax','100');bar.setAttribute('aria-valuenow',String(Math.round(amount)));
          bar.setAttribute('aria-valuetext',Math.round(amount)+'%');fill.style.transform='scaleX('+(amount/100)+')';
        }else{bar.dataset.indeterminate='true';bar.removeAttribute('aria-valuenow');bar.setAttribute('aria-valuetext',text);}
      },
      end(){
        pending.delete(id);
        if(pending.size){caption.textContent=[...pending.values()].at(-1);return;}
        feedback.dataset.active='false';hideTimer=setTimeout(()=>{if(!pending.size)caption.textContent='';},instant()?0:120);
      }
    };
  }
  function hold(button,label){
    if(!(button instanceof HTMLButtonElement) || held.has(button))return ()=>{};
    const dialog=button.closest('dialog');
    const saved={nodes:[...button.childNodes],disabled:button.disabled,dialog,dialogBusy:dialog?.getAttribute('aria-busy')};held.set(button,saved);
    dialog?.setAttribute('aria-busy','true');
    button.disabled=true;button.classList.add('ui-button-busy');button.setAttribute('aria-busy','true');
    if(label)button.replaceChildren(document.createTextNode(label));
    return ()=>{
      if(!held.has(button))return;held.delete(button);button.replaceChildren(...saved.nodes);
      button.disabled=saved.disabled;button.classList.remove('ui-button-busy');button.removeAttribute('aria-busy');
      if(saved.dialog){if(saved.dialogBusy===null)saved.dialog.removeAttribute('aria-busy');else saved.dialog.setAttribute('aria-busy',saved.dialogBusy);}
    };
  }
  function restore(){
    submitting=false;
    for(const [button,saved] of held){button.replaceChildren(...saved.nodes);button.disabled=saved.disabled;button.classList.remove('ui-button-busy');button.removeAttribute('aria-busy');}
    held.clear();pending.clear();document.body.classList.remove('ui-page-leaving');
    document.querySelectorAll('form[data-ui-pending]').forEach(form=>{delete form.dataset.uiPending;form.removeAttribute('aria-busy');});
    if(feedback)feedback.dataset.active='false';
  }
  async function switchPanel(panels,next){
    const generation=++paneSequence;
    const previous=panels.find(panel=>!panel.classList.contains('hidden') && panel!==next);
    if(!previous || instant()){
      panels.forEach(panel=>{panel.classList.toggle('hidden',panel!==next);panel.classList.remove('ui-pane-exit','ui-pane-enter');});
      next.classList.add('ui-pane-current');return;
    }
    previous.classList.remove('ui-pane-current');previous.classList.add('ui-pane-exit');
    await new Promise(resolve=>setTimeout(resolve,90));if(generation!==paneSequence)return;
    panels.forEach(panel=>{panel.classList.toggle('hidden',panel!==next);panel.classList.remove('ui-pane-exit','ui-pane-current');});
    next.classList.add('ui-pane-enter');
    requestAnimationFrame(()=>{if(generation===paneSequence){next.classList.remove('ui-pane-enter');next.classList.add('ui-pane-current');}});
  }
  function openDialog(dialog){
    const previous=dialogs.get(dialog);if(previous?.timer)clearTimeout(previous.timer);
    dialogs.set(dialog,{trigger:document.activeElement});
    if(!dialog.open)dialog.showModal();
    dialog.dataset.uiDialog=instant()?'open':'enter';
    requestAnimationFrame(()=>{if(dialog.open)dialog.dataset.uiDialog='open';});
  }
  function closeDialog(dialog){
    const saved=dialogs.get(dialog)||{};if(saved.timer)clearTimeout(saved.timer);
    const close=()=>{if(dialog.open)dialog.close();dialog.dataset.uiDialog='closed';
      const target=saved.trigger?.isConnected?saved.trigger:document.querySelector('[data-view][aria-current="page"]');
      if(target instanceof HTMLElement && !target.closest('dialog'))target.focus({preventScroll:true});};
    dialog.dataset.uiDialog='exit';if(instant()){close();return;}
    saved.timer=setTimeout(close,100);dialogs.set(dialog,saved);
  }
  let observer;
  function trackMedia(media,url,container){
    media.dataset.uiMediaState='pending';media.dataset.uiMediaUrl=url;
    if(container)container.classList.add('ui-media-pending');
    if(media instanceof HTMLImageElement){media.loading='lazy';media.decoding='async';}
    else if(media instanceof HTMLVideoElement)media.preload='none';
    const settled=state=>{media.dataset.uiMediaState=state;if(container)container.classList.remove('ui-media-pending');};
    media.addEventListener(media instanceof HTMLVideoElement?'loadeddata':'load',()=>settled('ready'),{once:true});
    media.addEventListener('loadedmetadata',()=>settled('ready'),{once:true});
    media.addEventListener('error',()=>settled('error'),{once:true});
    const load=()=>{if(media.dataset.uiMediaUrl){if(media instanceof HTMLVideoElement)media.preload='metadata';media.src=media.dataset.uiMediaUrl;delete media.dataset.uiMediaUrl;}};
    media._uiLoad=load;
    if('IntersectionObserver' in window){
      if(!observer)observer=new IntersectionObserver(entries=>entries.forEach(entry=>{if(entry.isIntersecting){observer.unobserve(entry.target);entry.target._uiLoad?.();}}),{rootMargin:'160px'});
      observer.observe(media);
    }else load();
    return media;
  }
  function releaseMedia(root){
    root.querySelectorAll('[data-ui-media-state]').forEach(media=>observer?.unobserve(media));
  }
  function ready(){
    delete document.body.dataset.uiLoading;
    const skeleton=document.getElementById('initial-skeleton');if(skeleton)skeleton.hidden=true;
    document.getElementById('principal')?.removeAttribute('aria-busy');
  }
  function initialError(retry){
    document.body.dataset.uiLoading='error';document.getElementById('principal')?.removeAttribute('aria-busy');
    const skeleton=document.getElementById('initial-skeleton');if(!skeleton)return;
    skeleton.hidden=false;skeleton.replaceChildren();
    const panel=make('div','ui-load-error');panel.setAttribute('role','alert');
    panel.append(make('strong','','Não foi possível carregar esta conta.'),make('p','','Seus dados não foram alterados. Tente novamente ou escolha outra conta pelo menu.'));
    const button=make('button','btn primary','Tentar novamente');button.type='button';
    button.addEventListener('click',async()=>{const done=hold(button,'Carregando…');try{await retry();ready();}catch(_){announce('A conta continua indisponível. Tente novamente em instantes.');}finally{done();}});
    panel.append(button);skeleton.append(panel);announce('Não foi possível carregar esta conta.');
  }
  function setMenu(open){
    const nav=document.getElementById('ui-navigation'),button=document.querySelector('.ui-menu-toggle');
    if(!nav || !button)return;
    const generation=++menuSequence,expanded=!mobile.matches || open;
    button.setAttribute('aria-expanded',String(expanded));
    button.setAttribute('aria-label',expanded?'Fechar navegação':'Abrir navegação');
    button.textContent=expanded?'Fechar':'Menu';
    document.body.dataset.uiMenu=expanded?'open':'closed';nav.inert=!expanded;
    if(expanded){
      const wasHidden=nav.hidden;nav.hidden=false;
      nav.dataset.uiNav=wasHidden && !instant()?'enter':'open';
      requestAnimationFrame(()=>{
        if(generation!==menuSequence)return;
        nav.dataset.uiNav='open';
        if(mobile.matches && open)nav.querySelector('a[href],button[data-view]')?.focus({preventScroll:true});
      });
    }else{
      nav.dataset.uiNav='exit';
      if(instant()){nav.hidden=true;return;}
      setTimeout(()=>{if(generation===menuSequence)nav.hidden=true;},100);
    }
  }
  function nativeLabel(form){
    const path=new URL(form.action,location.href).pathname;
    if(path.endsWith('/auth/login'))return 'Entrando…';
    if(path.endsWith('/auth/logout'))return 'Saindo…';
    if(path.endsWith('/accounts'))return 'Adicionando conta…';
    if(path.endsWith('/handoff'))return 'Atualizando conversa…';
    if(path.endsWith('/meta/check'))return 'Verificando acesso Meta…';
    if(path.endsWith('/meta/subscribe'))return 'Solicitando assinatura…';
    return 'Salvando…';
  }
  function initPublicationSettings(){
    const button=document.querySelector('button[data-publication-base]');if(!button)return;
    const status=document.getElementById('publication-status'),time=document.getElementById('publication-checked-at');
    const feedback=document.getElementById('publication-check-feedback');
    const showTime=value=>{
      const stamp=Number(value);time.dataset.checkedAt=String(stamp || '');
      time.textContent=stamp>0 && Number.isFinite(stamp)?'Última consulta: '+new Intl.DateTimeFormat('pt-BR',{
        dateStyle:'short',timeStyle:'medium',timeZone:'America/Sao_Paulo'
      }).format(new Date(stamp*1000))+' (Brasília).':'';
    };
    showTime(time.dataset.checkedAt);
    button.addEventListener('click',async()=>{
      if(button.disabled)return;
      const done=hold(button,'Verificando…'),operation=start('Verificando publicação…');
      feedback.textContent='Consultando o acesso desta conta…';
      const request=async(path,options={})=>{
        const response=await fetch(button.dataset.publicationBase+'api/'+path,{
          credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(35000),...options
        });
        if(response.status===403)throw new Error('A sessão expirou ou a consulta não foi autorizada. Entre novamente e tente outra vez.');
        const raw=await response.text();let result;
        try{if(raw.length<=65536)result=JSON.parse(raw);}catch(_){}
        if(!response.ok || !result || typeof result!=='object' || Array.isArray(result))
          throw new Error('Não foi possível concluir a consulta. Tente novamente em instantes.');
        return result;
      };
      try{
        const tokens=await request('csrf');
        if(typeof tokens.check!=='string' || !/^[a-f0-9]{64}$/.test(tokens.check))throw new Error('A consulta não foi autorizada. Recarregue a página e tente novamente.');
        const result=await request('drafts',{method:'POST',headers:{'Content-Type':'application/json',
          'X-Editorial-Action':'check','X-CSRF-Token':tokens.check},body:'{}'});
        if(typeof result.message!=='string' || typeof result.ready!=='boolean')throw new Error('Não foi possível confirmar o resultado da consulta. Tente novamente em instantes.');
        status.textContent=result.message;showTime(result.checkedAt);
        feedback.textContent=result.ready?'Verificação concluída: acesso de publicação confirmado.':'Verificação concluída: confira o diagnóstico acima.';
        announce(feedback.textContent);
      }catch(error){
        feedback.textContent=error instanceof TypeError || error.name==='TimeoutError' || error.name==='AbortError'
          ?'A consulta foi interrompida. O último diagnóstico foi preservado. Tente novamente em instantes.':error.message;
        announce(feedback.textContent);
      }finally{done();operation.end();}
    });
  }
  function initSenderProfiles(root=document){
    const groups=new Map(), scheduled=new Set(), queue=[];
    let running=false, observer;
    root.querySelectorAll('[data-sender-profile]').forEach(node=>{
      const url=node.dataset.senderProfile;
      if(!groups.has(url))groups.set(url,[]);
      groups.get(url).push(node);
    });
    const schedule=url=>{
      if(scheduled.has(url))return;
      scheduled.add(url);
      groups.get(url).forEach(node=>observer?.unobserve(node));
      queue.push(url);void drain();
    };
    async function drain(){
      if(running)return;
      running=true;
      try{
        while(queue.length){
          const url=queue.shift(), nodes=groups.get(url).filter(node=>node.isConnected);
          if(!nodes.length)continue;
          try{
            const response=await fetch(url,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(18000)});
            if(!response.ok)continue;
            const result=await response.json();
            if(!result || typeof result.name!=='string' || typeof result.username!=='string' ||
              typeof result.has_photo!=='boolean' || result.status!=='confirmed')continue;
            nodes.forEach(node=>{
              if(!node.isConnected)return;
              const name=node.querySelector('[data-sender-name]'), username=node.querySelector('[data-sender-username]');
              if(result.name)name.textContent=result.name;
              else if(result.username)name.textContent='@'+result.username;
              if(result.name && result.username){username.textContent='@'+result.username;username.hidden=false;}
              if(result.has_photo){
                const image=node.querySelector('img');
                image.addEventListener('load',()=>{image.hidden=false;},{once:true});
                image.addEventListener('error',()=>{image.hidden=true;},{once:true});
                image.src=url.replace('view=sender-profile','view=sender-image');
              }
            });
          }catch(_){/* Optional identity: preserve the original ID and message. */}
        }
      }finally{running=false;}
    }
    if('IntersectionObserver' in window){
      observer=new IntersectionObserver(entries=>entries.forEach(entry=>{
        if(entry.isIntersecting)schedule(entry.target.dataset.senderProfile);
      }),{rootMargin:'120px'});
      groups.forEach(nodes=>nodes.forEach(node=>observer.observe(node)));
    }else groups.forEach((_,url)=>schedule(url));
  }
  function initInboxRefresh(){
    const button=document.getElementById('refresh-inbox');if(!button)return;
    const area=document.getElementById('inbox-messages'),feedback=document.getElementById('inbox-feedback');
    button.addEventListener('click',async()=>{
      if(button.disabled)return;
      const done=hold(button,'Buscando na Meta…'),progress=start('Buscando mensagens recentes na Meta…');
      area.setAttribute('aria-busy','true');area.classList.add('ui-skeleton');
      feedback.textContent='Consultando a conta selecionada. Aguarde…';
      let saved=false;
      try{
        const response=await fetch(button.dataset.inboxUrl,{method:'POST',credentials:'same-origin',cache:'no-store',
          signal:AbortSignal.timeout(25000),headers:{'Content-Type':'application/x-www-form-urlencoded','X-Meta-Inbox':'refresh'},
          body:new URLSearchParams({csrf:button.dataset.inboxCsrf})});
        const raw=await response.text();let report;
        try{if(raw.length<=16384)report=JSON.parse(raw);}catch(_){}
        if(response.status===403)throw new Error('A sessão expirou ou a busca não foi autorizada. Entre novamente.');
        if(!response.ok || !report || !['confirmed','error'].includes(report.status))
          throw new Error('Não foi possível concluir a busca na Meta. As mensagens já armazenadas foram preservadas.');
        if(report.status==='error'){
          const reasons={busy:'Já há uma busca manual em andamento. Aguarde a conclusão.',
            configuration_incomplete:'Conecte e verifique esta conta em Configurações Meta antes de buscar mensagens.',
            permission_denied:'A Meta recusou o acesso ao conteúdo das mensagens.',token_invalid:'A Meta recusou o token salvo.',
            unsupported_request:'A Meta não disponibilizou esta consulta de mensagens para este acesso.',
            message_access_disabled:'O acesso externo às mensagens está desativado no Instagram.',
            message_identity_unavailable:'A Meta retornou mensagens sem identificar remetente e destinatário suficientes para importá-las com segurança.',
            transport_error:'Não foi possível concluir a comunicação com a Meta.',
            invalid_response:'A Meta retornou mensagens em formato inesperado.',storage_error:'Não foi possível gravar a busca na caixa de entrada.',
            inbox_conversations_shape:'A Meta não retornou uma lista válida de conversas (inbox_conversations_shape).',
            inbox_conversation_shape:'A Meta retornou uma conversa sem identificação válida (inbox_conversation_shape).',
            inbox_messages_shape:'A Meta não retornou a lista de mensagens esperada dentro de uma conversa (inbox_messages_shape).',
            inbox_message_edge_shape:'A consulta direta à conversa também não retornou uma lista válida de mensagens (inbox_message_edge_shape).',
            inbox_read_budget:'O tempo reservado para esta busca terminou. As conversas restantes não foram consultadas.',
            inbox_message_shape:'A Meta retornou um item de mensagem incompatível (inbox_message_shape).',
            inbox_identity_shape:'O formato de remetente ou destinatário difere do esperado (inbox_identity_shape). Nenhuma identidade foi presumida.',
            inbox_message_id_shape:'O identificador de uma mensagem está ausente ou excede o limite aceito (inbox_message_id_shape).',
            inbox_timestamp_shape:'A data de uma mensagem está ausente, inválida ou à frente do relógio da Central (inbox_timestamp_shape).'};
          const codes=[['HTTP',report.http_status],['código Meta',report.provider_code],['subcódigo',report.provider_subcode]]
            .filter(item=>Number.isInteger(item[1])).map(item=>item[0]+' '+item[1]).join(', ');
          const summary=Number.isInteger(report.conversations) && report.conversations>0 && report.conversations<=5
            ?' Conversas listadas: '+report.conversations+'.'+(Number.isInteger(report.fallback_requests) && report.fallback_requests>=0 && report.fallback_requests<=5?' Consultas diretas: '+report.fallback_requests+'.':''):'';
          throw new Error((reasons[report.reason] || 'A busca não foi concluída.')+(codes?' ('+codes+')':'')+summary);
        }
        const unavailable=report.unavailable_conversations ?? 0;
        if(![report.imported,report.existing,report.scanned,report.skipped].every(n=>Number.isInteger(n)&&n>=0&&n<=50)
          || !Number.isInteger(report.conversations) || report.conversations<0 || report.conversations>5
          || !Number.isInteger(unavailable) || unavailable<0 || unavailable>report.conversations
          || typeof report.limited!=='boolean')throw new Error('Não foi possível confirmar o resumo da busca. Recarregue a caixa.');
        saved=true;
        const page=await fetch(location.pathname,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(12000)});
        if(!page.ok)throw new Error();
        const refreshed=new DOMParser().parseFromString(await page.text(),'text/html').getElementById('inbox-messages');
        if(!refreshed)throw new Error();
        area.replaceChildren(...refreshed.childNodes);
        initSenderProfiles(area);
        if(!instant())area.animate([{opacity:0},{opacity:1}],{duration:160,easing:'ease-out'});
        const time=Number.isInteger(report.checked_at)?' às '+new Intl.DateTimeFormat('pt-BR',{
          timeStyle:'medium',timeZone:'America/Sao_Paulo'}).format(new Date(report.checked_at*1000))+' (Brasília)':'';
        feedback.textContent=(unavailable?'Busca parcial':'Busca concluída')+time+': '+report.imported+' mensagem(ns) adicionada(s), '+report.existing+
          ' já armazenada(s), '+report.skipped+' item(ns) ignorado(s) (saídas, outros destinatários ou sem texto compatível). '+
          'Listadas '+report.conversations+' conversa(s). '+(report.limited?'Há mais itens fora desta amostra. ':'')+
          (unavailable?unavailable+' conversa(s) ficaram indisponíveis para leitura; isso não significa que estejam vazias. ':'')+
          'As mensagens da busca manual ficam fora da fila automática. Isso não confirma entrega de webhook.';
      }catch(error){
        feedback.textContent=saved?'Busca concluída, mas a tela não pôde ser recarregada. Recarregue a página para ver as mensagens armazenadas.':
          ['TimeoutError','AbortError'].includes(error.name) || error instanceof TypeError
            ?'A busca foi interrompida. Recarregue a caixa para conferir o resultado antes de repetir.':error.message;
      }finally{area.removeAttribute('aria-busy');area.classList.remove('ui-skeleton');done();progress.end();announce(feedback.textContent);}
    });
  }
  function initRoutingSettings(){
    const button=document.getElementById('check-routing');if(!button)return;
    const result=document.getElementById('routing-result'),feedback=document.getElementById('routing-feedback');
    const date=stamp=>new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'medium',timeZone:'America/Sao_Paulo'}).format(new Date(stamp*1000))+' (Brasília)';
    button.addEventListener('click',async()=>{
      if(button.disabled)return;
      const done=hold(button,'Consultando…'),progress=start('Consultando controle e atividade…');
      feedback.textContent='Lendo somente metadados de até cinco conversas…';
      try{
        const response=await fetch(button.dataset.routingUrl,{method:'POST',credentials:'same-origin',cache:'no-store',
          signal:AbortSignal.timeout(12000),headers:{'Content-Type':'application/x-www-form-urlencoded','X-Meta-Diagnostic':'routing'},
          body:new URLSearchParams({csrf:button.dataset.routingCsrf})});
        const raw=await response.text();let report;
        try{if(raw.length<=16384)report=JSON.parse(raw);}catch(_){}
        if(response.status===403)throw new Error('A sessão expirou ou a consulta não foi autorizada. Entre novamente.');
        if(!response.ok || !report || !['confirmed','unknown','error'].includes(report.status))
          throw new Error('Não foi possível concluir a consulta. O resultado anterior foi preservado.');
        if(report.status!=='confirmed'){
          const reasons={configuration_incomplete:'A conexão desta conta está incompleta ou não foi confirmada.',
            unsupported_request:'A Meta não disponibilizou estes metadados para este acesso.',
            permission_denied:'A Meta recusou o acesso aos metadados das conversas.',token_invalid:'A Meta recusou o token salvo.',
            message_access_disabled:'O acesso externo às mensagens está desativado no Instagram.',
            transport_error:'Não foi possível concluir a comunicação com a Meta.',invalid_response:'A Meta retornou metadados em formato inesperado.'};
          const codes=[['HTTP',report.http_status],['código Meta',report.provider_code],['subcódigo',report.provider_subcode]]
            .filter(item=>Number.isInteger(item[1])).map(item=>item[0]+' '+item[1]).join(', ');
          throw new Error((reasons[report.reason] || 'A consulta não foi concluída.')+(codes?' ('+codes+')':'')+' O resultado anterior foi preservado.');
        }
        if(![report.sample_count,report.owned,report.other,report.unspecified].every(v=>Number.isInteger(v)&&v>=0&&v<=5)
          || report.sample_count!==report.owned+report.other+report.unspecified || !Number.isInteger(report.checked_at))
          throw new Error('Não foi possível confirmar o resultado. O resultado anterior foi preservado.');
        const lines=['Consulta confirmada: '+date(report.checked_at)+'.','Conversas na amostra: '+report.sample_count+'.'];
        if(report.sample_count){
          lines.push('Sob controle do nosso aplicativo: '+report.owned+'.','Fora do controle do nosso aplicativo: '+report.other+'.',
            'Controle não informado pela Meta: '+report.unspecified+'.');
          lines.push(Number.isInteger(report.latest_activity)?'Atividade mais recente na amostra: '+date(report.latest_activity)+'.':'Atividade recente não informada pela Meta.');
          if(report.unspecified)lines.push('Campo de controle ausente não comprova erro de encaminhamento.');
        }else lines.push('A Meta não retornou conversas nesta amostra. Isso não comprova ausência de conversas no Instagram.');
        lines.push('Esta consulta não comprova entrega de webhook nem muda o aplicativo padrão.');
        result.replaceChildren(...lines.map(line=>make('p','',line)));
        feedback.textContent='Consulta concluída. Estes metadados não ficam salvos ao recarregar a página.';announce(feedback.textContent);
      }catch(error){
        feedback.textContent=['TimeoutError','AbortError'].includes(error.name) || error instanceof TypeError
          ?'A consulta foi interrompida. O resultado anterior foi preservado.':error.message;announce(feedback.textContent);
      }finally{done();progress.end();}
    });
  }
  function initIntegrationSettings(){
    const section=document.querySelector('[data-integration-base]');if(!section)return;
    const find=id=>section.querySelector('#integration-'+id),feedback=find('feedback');
    let busy=false;
    const say=text=>{feedback.textContent=text;announce(text);};
    const multi=()=>find('scope').value!=='legacy';
    const syncScope=()=>{
      find('grants').hidden=find('scope').value!=='selected';
      find('drive-fields').hidden=!multi();
      find('publish-row').hidden=multi();
      if(multi())find('publish').checked=false;
    };
    const hide=()=>{find('token').value='';find('secret').hidden=true;};
    addEventListener('pagehide',hide);
    const api=async(action,data={})=>{
      const request=async(path,options={})=>{
        const response=await fetch(section.dataset.integrationBase+'api/'+path,{
          credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(35000),...options
        });
        let result;const raw=await response.text();
        try{if(raw.length<=65536)result=JSON.parse(raw);}catch(_){}
        if(response.status===403)throw new Error('A sessão expirou ou a operação não foi autorizada. Entre novamente e tente outra vez.');
        if(!response.ok || !result || typeof result!=='object' || Array.isArray(result))
          throw new Error([409,422].includes(response.status) && typeof result?.error==='string'
            ?result.error:'Não foi possível concluir a operação. Confira as conexões antes de repetir.');
        return result;
      };
      const tokens=await request('csrf');
      if(typeof tokens[action]!=='string' || !/^[a-f0-9]{64}$/.test(tokens[action]))throw new Error('A operação não foi autorizada. Recarregue a página.');
      return request('drafts',{method:'POST',headers:{'Content-Type':'application/json',
        'X-Editorial-Action':action,'X-CSRF-Token':tokens[action]},body:JSON.stringify(data)});
    };
    const run=async(button,label,operation)=>{
      if(busy)return;busy=true;
      const done=hold(button,label),progress=start(label);
      const controls=[...section.querySelectorAll('button,input,select')].filter(node=>node!==button);
      const saved=controls.map(node=>node.disabled);controls.forEach(node=>node.disabled=true);
      try{await operation();}catch(error){
        say(error instanceof TypeError || ['AbortError','TimeoutError'].includes(error.name)
          ?'A conexão foi interrompida. Confira as conexões antes de repetir.':error.message);
      }finally{controls.forEach((node,index)=>node.disabled=saved[index]);done();progress.end();busy=false;}
    };
    const list=async()=>{
      const result=await api(multi()?'integration_multi_list':'integration_list');
      if(!Array.isArray(result.connections))throw new Error('Não foi possível carregar as conexões. Tente novamente.');
      const target=find('connections');target.replaceChildren();
      for(const item of result.connections){
        const row=make('div','integration-row');
        const expiry=new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeZone:'America/Sao_Paulo'}).format(new Date(item.expires*1000));
        const status=item.revoked?'Revogada':item.expires*1000<Date.now()?'Expirada':item.canPublish?'Transferência e publicação direta':'Somente transferência';
        row.append(make('span','',item.label+' · '+status+' · validade: '+expiry+(item.scope?' · '+(item.scope==='owner_all'?'Todas as contas atuais e futuras':'Contas selecionadas')+(item.scope==='selected'?' · '+(JSON.parse(item.grants).join(', ')):'')+(item.drive_root?' · Drive configurado':' · Drive não configurado'):'')));
        if(!item.revoked){
          const revoke=make('button','btn quiet','Revogar');revoke.type='button';
          revoke.setAttribute('aria-label','Revogar conexão '+item.label);
          revoke.addEventListener('click',()=>{
            if(busy || !confirm('Revogar a conexão '+item.label+'?'))return;
            run(revoke,'Revogando…',async()=>{await api(item.scope?'integration_multi_revoke':'integration_revoke',{id:item.id});await list();say('Conexão revogada.');});
          });row.append(revoke);
          if(item.scope){
            const edit=make('button','btn quiet','Vincular pasta Drive');edit.type='button';
            edit.addEventListener('click',()=>{
              if(busy)return;
              const root=find('drive').value.trim();
              if(!root){say('Informe o ID da pasta privada da conexão no campo acima.');find('drive').focus();return;}
              run(edit,'Vinculando…',async()=>{await api('integration_multi_drive',{id:item.id,driveRootId:root});await list();say('Pasta Drive vinculada.');});
            });row.append(edit);
            if(item.scope==='selected' && find('scope').value==='selected'){
              const change=make('button','btn quiet','Atualizar contas selecionadas');change.type='button';
              change.addEventListener('click',()=>{
                if(busy)return;
                const grants=[...section.querySelectorAll('input[name="multi-account"]:checked')].map(n=>n.value);
                if(!grants.length){say('Selecione as contas que esta conexão deve acessar.');return;}
                if(!confirm('Substituir as permissões desta conexão pelas contas selecionadas?'))return;
                run(change,'Atualizando…',async()=>{await api('integration_multi_grants',{id:item.id,grants});await list();say('Permissões atualizadas. A chave permanece a mesma.');});
              });row.append(change);
            }
          }
        }
        target.append(row);
      }
      if(!result.connections.length)target.textContent='Nenhuma conexão neste escopo.';
    };
    syncScope();
    find('scope').addEventListener('change',()=>{hide();syncScope();find('connections').replaceChildren();});
    find('list').addEventListener('click',()=>run(find('list'),'Carregando conexões…',async()=>{await list();say('Lista de conexões atualizada.');}));
    find('create').addEventListener('click',()=>{
      if(busy)return;
      const label=find('label').value.trim(),canPublish=find('publish').checked;
      if(!label){say('Informe o nome da ferramenta.');find('label').focus();return;}
      if(!multi() && canPublish && !confirm('Permitir que esta ferramenta publique nesta conta quando você autorizar uma publicação direta?'))return;
      const scope=find('scope').value, grants=[...section.querySelectorAll('input[name="multi-account"]:checked')].map(n=>n.value);
      if(scope==='selected' && !grants.length){say('Selecione pelo menos uma conta.');return;}
      if(scope==='owner_all' && !confirm('Autorizar esta ferramenta a acessar todas as contas atuais e futuras, somente para revisão?'))return;
      run(find('create'),'Criando conexão…',async()=>{
        hide();const result=multi()?await api('integration_multi_create',{label,scope,grants:scope==='selected'?grants:[],driveRootId:find('drive').value.trim()}):await api('integration_create',{label,canPublish});
        if(typeof result.token!=='string' || !(multi()?/^cei2\.[0-9a-f]{32}\.[A-Za-z0-9_-]{43}$/:/^cei1\.[a-z][a-z0-9_-]{1,39}\.[0-9a-f]{32}\.[A-Za-z0-9_-]{43}$/).test(result.token))throw new Error('Não foi possível confirmar a chave. Confira as conexões antes de repetir.');
        find('token').value=result.token;find('secret').hidden=false;
        try{await list();say('Conexão criada. Guarde a chave na configuração privada da ferramenta.');}
        catch(_){say('Conexão criada e chave exibida. Não foi possível atualizar a lista; use Ver conexões.');}
      });
    });
    find('copy').addEventListener('click',()=>run(find('copy'),'Copiando…',async()=>{
      if(!find('token').value)throw new Error('Crie uma conexão para obter a chave.');
      await navigator.clipboard.writeText(find('token').value);say('Chave copiada. Guarde apenas na configuração privada da ferramenta.');
    }));
    find('hide').addEventListener('click',()=>{if(!busy){hide();say('Chave ocultada.');}});
  }
  function navigateAccount(value){
    const target=new URL(value,location.href);if(target.origin!==location.origin)return;
    if(!canLeave())return;
    if(location.pathname.endsWith('/editorial/') && target.pathname.endsWith('/editorial/'))target.hash=location.hash;
    if(location.search==='?view=settings' && target.search==='?view=settings')target.hash=location.hash;
    submitting=true;
    start('Abrindo a conta selecionada…');document.body.classList.add('ui-page-leaving');location.assign(target.href);
  }
  function initAccountPicker(){
    const picker=document.querySelector('.ui-visual-account-picker');if(!picker)return;
    // Native details and links remain usable even without JavaScript.
    document.querySelectorAll('.ui-account-avatar img').forEach(image=>{
      const failed=()=>{image.hidden=true;};
      image.addEventListener('error',failed);
      if(image.complete && !image.naturalWidth)failed();
    });
    picker.querySelectorAll('[data-account-link]').forEach(link=>link.addEventListener('click',event=>{
      if(event.button!==0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)return;
      event.preventDefault();navigateAccount(link.href);
    }));
    picker.addEventListener('keydown',event=>{
      if(event.key==='Escape' && picker.open){event.preventDefault();event.stopPropagation();picker.open=false;picker.querySelector('summary').focus();}
    });
    picker.addEventListener('focusout',()=>setTimeout(()=>{if(!picker.contains(document.activeElement))picker.open=false;},0));
    document.addEventListener('click',event=>{if(!picker.contains(event.target))picker.open=false;});
    window.addEventListener('pageshow',()=>{picker.open=false;});
    picker.hidden=false;document.querySelector('[data-native-account-picker]').hidden=true;
  }
  function canLeave(){
    if(![...leaveGuards.values()].some(check=>check()))return true;
    return window.confirm('Há alterações não salvas. Para salvar, cancele e use Salvar. Sair e descartar as alterações?');
  }
  function initLocalTabs(){
    document.querySelectorAll('[data-ui-tabs]').forEach(group=>{
      const name=group.dataset.uiTabs,buttons=[...group.querySelectorAll('[data-ui-tab]')],panes=[...group.querySelectorAll('[data-ui-pane]')];
      const list=buttons[0]?.parentElement;if(!list)return;
      let selected=group.dataset.tabsDefault || buttons[0].dataset.uiTab;
      const select=(key,{focus=false,write=false}={})=>{
        if(!buttons.some(b=>b.dataset.uiTab===key))return;
        selected=key;group.dataset.tabsReady='true';
        const split=group.hasAttribute('data-tabs-mobile') && !mobile.matches;
        list.setAttribute('role','tablist');
        buttons.forEach(button=>{
          const active=button.dataset.uiTab===key,pane=panes.find(p=>p.dataset.uiPane===button.dataset.uiTab);
          button.setAttribute('role','tab');button.setAttribute('aria-selected',String(active));button.tabIndex=active?0:-1;
          button.setAttribute('aria-controls',pane.id);
          pane.setAttribute('role','tabpanel');pane.setAttribute('aria-labelledby',button.id);
          pane.hidden=!split && !active;pane.inert=!split && !active;
          if(active && focus)button.focus();
          if(active && !instant() && !split)pane.animate([{opacity:0,transform:'translateY(4px)'},{opacity:1,transform:'none'}],{duration:140,easing:'ease-out'});
        });
        group.dataset.selectedTab=key;
        if(write && group.hasAttribute('data-tabs-hash'))history.pushState(null,'','#'+key);
      };
      buttons.forEach((button,index)=>{
        button.addEventListener('click',()=>select(button.dataset.uiTab,{write:true}));
        button.addEventListener('keydown',event=>{
          const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:
            event.key==='ArrowRight'?(index+1)%buttons.length:event.key==='ArrowLeft'?(index+buttons.length-1)%buttons.length:null;
          if(next===null)return;event.preventDefault();select(buttons[next].dataset.uiTab,{focus:true,write:true});
        });
      });
      const fromHash=()=>{const key=location.hash.slice(1);if(group.hasAttribute('data-tabs-hash') && buttons.some(b=>b.dataset.uiTab===key))select(key);};
      tabs.set(name,select);select(selected);fromHash();
      addEventListener('hashchange',fromHash);mobile.addEventListener('change',()=>select(selected));
      group.addEventListener('invalid',event=>{const pane=event.target.closest('[data-ui-pane]');if(pane)select(pane.dataset.uiPane);},true);
    });
  }
  function initAccountViews(){
    const views=[...document.querySelectorAll('[data-account-view]')];if(!views.length)return;
    const show=()=>{
      const key=location.hash==='#add-account' || (!location.hash && document.querySelector('[data-account-error]'))?'add-account':'account-list';
      views.forEach(view=>{view.hidden=view.id!==key;view.inert=view.hidden;});
    };
    show();addEventListener('hashchange',show);
  }
  function init(){
    ensureFeedback();document.documentElement.dataset.uiInput='pointer';
    document.querySelector('[data-account-switch]')?.addEventListener('change',event=>{
      navigateAccount(event.target.value);
    });
    initAccountPicker();
    initLocalTabs();initAccountViews();
    document.querySelectorAll('form[data-ui-dirty]').forEach(form=>{
      const signature=()=>JSON.stringify([...new FormData(form)].filter(([key])=>key!=='csrf'));
      const initial=form.hasAttribute('data-ui-unsaved')?JSON.stringify([['display_name',''],['username','']]):signature();leaveGuards.set(form.id,()=>signature()!==initial);
    });
    addEventListener('beforeunload',event=>{if(!submitting && [...leaveGuards.values()].some(check=>check())){event.preventDefault();event.returnValue='';}});
    const visibility=()=>{document.documentElement.dataset.uiBackground=String(document.hidden);};
    document.addEventListener('visibilitychange',visibility);visibility();
    document.addEventListener('keydown',event=>{
      document.documentElement.dataset.uiInput='keyboard';
      if(mobile.matches && document.body.dataset.uiMenu==='open' && event.key==='Tab'){
        const nav=document.getElementById('ui-navigation');
        const items=nav?[...nav.querySelectorAll('a[href],button[data-view]')].filter(node=>!node.disabled):[];
        const first=items[0],last=items[items.length-1];
        if(event.shiftKey && document.activeElement===first){event.preventDefault();last?.focus({preventScroll:true});}
        else if(!event.shiftKey && document.activeElement===last){event.preventDefault();first?.focus({preventScroll:true});}
      }
      if(event.key==='Escape' && mobile.matches && document.body.dataset.uiMenu==='open'){
        setMenu(false);document.querySelector('.ui-menu-toggle')?.focus({preventScroll:true});
      }
    },true);
    document.addEventListener('pointerdown',()=>{document.documentElement.dataset.uiInput='pointer';},true);
    document.querySelector('.ui-menu-toggle')?.addEventListener('click',()=>setMenu(document.body.dataset.uiMenu!=='open'));
    document.addEventListener('click',event=>{
      if(mobile.matches && document.body.dataset.uiMenu==='open' && !event.target.closest('.ui-sidebar')){
        setMenu(false);document.querySelector('.ui-menu-toggle')?.focus({preventScroll:true});
      }
    });
    document.getElementById('ui-navigation')?.addEventListener('click',event=>{
      if(!mobile.matches)return;
      const destination=event.target.closest('a[href],button[data-view]');
      if(destination){setMenu(false);document.querySelector('.ui-menu-toggle')?.focus({preventScroll:true});}
    });
    mobile.addEventListener('change',()=>setMenu(!mobile.matches));setMenu(!mobile.matches);
    document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('cancel',event=>{
      event.preventDefault();if(dialog.getAttribute('aria-busy')==='true'){announce('Aguarde a conclusão da operação atual.');return;}closeDialog(dialog);
    }));
    document.addEventListener('click',event=>{
      const link=event.target.closest('a[href]');if(!link || event.defaultPrevented || event.button!==0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.target==='_blank' || link.hasAttribute('download'))return;
      const url=new URL(link.href,location.href);if(url.origin!==location.origin)return;
      if(url.pathname===location.pathname && url.search===location.search && url.hash){
        syncNativeNav();return;
      }
      if(!canLeave()){event.preventDefault();return;}submitting=true;
      start('Abrindo '+(link.textContent.trim()||'a página')+'…');document.body.classList.add('ui-page-leaving');
    });
    document.addEventListener('submit',event=>{
      if(event.defaultPrevented || !(event.target instanceof HTMLFormElement))return;
      const form=event.target;
      if(form.dataset.uiPending){event.preventDefault();announce('Aguarde a conclusão da operação atual.');return;}
      submitting=true;form.dataset.uiPending='true';form.setAttribute('aria-busy','true');const label=nativeLabel(form);
      if(!form.closest('#meta-actions'))hold(event.submitter || form.querySelector('button[type="submit"],button'),label);
      start(label);document.body.classList.add('ui-page-leaving');
    });
    addEventListener('pageshow',event=>{if(event.persisted)restore();});
    addEventListener('hashchange',syncNativeNav);syncNativeNav();initPublicationSettings();initSenderProfiles();initInboxRefresh();initRoutingSettings();initIntegrationSettings();
    if(!instant()){
      document.body.classList.add('ui-page-enter');
      requestAnimationFrame(()=>{document.body.classList.remove('ui-page-enter');document.body.classList.add('ui-page-ready');});
    }
  }
  function syncNativeNav(){
    if(location.pathname.endsWith('/editorial/') || location.pathname.endsWith('/editorial'))return;
    // Old bookmarks lead to the separate settings document, preserving account.
    if(location.hash==='#connection' && !location.search){
      const link=document.querySelector('.ui-sidebar a[href$="/panel?view=settings"]');
      if(link)location.replace(link.href);
    }
  }
  window.CentralUI={start,hold,announce,instant,switchPanel,media:trackMedia,releaseMedia,ready,initialError,sessionRequired,
    tabs:{select:(name,key)=>tabs.get(name)?.(key)},dirty:{register:(name,check)=>leaveGuards.set(name,check),confirmLeave:canLeave},
    dialog:{open:openDialog,close:closeDialog},closeMenu:()=>setMenu(false)};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();

(() => {
  function start() {
    const root = document.querySelector('[data-engagement]');
    if (!root) return;
    const endpoint = root.dataset.endpoint;
    const select = root.querySelector('select');
    const button = root.querySelector('[data-engagement-refresh]');
    const status = root.querySelector('[data-engagement-status]');
    const checked = root.querySelector('[data-engagement-check]');
    const grid = root.querySelector('[data-engagement-metrics]');
    const postBox = root.querySelector('[data-engagement-post]');
    const readingsBox = root.querySelector('[data-engagement-readings]');
    const firstHourBox = root.querySelector('[data-engagement-first-hour]');
    const breakdownsBox = root.querySelector('[data-engagement-breakdowns]');
    const demographicsBox = root.querySelector('[data-engagement-demographics]');
    const sourceBox = root.querySelector('[data-engagement-source]');
    const names = {reach:'Alcance',views:'Visualizações',viewers:'Espectadores',likes:'Curtidas',
      comments:'Comentários',shares:'Compartilhamentos',saved:'Salvamentos',reposts:'Republicações',
      follows:'Novos seguidores',profile_visits:'Visitas ao perfil',profile_views:'Visitas ao perfil',
      profile_links_taps:'Toques no link da bio',follower_count:'Seguidores',total_interactions:'Interações',
      accounts_engaged:'Contas engajadas'};
    const memo = new Map();
    const stamp = new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:'America/Sao_Paulo'});
    const number = new Intl.NumberFormat('pt-BR');
    const pct = new Intl.NumberFormat('pt-BR',{minimumFractionDigits:1,maximumFractionDigits:1});
    const countryNames = {BR:'Brasil',ES:'Espanha',DE:'Alemanha',PT:'Portugal',CO:'Colômbia'};
    const genderNames = {F:'Mulheres',M:'Homens',U:'Não informado'};
    let revision = 0, controller, renderedKey, manual = false;
    const missing = 'Credencial de Insights não configurada. Cadastre em Configurações Meta → Ferramentas.';
    function announce(kind, text) {
      status.dataset.state = kind;
      status.textContent = text;
    }
    const line = (tag, value) => {
      const el = document.createElement(tag); el.textContent = value; return el;
    };
    function sectionTitle(text) {
      const h = document.createElement('h2');
      const words = String(text).split(' ');
      const last = words.pop();
      h.textContent = words.length ? words.join(' ') + ' ' : '';
      const accent = document.createElement('span');
      accent.setAttribute('class', 'engagement-title-accent');
      accent.textContent = last;
      h.append(accent);
      return h;
    }
    function fedTag(fedAt) {
      const tag = document.createElement('span');
      tag.setAttribute('class', 'engagement-fed');
      tag.textContent = 'Via Clit' + (typeof fedAt === 'number' ? ' · ' + stamp.format(fedAt*1000) : '');
      return tag;
    }
    // Barra proporcional ao percentual exibido ao lado dela: `total` é a soma
    // dos valores do grupo (ou 100 quando o valor já é um percentual). Nunca
    // o maior valor do grupo. Valor zero não tem barra; valor > 0 tem no
    // mínimo 2% para continuar visível sem distorcer a proporção.
    function trackBar(value, total, fillClass) {
      const track = document.createElement('div');
      track.setAttribute('class', 'engagement-track');
      const fill = document.createElement('div');
      fill.setAttribute('class', 'engagement-fill' + (fillClass ? ' ' + fillClass : ''));
      const width = value > 0 && total > 0 ? Math.max(2, Math.round(value/total*100)) : 0;
      // Set the CSS property directly; CSP blocks assigning a style attribute.
      fill.style.width = width + '%';
      track.append(fill);
      return track;
    }
    function isToday(epochSeconds) {
      if (typeof epochSeconds !== 'number') return false;
      const day = new Intl.DateTimeFormat('pt-BR', {timeZone: 'America/Sao_Paulo'});
      return day.format(epochSeconds*1000) === day.format(Date.now());
    }
    function renderPost(data) {
      const post = data?.post;
      if (!post) { postBox.replaceChildren(); return; }
      const card = document.createElement('article');
      const kind = typeof post.format === 'string' && post.format ?
        post.format[0].toUpperCase() + post.format.slice(1) : 'Publicação';
      const title = document.createElement('h2');
      title.textContent = kind + ' ';
      const accent = document.createElement('span');
      accent.setAttribute('class', 'engagement-title-accent');
      accent.textContent = post.label || '';
      title.append(accent);
      card.append(title);
      if (typeof post.publishedAt === 'number') {
        const meta = line('p', 'Publicado em ' + stamp.format(post.publishedAt*1000));
        meta.setAttribute('class', 'engagement-post-meta');
        card.append(meta);
        if (isToday(post.publishedAt)) {
          const today = document.createElement('span');
          today.setAttribute('class', 'engagement-post-today');
          today.textContent = 'Hoje';
          title.append(today);
        }
      }
      card.append(document.createElement('hr'));
      if (Array.isArray(post.products) && post.products.length) {
        const chips = document.createElement('div');
        chips.setAttribute('class', 'engagement-chips');
        post.products.forEach(p => {
          const chip = document.createElement('span');
          chip.setAttribute('class', 'engagement-chip');
          const num = document.createElement('b');
          num.textContent = p.number;
          chip.append(num);
          const name = document.createElement('span');
          name.textContent = p.name;
          chip.append(name);
          if (p.note) {
            const note = document.createElement('small');
            note.textContent = ' — ' + p.note;
            chip.append(note);
          }
          chips.append(chip);
        });
        card.append(chips);
      }
      const actions = document.createElement('div');
      actions.setAttribute('class', 'engagement-post-actions');
      if (typeof post.permalink === 'string' && post.permalink) {
        const link = document.createElement('a');
        link.href = post.permalink; link.textContent = 'Ver o post no Instagram ↗';
        link.target = '_blank'; link.rel = 'noopener';
        link.setAttribute('class', 'engagement-btn engagement-btn-primary');
        actions.append(link);
      }
      const anchor = document.createElement('a');
      anchor.href = '#primeira-hora'; anchor.textContent = 'Ver a primeira hora ↓';
      anchor.setAttribute('class', 'engagement-btn engagement-btn-ghost');
      actions.append(anchor);
      card.append(actions);
      postBox.replaceChildren(card);
    }
    function renderReadings(data) {
      const readings = Array.isArray(data?.readings) ? data.readings : [];
      if (!readings.some(r => r)) { readingsBox.replaceChildren(); return; }
      const box = document.createElement('section');
      box.append(sectionTitle('Leitura rápida'));
      readings.forEach((r, i) => {
        const card = document.createElement('div');
        card.setAttribute('class', 'engagement-reading');
        const num = document.createElement('span');
        num.setAttribute('class', 'engagement-reading-num');
        num.textContent = String(i + 1);
        card.append(num);
        const body = document.createElement('div');
        if (r && typeof r.title === 'string') {
          const title = document.createElement('b');
          title.textContent = r.title;
          body.append(title);
          body.append(line('p', r.text || ''));
        } else {
          body.append(line('p', 'Ainda sem dados'));
        }
        card.append(body);
        box.append(card);
      });
      readingsBox.replaceChildren(box);
    }
    function renderFirstHour(data) {
      const first = data?.firstHour;
      if (!first) { firstHourBox.replaceChildren(); return; }
      const box = document.createElement('section');
      box.append(sectionTitle('Views na primeira hora'));
      const labels = ['0–15 min', '15–30 min', '30–45 min', '45–60 min'];
      const buckets = Array.isArray(first.buckets) ? first.buckets : [];
      const known = buckets.filter(v => typeof v === 'number');
      const total = known.reduce((a, b) => a + b, 0);
      buckets.forEach((value, i) => {
        const row = document.createElement('div');
        row.setAttribute('class', 'engagement-fh-row');
        const lab = document.createElement('span');
        lab.setAttribute('class', 'engagement-fh-label');
        lab.textContent = labels[i];
        row.append(lab);
        if (typeof value === 'number' && total > 0) {
          row.append(trackBar(value, total, i < 2 ? '' : 'is-olive'));
          const val = document.createElement('span');
          val.setAttribute('class', 'engagement-fh-value');
          val.textContent = number.format(value) + (total > 0 ? ' • ' + pct.format(value/total*100) + '%' : '');
          row.append(val);
        } else {
          const empty = document.createElement('span');
          empty.setAttribute('class', 'engagement-fh-value');
          empty.textContent = 'Ainda sem dados';
          row.append(empty);
          const spacer = document.createElement('span');
          row.append(spacer);
        }
        box.append(row);
      });
      if (first.source === 'clit' && typeof first.fedAt === 'number')
        box.append(fedTag(first.fedAt));
      box.append(line('p', 'Base: views acumuladas do post, com amostras a cada 15 minutos. '
        + 'Um quarto sem amostra aparece como ainda sem dados, não como zero.'));
      firstHourBox.replaceChildren(box);
    }
    function donut(segments, label, total) {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 120 120');
      svg.setAttribute('role', 'img');
      svg.setAttribute('aria-label', label);
      const radius = 52, circ = 2 * Math.PI * radius;
      const track = document.createElementNS(svg.namespaceURI, 'circle');
      track.setAttribute('cx', '60'); track.setAttribute('cy', '60');
      track.setAttribute('r', String(radius)); track.setAttribute('fill', 'none');
      track.setAttribute('stroke', '#2a2a2a'); track.setAttribute('stroke-width', '16');
      svg.append(track);
      if (total <= 0) return svg;
      let offset = 0;
      segments.forEach(s => {
        // Keep unreported categories as an unfilled part of the same total.
        const length = Math.min(s.value / total * circ, circ + offset);
        if (length <= 0) return;
        const circle = document.createElementNS(svg.namespaceURI, 'circle');
        circle.setAttribute('cx', '60'); circle.setAttribute('cy', '60');
        circle.setAttribute('r', String(radius)); circle.setAttribute('fill', 'none');
        circle.setAttribute('stroke', s.color); circle.setAttribute('stroke-width', '16');
        circle.setAttribute('stroke-dasharray', length + ' ' + circ);
        circle.setAttribute('stroke-dashoffset', String(offset));
        circle.setAttribute('transform', 'rotate(-90 60 60)');
        svg.append(circle);
        offset -= length;
      });
      return svg;
    }
    function legend(entries, total, isPercent) {
      const list = document.createElement('ul');
      list.setAttribute('class', 'engagement-legend');
      entries.forEach(([label, value, color]) => {
        const item = document.createElement('li');
        const dot = document.createElement('span');
        dot.setAttribute('class', 'engagement-dot');
        dot.style.backgroundColor = color;
        item.append(dot);
        const text = document.createElement('span');
        const share = isPercent ? value : (total > 0 ? value/total*100 : 0);
        text.textContent = label + ' ';
        const val = document.createElement('b');
        val.textContent = number.format(value) + ' • ' + pct.format(share) + '%';
        text.append(val);
        item.append(text);
        list.append(item);
      });
      return list;
    }
    function renderBreakdowns(data) {
      const followers = data?.followers, source = data?.source;
      if (!followers && !source) { breakdownsBox.replaceChildren(); return; }
      const box = document.createElement('section');
      box.append(sectionTitle('De onde vieram as views'));
      const wrap = document.createElement('div');
      wrap.setAttribute('class', 'engagement-donuts');
      if (followers?.available) {
        const card = document.createElement('div');
        card.setAttribute('class', 'engagement-donut-card');
        card.append(line('h3', 'Seguidores'));
        const total = followers.unit === 'percent' ? 100 : followers.followers + followers.nonFollowers;
        card.append(donut([
          {value: followers.followers, color: '#FFD400'},
          {value: followers.nonFollowers, color: '#3d3d3d'},
        ], 'Seguidores e não-seguidores', total));
        card.append(legend([
          ['Seguidores', followers.followers, '#FFD400'],
          ['Não-seguidores', followers.nonFollowers, '#3d3d3d'],
        ], total, followers.unit === 'percent'));
        if (followers.source === 'clit' && typeof followers.fedAt === 'number')
          card.append(fedTag(followers.fedAt));
        else
          card.append(line('p', 'Base: ' + number.format(total)
            + ' views da conta nos últimos 7 dias. É a quebra da conta, não do post: '
            + 'a API não entrega seguidores × não-seguidores por post.'));
        wrap.append(card);
      } else if (followers?.reason) {
        wrap.append(line('p', followers.reason));
      }
      if (source?.available) {
        const card = document.createElement('div');
        card.setAttribute('class', 'engagement-donut-card');
        card.append(line('h3', 'Origem'));
        const values = source.values || {};
        const names = {feed: 'Feed', stories: 'Stories', profile: 'Perfil', other: 'Outros'};
        const colors = {feed: '#FFD400', stories: '#bfa100', profile: '#8a7a00', other: '#3d3d3d'};
        const order = ['feed', 'stories', 'profile', 'other'];
        const entries = order.filter(k => typeof values[k] === 'number')
          .map(k => [names[k], values[k], colors[k]]);
        const base = source.unit === 'percent' ? 100 : source.base || entries.reduce((a, e) => a + e[1], 0);
        card.append(donut(entries.map(e => ({value: e[1], color: e[2]})), 'Origem das views', base));
        card.append(legend(entries, base, source.unit === 'percent'));
        if (source.source === 'clit' && typeof source.fedAt === 'number')
          card.append(fedTag(source.fedAt));
        wrap.append(card);
      } else if (source?.reason) {
        wrap.append(line('p', source.reason));
      }
      box.append(wrap);
      breakdownsBox.replaceChildren(box);
    }
    function renderDemographics(data) {
      const demo = data?.demographics;
      if (!demo) { demographicsBox.replaceChildren(); return; }
      const box = document.createElement('section');
      box.append(sectionTitle('Quem viu'));
      if (!demo.available) {
        box.append(line('p', demo.reason || 'Ainda sem dados'));
        demographicsBox.replaceChildren(box);
        return;
      }
      const isPct = demo.unit === 'percent';
      const age = demo.age || {}, gender = demo.gender || {}, country = demo.country || {};
      const ageTotal = Object.values(age).reduce((a, b) => a + b, 0);
      const ageRows = Object.entries(age).sort((a, b) => b[1] - a[1]);
      ageRows.forEach(([bucket, value], rank) => {
        const row = document.createElement('div');
        row.setAttribute('class', 'engagement-age-row');
        const lab = document.createElement('span');
        lab.setAttribute('class', 'engagement-row-label');
        lab.textContent = bucket + ' anos';
        row.append(lab);
        const fillClass = rank === 0 ? '' : (bucket === '18-24' ? 'is-white' : 'is-olive');
        row.append(trackBar(value, isPct ? 100 : ageTotal, fillClass));
        const val = document.createElement('span');
        val.setAttribute('class', 'engagement-row-value');
        val.textContent = isPct ? pct.format(value) + '%' :
          number.format(value) + (ageTotal > 0 ? ' • ' + pct.format(value/ageTotal*100) + '%' : '');
        row.append(val);
        box.append(row);
      });
      const genderTotal = Object.values(gender).reduce((a, b) => a + b, 0);
      if (genderTotal > 0) {
        const ordered = Object.entries(gender).sort((a, b) => b[1] - a[1]);
        const split = document.createElement('div');
        split.setAttribute('class', 'engagement-gender');
        ordered.forEach(([bucket, value], i) => {
          const part = document.createElement('span');
          const share = isPct ? value : value/genderTotal*100;
          part.style.width = share + '%';
          part.style.backgroundColor = i === 0 ? '#FFD400' : '#3d3d3d';
          split.append(part);
        });
        box.append(split);
        const labels = document.createElement('div');
        labels.setAttribute('class', 'engagement-gender-labels');
        ordered.forEach(([bucket, value]) => {
          const lab = document.createElement('span');
          const share = isPct ? value : value/genderTotal*100;
          lab.textContent = (genderNames[bucket] || bucket) + ' ' + pct.format(share) + '%';
          labels.append(lab);
        });
        box.append(labels);
      }
      const countryTotal = Object.values(country).reduce((a, b) => a + b, 0);
      Object.entries(country).sort((a, b) => b[1] - a[1]).forEach(([code, value], rank) => {
        const row = document.createElement('div');
        row.setAttribute('class', 'engagement-country-row');
        const lab = document.createElement('span');
        lab.setAttribute('class', 'engagement-row-label');
        lab.textContent = countryNames[code] || code;
        row.append(lab);
        row.append(trackBar(value, isPct ? 100 : countryTotal, rank === 0 ? '' : 'is-olive'));
        const val = document.createElement('span');
        val.setAttribute('class', 'engagement-row-value');
        val.textContent = isPct ? pct.format(value) + '%' :
          number.format(value) + (countryTotal > 0 ? ' • ' + pct.format(value/countryTotal*100) + '%' : '');
        row.append(val);
        box.append(row);
      });
      if (demo.source === 'clit' && typeof demo.fedAt === 'number')
        box.append(fedTag(demo.fedAt));
      else
        box.append(line('p', 'Público engajado da conta, este mês — a API não entrega idade, '
          + 'gênero e país de quem viu um post específico.'));
      demographicsBox.replaceChildren(box);
    }
    function metricSeries(metric) {
      return Array.isArray(metric?.series) ? metric.series.filter(
        x => Array.isArray(x) && x.length === 2 && x.every(Number.isFinite)) : [];
    }
    function kpiCard(label, metric) {
      const card = document.createElement('article');
      card.setAttribute('class', 'engagement-kpi');
      card.append(line('h3', label));
      const series = metricSeries(metric);
      if (!series.length) {
        const empty = line('span', 'Ainda sem dados');
        empty.setAttribute('class', 'engagement-empty');
        card.append(empty);
        if (typeof metric?.note === 'string') card.append(line('p', metric.note));
        return card;
      }
      const last = series.at(-1);
      const value = line('strong', number.format(last[1]));
      if (last[1] === 0) value.setAttribute('class', 'is-zero');
      card.append(value);
      if (metric?.source === 'clit' && typeof metric?.fedAt === 'number')
        card.append(fedTag(metric.fedAt));
      else if (typeof metric?.note === 'string') card.append(line('p', metric.note));
      return card;
    }
    function kpiTotalCard(totals) {
      const card = document.createElement('article');
      card.setAttribute('class', 'engagement-kpi');
      card.append(line('h3', 'Interações'));
      if (typeof totals?.totalInteractions === 'number') {
        const value = line('strong', number.format(totals.totalInteractions));
        if (totals.totalInteractions === 0) value.setAttribute('class', 'is-zero');
        card.append(value);
      } else {
        const empty = line('span', 'Ainda sem dados');
        empty.setAttribute('class', 'engagement-empty');
        card.append(empty);
      }
      card.append(line('p', 'Soma de curtidas, comentários, compartilhamentos, salvamentos e reposts.'));
      return card;
    }
    function detailCard(label, metric) {
      const card = document.createElement('article');
      card.setAttribute('class', 'engagement-detail');
      card.append(line('h3', label));
      const series = metricSeries(metric);
      if (!series.length) {
        const empty = line('span', 'Ainda sem dados');
        empty.setAttribute('class', 'engagement-empty');
        card.append(empty);
        if (typeof metric?.note === 'string') card.append(line('p', metric.note));
        return card;
      }
      const last = series.at(-1);
      const value = line('strong', number.format(last[1]));
      if (last[1] === 0) value.setAttribute('class', 'is-zero');
      card.append(value);
      if (metric?.source === 'clit' && typeof metric?.fedAt === 'number')
        card.append(fedTag(metric.fedAt));
      else if (typeof metric?.note === 'string') card.append(line('p', metric.note));
      return card;
    }
    const dayFmt = new Intl.DateTimeFormat('pt-BR',{day:'2-digit',month:'2-digit',year:'numeric',timeZone:'America/Sao_Paulo'});
    const formatNames = {feed:'Feed',carousel:'Carrossel',reel:'Reels',story:'Stories'};
    function accountTitle(text) {
      const h = sectionTitle(text);
      h.setAttribute('style', 'font-size:30px;');
      return h;
    }
    function accountSection(title, note) {
      const article = document.createElement('article');
      article.append(accountTitle(title));
      if (typeof note === 'string' && note) article.append(line('p', note));
      return article;
    }
    function deltaPill(delta) {
      if (typeof delta !== 'number' || !Number.isFinite(delta)) return null;
      const pill = document.createElement('span');
      const down = delta < 0, flat = delta === 0;
      pill.setAttribute('style', 'display:inline-block;font-weight:700;font-size:.82rem;'
        + 'padding:1px 8px;border-radius:999px;margin-top:8px;'
        + (down ? 'color:#ffb3ac;background:rgba(255,107,94,.14);border:1px solid rgba(255,107,94,.4);'
        : flat ? 'color:#d8d8d8;background:rgba(255,255,255,.06);border:1px solid #2b2b2b;'
        : 'color:#7ce8ab;background:rgba(61,220,132,.15);border:1px solid rgba(61,220,132,.45);'));
      pill.textContent = (down ? '▼ ' : flat ? '' : '▲ ')
        + pct.format(Math.abs(delta)) + '% vs. período anterior';
      return pill;
    }
    function splitBarRow(label, valueText, barValue, barTotal, fillClass) {
      const row = document.createElement('div');
      row.setAttribute('class', 'engagement-age-row');
      row.style.gridTemplateColumns = '110px minmax(0,1fr) auto';
      const lab = document.createElement('span');
      lab.setAttribute('class', 'engagement-row-label');
      lab.textContent = label;
      row.append(lab);
      row.append(trackBar(barValue, barTotal, fillClass));
      const val = document.createElement('span');
      val.setAttribute('class', 'engagement-row-value');
      val.textContent = valueText;
      row.append(val);
      return row;
    }
    function splitPanel(title, split) {
      const card = document.createElement('div');
      card.setAttribute('class', 'engagement-donut-card');
      card.append(line('h3', title));
      if (!split || !split.available) {
        card.append(line('p', (split && split.reason) || 'Ainda sem dados'));
        return card;
      }
      const rows = Array.isArray(split.rows) ? split.rows : [];
      // A barra tem de ter a largura do percentual exibido: o denominador
      // é o total do grupo (split.base), nunca o maior valor. O valor da
      // barra já é o share em %, por isso o denominador é 100.
      const total = (typeof split.base === 'number' && split.base > 0) ? split.base
        : rows.reduce((a, r) => a + (typeof r.value === 'number' ? r.value : 0), 0);
      rows.forEach((row, i) => {
        const text = number.format(row.value)
          + (typeof row.share === 'number' ? ' • ' + pct.format(row.share) + '%' : '');
        const share = typeof row.share === 'number' ? row.share
          : (total > 0 && typeof row.value === 'number' ? row.value / total * 100 : 0);
        card.append(splitBarRow(row.label, text, share, 100, i === 0 ? '' : 'is-olive'));
      });
      if (typeof split.note === 'string' && split.note) card.append(line('p', split.note));
      else if (typeof split.base === 'number')
        card.append(line('p', 'Base: ' + number.format(split.base)
          + ' views da conta nos últimos 7 dias.'));
      return card;
    }
    function renderAccount(data) {
      const out = [];
      const header = data?.header || {};
      const head = document.createElement('article');
      const handle = document.createElement('h2');
      handle.setAttribute('style', "font-family:'Barlow Condensed','Arial Narrow',sans-serif;font-size:2rem;font-weight:700;line-height:1;text-transform:none;margin:0 0 4px;");
      if (typeof header.handle === 'string' && header.handle) {
        const at = document.createElement('span');
        at.setAttribute('class', 'engagement-title-accent');
        at.textContent = '@';
        handle.append(at);
        const name = document.createElement('span');
        name.textContent = header.handle.slice(1);
        handle.append(name);
      } else {
        handle.textContent = 'Conta inteira';
      }
      head.append(handle);
      if (typeof header.title === 'string' && header.title)
        head.append(line('p', header.title));
      if (typeof header.phrase === 'string' && header.phrase) {
        const phrase = line('p', header.phrase);
        phrase.setAttribute('style', "font-family:'Barlow Condensed','Arial Narrow',sans-serif;font-size:clamp(1.25rem,4.6vw,1.9rem);font-weight:700;line-height:1.15;letter-spacing:.03em;color:#FFD400;text-transform:uppercase;");
        head.append(phrase);
      }
      if (typeof header.bio === 'string' && header.bio)
        head.append(line('p', header.bio));
      const chips = document.createElement('div');
      chips.setAttribute('class', 'engagement-chips');
      function headerChip(label, value) {
        const chip = document.createElement('span');
        chip.setAttribute('class', 'engagement-chip');
        chip.textContent = label + ' ';
        const val = document.createElement('b');
        val.textContent = value;
        chip.append(val);
        chips.append(chip);
      }
      if (typeof header.accountType === 'string' && header.accountType)
        headerChip('Conta', header.accountType);
      headerChip('Seguindo', typeof header.following === 'number' ? number.format(header.following) : 'Indisponível');
      headerChip('Publicações', typeof header.posts === 'number' ? number.format(header.posts) : 'Indisponível');
      headerChip('Seguidores ativos', typeof header.followers === 'number' ? number.format(header.followers) : 'Indisponível');
      if (typeof header.website === 'string' && header.website) {
        const chip = document.createElement('span');
        chip.setAttribute('class', 'engagement-chip');
        const link = document.createElement('a');
        link.href = header.website;
        link.textContent = header.website.replace(/^https?:\/\//, '');
        link.target = '_blank'; link.rel = 'noopener';
        link.setAttribute('style', 'color:#FFD400;text-decoration:none;font-weight:600;');
        chip.append(link);
        chips.append(chip);
      }
      head.append(chips);
      out.push(head);

      const kpiSection = document.createElement('div');
      kpiSection.append(accountTitle('Números de destaque'));
      kpiSection.append(line('p', 'Últimos 28 dias, salvo indicação contrária'));
      const kpis = document.createElement('div');
      kpis.setAttribute('class', 'engagement-kpis');
      (Array.isArray(data?.kpis) ? data.kpis : []).forEach(kpi => {
        const card = document.createElement('article');
        card.setAttribute('class', 'engagement-kpi');
        card.append(line('h3', kpi.label + (typeof kpi.windowDays === 'number' ? ' · ' + kpi.windowDays + ' dias' : '')));
        if (typeof kpi.value === 'number') {
          const value = line('strong', number.format(kpi.value));
          value.setAttribute('style', 'display:block;font-size:46px;' + (kpi.value < 0 ? 'color:#ff6b5e;' : ''));
          if (kpi.value === 0) value.setAttribute('class', 'is-zero');
          card.append(value);
          const pill = deltaPill(kpi.delta);
          if (pill) card.append(pill);
          else card.append(line('p', 'Ainda sem dados do período anterior.'));
        } else {
          const empty = line('span', kpi.state === 'unavailable' ? 'Indisponível' : 'Ainda sem dados');
          empty.setAttribute('class', 'engagement-empty');
          card.append(empty);
        }
        if (typeof kpi.note === 'string' && kpi.note) card.append(line('p', kpi.note));
        kpis.append(card);
      });
      kpiSection.append(kpis);
      out.push(kpiSection);

      const cmp = accountSection('Comparação com o período anterior');
      const comparison = data?.comparison || {};
      const table = document.createElement('div');
      table.setAttribute('style', 'background:#161616;border:1px solid #2b2b2b;border-radius:10px;overflow:hidden;');
      const headRow = document.createElement('div');
      headRow.setAttribute('style', 'display:grid;grid-template-columns:1fr auto auto;gap:10px;align-items:center;padding:10px 16px;background:#1c1c1c;color:#a8a8a8;font-size:.78rem;font-weight:700;text-transform:uppercase;letter-spacing:.07em;');
      headRow.append(line('span', 'Métrica'));
      const headCur = line('span', 'Atual');
      headCur.setAttribute('style', 'text-align:right;');
      headRow.append(headCur);
      const headPrev = line('span', 'Anterior');
      headPrev.setAttribute('style', 'text-align:right;');
      headRow.append(headPrev);
      table.append(headRow);
      function cmpRow(label, current, previous, small) {
        const row = document.createElement('div');
        row.setAttribute('style', 'display:grid;grid-template-columns:1fr auto auto;gap:10px;align-items:center;padding:13px 16px;border-top:1px solid #2b2b2b;');
        const name = document.createElement('span');
        name.setAttribute('style', 'font-weight:600;');
        name.textContent = label;
        if (typeof small === 'string' && small) {
          const sub = document.createElement('small');
          sub.setAttribute('style', 'display:block;color:#a8a8a8;font-weight:400;font-size:.82rem;');
          sub.textContent = small;
          name.append(sub);
        }
        row.append(name);
        let curStyle = 'font-variant-numeric:tabular-nums;font-weight:700;text-align:right;min-width:64px;';
        const cur = document.createElement('span');
        if (typeof current === 'number') cur.textContent = number.format(current);
        else { cur.textContent = 'Indisponível'; curStyle += 'color:#FFD400;'; }
        cur.setAttribute('style', curStyle);
        row.append(cur);
        const prev = document.createElement('span');
        prev.setAttribute('style', 'font-variant-numeric:tabular-nums;color:#a8a8a8;font-weight:500;text-align:right;min-width:64px;');
        prev.textContent = typeof previous === 'number' ? number.format(previous) : '—';
        row.append(prev);
        table.append(row);
      }
      (Array.isArray(comparison.rows) ? comparison.rows : []).forEach(row => {
        cmpRow(row.label + (row.windowDays === 7 ? ' · 7 dias' : ''),
          row.current, row.previous);
      });
      const rate = comparison.engagementRate || {};
      cmpRow('Taxa de engajamento da conta', rate.current, rate.previous,
        typeof rate.current === 'number' ? rate.note : 'O Instagram não retornou esse dado');
      cmp.append(table);
      if (typeof comparison.context === 'string' && comparison.context) {
        const note = document.createElement('div');
        note.setAttribute('style', 'margin-top:12px;background:rgba(255,212,0,.07);border:1px solid rgba(255,212,0,.35);border-radius:10px;padding:14px 16px;color:#f2e9c8;font-size:.95rem;');
        note.textContent = 'Contexto: ' + comparison.context;
        cmp.append(note);
      }
      const splits = data?.splits || {};
      const twoCol = document.createElement('div');
      twoCol.setAttribute('class', 'engagement-donuts');
      twoCol.setAttribute('style', 'margin-top:22px;');
      twoCol.append(splitPanel('Views por tipo de seguidor', splits.followerType));
      twoCol.append(splitPanel('Interações por tipo de conteúdo', splits.interactionsByContent));
      cmp.append(twoCol);
      const wide = splitPanel('Views por tipo de conteúdo', splits.viewsByContent);
      wide.setAttribute('style', 'margin-top:22px;');
      cmp.append(wide);
      out.push(cmp);

      const topSection = accountSection('Top conteúdo por Views', 'Últimos 28 dias');
      const top = data?.topContent || {};
      if (!top.available) {
        topSection.append(line('p', top.reason || 'Ainda sem dados'));
      } else {
        const rows = Array.isArray(top.rows) ? top.rows : [];
        // A barra tem de ter a largura do percentual exibido: o denominador
        // é a soma das views das linhas, nunca a maior. O % de cada linha
        // vai no texto, para a barra ser igual ao % exibido.
        const sumViews = rows.reduce((a, r) => a + (typeof r.views === 'number' ? r.views : 0), 0);
        rows.forEach((row, i) => {
          const item = document.createElement('div');
          item.setAttribute('style', 'background:#161616;border:1px solid #2b2b2b;border-radius:10px;padding:14px 16px;margin:10px 0;');
          const headRow = document.createElement('div');
          headRow.setAttribute('style', 'display:flex;align-items:baseline;gap:12px;');
          const num = document.createElement('span');
          num.setAttribute('style', "font-family:'Barlow Condensed','Arial Narrow',sans-serif;font-size:1.5rem;font-weight:700;color:#FFD400;min-width:26px;");
          num.textContent = String(i + 1);
          headRow.append(num);
          const name = document.createElement('span');
          name.setAttribute('style', 'font-weight:600;flex:1;');
          name.textContent = row.label || '';
          const small = document.createElement('small');
          small.setAttribute('style', 'display:block;color:#a8a8a8;font-weight:400;font-size:.85rem;');
          const bits = [];
          if (typeof row.publishedAt === 'number') bits.push(dayFmt.format(row.publishedAt * 1000));
          if (typeof row.format === 'string' && row.format) bits.push(formatNames[row.format] || row.format);
          small.textContent = bits.join(' · ');
          name.append(small);
          headRow.append(name);
          const views = document.createElement('span');
          views.setAttribute('style', "font-family:'Barlow Condensed','Arial Narrow',sans-serif;font-size:1.4rem;font-weight:700;font-variant-numeric:tabular-nums;");
          views.textContent = number.format(row.views);
          const viewsSmall = document.createElement('small');
          viewsSmall.setAttribute('style', 'font-size:.8rem;color:#a8a8a8;font-family:Barlow,sans-serif;font-weight:500;');
          viewsSmall.textContent = ' views';
          views.append(viewsSmall);
          const shareSmall = document.createElement('small');
          shareSmall.setAttribute('style', 'font-size:.8rem;color:#a8a8a8;font-family:Barlow,sans-serif;font-weight:500;');
          shareSmall.textContent = ' • ' + pct.format(sumViews > 0 ? row.views / sumViews * 100 : 0) + '% do top 5';
          views.append(shareSmall);
          headRow.append(views);
          item.append(headRow);
          const track = trackBar(row.views, sumViews, '');
          track.style.height = '8px';
          track.style.marginTop = '10px';
          item.append(track);
          topSection.append(item);
        });
        if (typeof top.note === 'string' && top.note) topSection.append(line('p', top.note));
      }
      out.push(topSection);

      const bestSection = accountSection('Melhores posts do feed', 'Por Views · vitalício');
      const best = data?.bestPosts || {};
      if (!best.available) {
        bestSection.append(line('p', best.reason || 'Ainda sem dados'));
      } else {
        const wrap = document.createElement('div');
        wrap.setAttribute('class', 'engagement-donuts');
        (Array.isArray(best.rows) ? best.rows : []).forEach(row => {
          const card = document.createElement('div');
          card.setAttribute('class', 'engagement-donut-card');
          const type = line('p', formatNames[row.format] || 'Post');
          type.setAttribute('style', 'color:#FFD400;font-size:.78rem;font-weight:700;text-transform:uppercase;letter-spacing:.08em;');
          card.append(type);
          const title = line('h3', row.label || '');
          title.setAttribute('style', "font-family:'Barlow Condensed','Arial Narrow',sans-serif;font-size:1.45rem;font-weight:700;line-height:1.1;color:#fff;text-transform:none;letter-spacing:0;");
          card.append(title);
          if (typeof row.publishedAt === 'number')
            card.append(line('p', dayFmt.format(row.publishedAt * 1000)));
          const views = document.createElement('span');
          views.setAttribute('style', "font-family:'Barlow Condensed','Arial Narrow',sans-serif;font-size:2rem;font-weight:700;color:#FFD400;line-height:1;font-variant-numeric:tabular-nums;");
          views.textContent = number.format(row.views);
          const viewsSmall = document.createElement('small');
          viewsSmall.setAttribute('style', 'font-size:.85rem;color:#a8a8a8;font-family:Barlow,sans-serif;font-weight:500;');
          viewsSmall.textContent = ' views';
          views.append(viewsSmall);
          card.append(views);
          const stats = document.createElement('ul');
          stats.setAttribute('class', 'engagement-legend');
          function statRow(label, value) {
            if (typeof value !== 'number') return;
            const li = document.createElement('li');
            const lab = document.createElement('span');
            lab.setAttribute('style', 'flex:1;');
            lab.textContent = label;
            li.append(lab);
            const val = document.createElement('b');
            val.textContent = number.format(value);
            li.append(val);
            stats.append(li);
          }
          statRow('Interações', row.interactions);
          statRow('Curtidas', row.likes);
          statRow('Comentários', row.comments);
          statRow('Compartilhamentos', row.shares);
          statRow('Salvamentos', row.saved);
          statRow('Reposts', row.reposts);
          statRow('Visitas ao perfil', row.profileVisits);
          statRow('Toques no link da bio', row.profileLinksTaps);
          card.append(stats);
          if (typeof row.permalink === 'string' && row.permalink) {
            const actions = document.createElement('div');
            actions.setAttribute('class', 'engagement-post-actions');
            const link = document.createElement('a');
            link.href = row.permalink;
            link.textContent = 'Ver no Instagram ↗';
            link.target = '_blank'; link.rel = 'noopener';
            link.setAttribute('class', 'engagement-btn engagement-btn-primary');
            actions.append(link);
            card.append(actions);
          }
          wrap.append(card);
        });
        bestSection.append(wrap);
        if (typeof best.note === 'string' && best.note) bestSection.append(line('p', best.note));
      }
      out.push(bestSection);

      const timeSection = accountSection('Melhor horário para postar', 'Seguidores online em média · America/Sao_Paulo');
      const bestTime = data?.bestTime || {};
      if (!bestTime.available) {
        const empty = line('span', 'Indisponível');
        empty.setAttribute('class', 'engagement-empty');
        timeSection.append(empty);
        timeSection.append(line('p', bestTime.reason || 'O Instagram não retornou esse dado'));
      }
      out.push(timeSection);

      const audSection = accountSection('Público');
      const audience = data?.audience || {};
      if (!audience.available) {
        audSection.append(line('p', audience.reason || 'Ainda sem dados'));
      } else {
        const wrap = document.createElement('div');
        wrap.setAttribute('class', 'engagement-donuts');
        const ageCard = document.createElement('div');
        ageCard.setAttribute('class', 'engagement-donut-card');
        ageCard.append(line('h3', 'Idade'));
        const ageEntries = Object.entries(audience.age || {}).sort((a, b) => b[1] - a[1]);
        const ageTotal = ageEntries.reduce((a, e) => a + e[1], 0);
        ageEntries.forEach(([bucket, value], i) => {
          const share = ageTotal > 0 ? value / ageTotal * 100 : 0;
          // O valor da barra já é o share em %: o denominador é 100.
          ageCard.append(splitBarRow(bucket + ' anos', pct.format(share) + '%', share, 100, i === 0 ? '' : 'is-olive'));
        });
        wrap.append(ageCard);
        const right = document.createElement('div');
        const genderCard = document.createElement('div');
        genderCard.setAttribute('class', 'engagement-donut-card');
        genderCard.append(line('h3', 'Gênero'));
        const genderEntries = Object.entries(audience.gender || {}).sort((a, b) => b[1] - a[1]);
        const genderTotal = genderEntries.reduce((a, e) => a + e[1], 0);
        if (genderTotal > 0) {
          const split = document.createElement('div');
          split.setAttribute('class', 'engagement-gender');
          genderEntries.forEach(([bucket, value], i) => {
            const part = document.createElement('span');
            const share = value / genderTotal * 100;
            part.style.width = share + '%';
            part.style.backgroundColor = i === 0 ? '#FFD400' : '#3d3d3d';
            split.append(part);
          });
          genderCard.append(split);
          const labels = document.createElement('div');
          labels.setAttribute('class', 'engagement-gender-labels');
          genderEntries.forEach(([bucket, value]) => {
            const lab = document.createElement('span');
            lab.textContent = (genderNames[bucket] || bucket) + ' ' + pct.format(value / genderTotal * 100) + '%';
            labels.append(lab);
          });
          genderCard.append(labels);
        }
        right.append(genderCard);
        const whereCard = document.createElement('div');
        whereCard.setAttribute('class', 'engagement-donut-card');
        whereCard.setAttribute('style', 'margin-top:22px;');
        whereCard.append(line('h3', 'Onde estão'));
        const cityEntries = Object.entries(audience.city || {}).sort((a, b) => b[1] - a[1]).slice(0, 5);
        const cityTotal = Object.values(audience.city || {}).reduce((a, b) => a + b, 0);
        cityEntries.forEach(([city, value], i) => {
          const share = cityTotal > 0 ? value / cityTotal * 100 : 0;
          // O valor da barra já é o share em %: o denominador é 100.
          whereCard.append(splitBarRow(city, pct.format(share) + '%', share, 100, i === 0 ? '' : 'is-olive'));
        });
        const countryChips = document.createElement('div');
        countryChips.setAttribute('class', 'engagement-chips');
        const countryEntries = Object.entries(audience.country || {}).sort((a, b) => b[1] - a[1]);
        const countryTotal = countryEntries.reduce((a, e) => a + e[1], 0);
        countryEntries.slice(0, 3).forEach(([code, value]) => {
          const chip = document.createElement('span');
          chip.setAttribute('class', 'engagement-chip');
          chip.textContent = (countryNames[code] || code) + ' ';
          const val = document.createElement('b');
          val.textContent = pct.format(countryTotal > 0 ? value / countryTotal * 100 : 0) + '%';
          chip.append(val);
          countryChips.append(chip);
        });
        whereCard.append(countryChips);
        right.append(whereCard);
        wrap.append(right);
        audSection.append(wrap);
        audSection.append(line('p', 'Seguidores da conta, este mês.'));
      }
      out.push(audSection);

      const retSection = accountSection('Retomada do Instagram');
      const retomada = data?.retomada || {};
      if (!retomada.available) {
        const empty = line('span', 'Indisponível');
        empty.setAttribute('class', 'engagement-empty');
        retSection.append(empty);
        retSection.append(line('p', retomada.reason || 'O Instagram não retornou esse dado'));
      }
      out.push(retSection);

      const foot = document.createElement('div');
      const note = document.createElement('p');
      note.setAttribute('class', 'engagement-source-note');
      note.textContent = (data?.footer && typeof data.footer.text === 'string' && data.footer.text)
        || 'Fonte: API da Meta (ao vivo) + dados alimentados pela Clit quando a API não entrega.';
      foot.append(note);
      out.push(foot);
      return out;
    }
    function renderSource(data) {
      if (!sourceBox) return;
      const fed = [];
      Object.values(data?.metrics || {}).forEach(m => {
        if (m?.source === 'clit' && typeof m?.fedAt === 'number') fed.push(m.fedAt);
      });
      [data?.firstHour, data?.followers, data?.source, data?.demographics].forEach(s => {
        if (s?.source === 'clit' && typeof s?.fedAt === 'number') fed.push(s.fedAt);
      });
      const note = document.createElement('p');
      note.setAttribute('class', 'engagement-source-note');
      note.textContent = 'Fonte: API da Meta (ao vivo) + dados alimentados pela Clit quando a API não entrega '
        + '(espectadores, contas engajadas, demografia, seguidor × não-seguidor, origem e primeira hora). '
        + 'Nada aqui é inventado — sem dado alimentado, aparece "Ainda sem dados".'
        + (fed.length ? ' Última alimentação pela Clit: ' + stamp.format(Math.max(...fed)*1000) + '.' : '');
      sourceBox.replaceChildren(note);
    }
    function draw(data) {
      button.disabled = manual || ['queued','refreshing'].includes(data?.state);
      checked.textContent = data?.lastSuccessfulCheck ?
        'Última consulta à Meta: ' + stamp.format(data.lastSuccessfulCheck*1000) : '';
      const metrics = data?.metrics || {};
      const key = JSON.stringify([select.value, Boolean(data?.lastSuccessfulCheck), data?.state === 'partial', metrics, data?.post, data?.totals, data?.firstHour, data?.followers, data?.source, data?.demographics, data?.readings, data?.header, data?.kpis, data?.comparison, data?.splits, data?.topContent, data?.bestPosts, data?.bestTime, data?.audience, data?.retomada, data?.footer]);
      if (key === renderedKey) return;
      renderPost(data);
      const hasAccountLayout = Array.isArray(data?.kpis);
      if (select.value) {
        const kpis = document.createElement('div');
        kpis.setAttribute('class', 'engagement-kpis');
        kpis.append(
          kpiCard('Visualizações', metrics.views),
          kpiCard('Espectadores', metrics.viewers),
          kpiTotalCard(data?.totals),
          kpiCard('Contas engajadas', metrics.accounts_engaged));
        const details = document.createElement('div');
        details.setAttribute('class', 'engagement-details');
        const kpiKeys = new Set(['reach', 'views', 'viewers', 'accounts_engaged']);
        Object.entries(metrics).forEach(([mkey, metric]) => {
          if (kpiKeys.has(mkey)) return;
          details.append(detailCard(names[mkey] || mkey, metric));
        });
        const strip = document.createElement('div');
        strip.setAttribute('class', 'engagement-rate-strip');
        if (typeof data?.totals?.engagementRate === 'number')
          strip.append(line('strong', pct.format(data.totals.engagementRate) + '%'),
            line('p', 'Taxa de engajamento — interações por 100 contas alcançadas.'));
        else
          strip.append(line('p', 'Taxa de engajamento — Ainda sem dados — o Instagram não calculou.'));
        details.append(strip);
        grid.replaceChildren(kpis, details);
      } else if (hasAccountLayout) {
        firstHourBox.replaceChildren();
        breakdownsBox.replaceChildren();
        demographicsBox.replaceChildren();
        readingsBox.replaceChildren();
        if (sourceBox) sourceBox.replaceChildren();
        grid.replaceChildren(...renderAccount(data));
      } else {
        const cards = Object.entries(metrics).map(([mkey, metric]) => {
          const card = document.createElement('article');
          const label = !select.value && mkey === 'profile_links_taps' ?
            'Toques nos contatos do perfil' : names[mkey] || mkey;
          card.append(line('h2', label));
          const series = metricSeries(metric);
          if (!series.length) {
            card.append(line('p', data.state === 'partial' ? 'Sem dado confirmado' :
              data.lastSuccessfulCheck ? 'Sem dado disponível' : 'Ainda sem dados'));
            if (typeof metric.note === 'string') card.append(line('p', metric.note));
            return card;
          }
          const last = series.at(-1);
          const labelTime = metric.windowDays ?
            'Até ' + metric.windowDays + ' dias, apurados em ' : select.value ? 'Amostra de ' : 'Referência: ';
          card.append(line('strong', number.format(last[1])),
            line('p', labelTime + stamp.format(last[0]*1000)));
          if (series.length > 1) {
            const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
            svg.setAttribute('viewBox','0 0 300 76'); svg.setAttribute('role','img');
            svg.setAttribute('aria-label','Evolução de '+label);
            const low = Math.min(...series.map(x=>x[1])), high = Math.max(...series.map(x=>x[1]));
            const dt = series.at(-1)[0]-series[0][0] || 1;
            const path = document.createElementNS(svg.namespaceURI,'polyline');
            path.setAttribute('points',series.map(([at,value])=>[4+292*(at-series[0][0])/dt,
              70-62*(value-low)/(high-low || 1)].join(',')).join(' '));
            svg.append(path); card.append(svg);
          }
          if (metric.source === 'clit' && typeof metric.fedAt === 'number')
            card.append(fedTag(metric.fedAt));
          else if (typeof metric.note === 'string') card.append(line('p', metric.note));
          return card;
        });
        grid.replaceChildren(...cards);
      }
      if (!hasAccountLayout) {
        renderFirstHour(data);
        renderBreakdowns(data);
        renderDemographics(data);
        renderReadings(data);
        renderSource(data);
      }
      renderedKey = key;
    }
    function message(data) {
      return !data.configured ? missing :
        ({queued:'Consulta na fila…',refreshing:'Consultando a Meta…',
          stale_error:'A última tentativa falhou. Mantive os dados salvos.',
          partial:'A Meta respondeu só a parte das consultas. Mantive os dados anteriores quando disponíveis.',
          initial:'Aguardando a primeira consulta.',ready:'Exibindo os dados salvos.'}[data.state] || '');
    }
    function cachedNotice(data) {
      const kind = !data.configured || ['stale_error','partial'].includes(data.state) ? 'warning' :
        ['queued','refreshing'].includes(data.state) ? 'working' : 'neutral';
      announce(kind, message(data));
    }
    async function load(reason) {
      const id = ++revision, post = select.value;
      controller?.abort(); controller = new AbortController();
      const signal = controller.signal;
      manual = reason === 'manual';
      let timedOut = false, busy = false;
      const timeout = setTimeout(() => {
        if (id === revision) { timedOut = true; controller.abort(); }
      }, 20000);
      const known = memo.get(post);
      if (manual) {
        button.disabled = true;
        announce('working', 'Verificando se a atualização pode ser iniciada…');
      } else if (reason === 'open') {
        draw(known);
        if (known) cachedNotice(known);
        else announce('working', 'Lendo os dados salvos…');
      }
      try {
        const url = endpoint + (post ? '?post=' + encodeURIComponent(post) : '');
        const response = await fetch(url, {cache:'no-store', signal});
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (id !== revision) return;
        busy = ['queued','refreshing'].includes(data.state);
        memo.set(post,data); draw(data); cachedNotice(data);
        if (!reason || !data.configured) return;
        if (manual) announce('working', 'Solicitando atualização à Meta…');
        const body = new URLSearchParams({csrf:data.csrf,post,reason});
        const refreshed = await fetch(endpoint, {method:'POST',body,signal});
        if (!refreshed.ok) throw new Error();
        const result = await refreshed.json();
        if (id !== revision) return;
        if (['queued','running'].includes(result.request)) {
          busy = true;
          announce('working', 'Atualização solicitada…');
          setTimeout(()=>{if (id === revision && !document.hidden) load();}, 2500);
        } else if (result.request === 'cooldown') {
          announce('warning', 'Aguarde um pouco antes de tentar atualizar novamente.');
        } else if (result.request === 'not_configured') {
          busy = false;
          announce('warning', missing);
        } else if (result.request === 'fresh') {
          if (manual) announce('neutral', 'Os dados já estão atualizados.');
        } else {
          throw new Error();
        }
      } catch (error) {
        if (id !== revision || (error.name === 'AbortError' && !timedOut)) return;
        announce('warning', timedOut ? 'A atualização demorou demais. Tente novamente.' :
          'Não foi possível atualizar. Mantive os dados salvos, se houver.');
      } finally {
        clearTimeout(timeout);
        if (id === revision) { manual = false; button.disabled = busy; }
      }
    }
    select.addEventListener('change',()=>load('open'));
    button.addEventListener('click',()=>load('manual'));
    setInterval(()=>{if (!document.hidden && !manual) load();},15000);
    document.addEventListener('visibilitychange',()=>{if (!document.hidden && !manual) load('open');});
    load('open');
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded',start,{once:true});
  else start();
})();
