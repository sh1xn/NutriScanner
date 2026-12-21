/* Shared account and serving presentation. No changes to OCR or score inputs. */
(function(){'use strict';
const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!=null)n.textContent=txt;if(cls)n.className=cls;return n;};
const number=n=>Number.isFinite(n)?new Intl.NumberFormat(undefined,{maximumFractionDigits:2}).format(n):'—';
window.NutriServing={render(root,data){if(!root||!data)return;root.replaceChildren();let size=data.size>0?data.size:null, original=size, mode=size||data.items.some(x=>x.per_serving!=null)?'serving':'base';
const items=data.items||[], unit=data.unit||'g';const wrap=el('section',null,'ns-serving');const top=el('div',null,'ns-serving-top');top.append(el('h3','Nutrition'));const buttons=el('div',null,'ns-segment');const serv=el('button','Per serving'),base=el('button','Per 100 '+unit);serv.type=base.type='button';buttons.append(serv,base);top.append(buttons);wrap.append(top);
const label=el('label','Serving size ('+unit+')','ns-size');const input=el('input');input.type='number';input.min='0.01';input.max='1000';input.step='any';input.placeholder='Enter size';if(size)input.value=size;label.append(input);wrap.append(label);const msg=el('p',null,'ns-note'),grid=el('div',null,'ns-nutrients');wrap.append(msg,grid);
function draw(){serv.setAttribute('aria-pressed',String(mode==='serving'));base.setAttribute('aria-pressed',String(mode==='base'));msg.textContent=mode==='base'?'Standard comparison basis: 100 '+unit+'.':size?'Per serving · '+number(size)+' '+unit:'Printed serving values, if available. Enter a serving size to calculate from confirmed per-100 values.';grid.replaceChildren();items.forEach(x=>{let v=mode==='base'?x.per100:(size===original&&x.per_serving!=null?x.per_serving:size&&x.per100!=null?x.per100*size/100:!size?x.per_serving:null);const card=el('div',null,'ns-nutrient'+(x.key==='energy'?' ns-energy':''));card.append(el('span',x.label),el('strong',(v==null?'—':(x.upper_bound?'< ':'')+number(v)+' '+x.unit)));grid.append(card);});if(!items.length)grid.append(el('p','No confirmed values. Check original label.'));}
serv.onclick=()=>{mode='serving';draw();};base.onclick=()=>{mode='base';draw();};input.oninput=()=>{const n=input.valueAsNumber;size=Number.isFinite(n)&&n>0&&n<=1000?n:null;mode='serving';draw();};(data.warnings||[]).forEach(w=>wrap.append(el('p',w,'ns-note')));root.append(wrap);draw();}};
window.NutriAccount={headers(id){const token=document.querySelector('meta[name="ns-csrf"]')?.content||'';return {'X-CSRF-Token':token,'X-Scan-ID':id||((globalThis.crypto?.randomUUID?.())||Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join(''))};}};
function init(){document.querySelectorAll('[data-ns-password]').forEach(x=>x.addEventListener('change',()=>x.closest('form').querySelectorAll('input[autocomplete$="password"]').forEach(p=>p.type=x.checked?'text':'password')));document.querySelectorAll('[data-ns-confirm]').forEach(f=>f.addEventListener('submit',e=>{if(!confirm(f.dataset.nsConfirm))e.preventDefault();}));const data=document.getElementById('ns-saved-data');if(data)NutriServing.render(document.getElementById('ns-saved-nutrition'),JSON.parse(data.textContent));}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();})();

/* Profile menu and avatar picker; independent of scanner and serving code. */
(function(){'use strict';
function init(){
 const menu=document.querySelector('.ns-menu'), dialog=document.getElementById('ns-avatar-dialog');
 if(!menu||!dialog)return;
 const summary=menu.querySelector('summary'), panel=menu.querySelector('.ns-menu-panel'), form=dialog.querySelector('form'), feedback=dialog.querySelector('.ns-avatar-feedback'), save=form.querySelector('[type=submit]');
 let opener=null, busy=false, toastTimer;
 function closeMenu(focus){if(!menu.open)return;menu.open=false;if(focus)summary.focus();}
 menu.addEventListener('toggle',()=>{if(menu.open){panel.style.setProperty('--ns-menu-shift','0px');const r=panel.getBoundingClientRect();let x=r.left<8?8-r.left:r.right>innerWidth-8?innerWidth-8-r.right:0;panel.style.setProperty('--ns-menu-shift',x+'px');}});
 document.addEventListener('click',e=>{if(!menu.contains(e.target))closeMenu(false);});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open&&!dialog.open){e.preventDefault();closeMenu(true);}});
 document.querySelectorAll('[data-ns-avatar-open]').forEach(btn=>btn.addEventListener('click',()=>{opener=menu.contains(btn)?summary:btn;closeMenu(false);form.querySelectorAll('[name=avatar_id]').forEach(r=>r.checked=r.value===dialog.dataset.current);feedback.textContent='';dialog.showModal();}));
 dialog.querySelectorAll('[data-ns-avatar-cancel]').forEach(btn=>btn.addEventListener('click',()=>{if(!busy)dialog.close();}));
 dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
 dialog.addEventListener('close',()=>{if(opener)opener.focus();});
 form.addEventListener('submit',async e=>{e.preventDefault();if(busy)return;busy=true;save.disabled=true;save.textContent='Saving…';feedback.textContent='';
 try{const res=await fetch(form.action,{method:'POST',body:new FormData(form),credentials:'same-origin'});const data=await res.json();if(!res.ok||!/^avatar-(0[1-9]|10)$/.test(data.avatar_id||''))throw Error(data.error||'Could not save avatar.');
 dialog.dataset.current=data.avatar_id;document.querySelectorAll('[data-ns-avatar-current]').forEach(img=>img.src='/static/assets/avatars/'+data.avatar_id+'.svg');dialog.close();const toast=document.querySelector('.ns-avatar-toast');toast.textContent='Avatar updated';toast.classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.classList.remove('visible'),2600);
 }catch(err){feedback.textContent=err instanceof SyntaxError?'Session expired or server unavailable. Refresh and try again.':err.message;}finally{busy=false;save.disabled=false;save.textContent='Save avatar';}});
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();})();
