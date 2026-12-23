(()=>{
  "use strict";
  const one=q=>document.querySelector(q);
  const all=q=>[...document.querySelectorAll(q)];
  const menu=one('#menue'), mobile=matchMedia('(max-width:940px)'), narrow=matchMedia('(max-width:620px)');
  const field=one('#suche'), results=one('#treffer');
  const chapters=all('nav a').map(link=>({link,el:document.getElementById(link.hash.slice(1))}));
  const reshape=()=>{
    menu.open=!mobile.matches;
    menu.querySelector('summary').tabIndex=mobile.matches ? 0 : -1;
    field.placeholder=narrow.matches?'Suchen':'Spezifikation durchsuchen';
  };
  mobile.addEventListener('change',reshape);
  narrow.addEventListener('change',reshape);
  reshape();
  menu.querySelector('summary').addEventListener('click',e=>{if(!mobile.matches)e.preventDefault()});
  let pending=false;
  const mark=()=>{
    pending=false;
    const pos=mobile.matches ? 145 : 115;
    const end=scrollY+innerHeight>=document.documentElement.scrollHeight-2;
    const active=end?chapters[chapters.length-1]:chapters.filter(c=>!c.link.hidden && c.el.getBoundingClientRect().top<=pos).pop();
    for(const c of chapters) {
      if(c===active)c.link.setAttribute('aria-current','location');
      else c.link.removeAttribute('aria-current');
    }
  };
  window.addEventListener('scroll',()=>{if(!pending){pending=true;requestAnimationFrame(mark)}},{passive:true});
  mark();
  const searchText=t=>t.toLocaleLowerCase('de-DE').normalize('NFKD').replace(/\p{M}/gu,'').replace(/ß/g,'ss');
  const index=all('[data-search]').map(el=>{
    const title=el.dataset.search;
    const text=el.matches('.entry')?el.querySelector('p').textContent:el.textContent;
    return {el,title,name:searchText(title),text:searchText(title+' '+text)};
  });
  const hide=()=>{results.hidden=true};
  const show=()=>{
    results.replaceChildren();
    const parts=searchText(field.value.trim()).split(/\s+/);
    if(!parts[0]){hide();return}
    const matches=index.filter(i=>!i.el.closest('[hidden]') && parts.every(p=>i.text.includes(p)));
    const score=i=>parts.filter(p=>i.name.includes(p)).length;
    matches.sort((a,b)=>score(b)-score(a));
    const note=document.createElement('p');
    note.textContent=matches.length?matches.length+' Treffer':'Keine Treffer';
    note.setAttribute('role','status');
    results.append(note);
    for(const {el,title} of matches){
      const a=document.createElement('a');
      a.textContent=title;
      a.href='#'+el.id;
      results.append(a);
    }
    results.hidden=false;
    results.scrollTop=0;
  };
  field.addEventListener('input',show);
  field.addEventListener('focus',show);
  document.addEventListener('click',e=>{
    if(!e.target.closest('.search')||e.target.closest('#treffer a'))hide();
    if(mobile.matches&&(!e.target.closest('#menue')||e.target.closest('nav a')))menu.open=false;
    const link=e.target.closest('a');
    if(link&&link.hash){
      const el=document.getElementById(link.hash.slice(1));
      if(el?.matches('details.example'))el.open=true;
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){
      hide();if(mobile.matches)menu.open=false;
      if(e.target.closest('.search'))field.blur();
    }else if(e.key==='/'&&e.target!==field&&!e.metaKey&&!e.ctrlKey&&!e.altKey){
      e.preventDefault();field.focus();field.select();
    }else if(!results.hidden&&e.target.closest('.search')){
      if(e.key==='Enter'&&e.target===field){e.preventDefault();results.querySelector('a')?.click();field.blur()}
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        const list=[field,...results.querySelectorAll('a')];
        list[(list.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)+list.length)%list.length].focus();
      }
    }
  });
  one('.search').addEventListener('focusout',e=>{if(e.relatedTarget&&!e.relatedTarget.closest('.search'))hide()});
  let collapsed=[];
  addEventListener('beforeprint',()=>{collapsed=all('details.example:not([open])');collapsed.forEach(e=>e.open=true)});
  addEventListener('afterprint',()=>{collapsed.forEach(e=>e.open=false);collapsed=[]});
  one('#print').addEventListener('click',()=>window.print());
  const version=one('#version'), scope=one('#umfang'), info=one('#versionsinfo');
  const sections=all('main section');
  const ranges=all('[data-since]');
  const refs=all('.trace a,.flow a');
  const list=[...version.options].map(opt=>opt.value);
  const captions=[...version.options].map(opt=>opt.textContent);
  const target=a=>document.getElementById(a.hash.slice(1));
  const stats=[
    ['Kapitel','main section'],['Anforderungen','article:is(.must,.must_not,.should,.may)'],
    ['Abnahmefälle','article.acceptance'],['ergänzende Prüffälle','article.extra']
  ];
  const applyVersion=()=>{
    hide();
    const upto=version.selectedIndex || list.length;
    for(const el of ranges)el.hidden=list.indexOf(el.dataset.since)>upto;
    for(const el of sections)el.hidden=!el.querySelector('[data-since]:not([hidden])');
    for(const {link,el} of chapters)link.hidden=el.hidden;
    for(const a of refs){
      const wrapper=a.closest('.flow li') || a;
      wrapper.hidden=target(a).hidden;
    }
    for(const el of all('.trace')){
      const n=el.querySelectorAll('a:not([hidden])').length;
      const isTest=el.closest('article').matches('.extra,.acceptance');
      el.hidden=!n;
      el.querySelector('span').textContent=isTest?(n===1?'Anforderung':'Anforderungen'):(n===1?'Prüffall':'Prüffälle');
    }
    const links=all('.stats a');
    for(const [i,[term,selector]] of stats.entries()){
      const hits=all(selector).filter(el=>!el.hidden);
      links[i].hidden=!hits.length;
      links[i].textContent=hits.length+' '+term;
      if(hits.length)links[i].href='#'+hits[0].id;
      if(!i)menu.querySelector('summary').dataset.count=links[i].textContent;
    }
    info.hidden=!version.value;
    for(const opt of version.options){
      opt.textContent=narrow.matches && opt.value?'Version '+opt.value:captions[opt.index];
    }
    const prefix=narrow.matches && !info.hidden?captions[upto].split(' · ')[1]+'. ':'';
    info.textContent=info.hidden?'':prefix+version.options[upto].dataset.info;
    mark();
  };
  const revealTarget=()=>{
    const el=document.getElementById(location.hash.slice(1));
    if(!el)return;
    const restricted=el.closest('[hidden]');
    if(restricted && restricted.matches('[data-since],section')){
      version.selectedIndex=0;
      applyVersion();
      el.scrollIntoView();
    }
    if(el.matches('details.example'))el.open=true;
  };
  narrow.addEventListener('change',applyVersion);
  version.addEventListener('change',applyVersion);
  window.addEventListener('hashchange',revealTarget);
  scope.hidden=false;
  applyVersion();
  revealTarget();
  one('.tools').hidden=false;
})();
