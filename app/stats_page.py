"""Генерує app/stats.html — статистику Local AI (дні / місяці / роки) з порівнянням хмарної вартості."""

import json
import os
import sqlite3
import time

LAI = os.path.expanduser("~/Local AI")
DB = os.path.join(LAI, "data", "stats.db")
OUT = os.path.join(LAI, "app", "stats.html")


def lang():
    try:
        return "en" if open(os.path.join(LAI, "app", "lang.txt")).read().strip() == "en" else "uk"
    except Exception:
        return "uk"


def rows():
    if not os.path.exists(DB):
        return []
    c = sqlite3.connect(DB)
    try:
        return c.execute("SELECT ts, kind, model, in_tok, out_tok, seconds, images, cost_usd FROM events ORDER BY ts").fetchall()
    except Exception:
        return []


def main():
    data = [[round(r[0]), r[1], r[2] or "", r[3] or 0, r[4] or 0, round(r[5] or 0, 1), r[6] or 0, r[7]] for r in rows()]
    html = TEMPLATE.replace("__DATA__", json.dumps(data)).replace("__LANG__", lang()) \
                   .replace("__GENERATED__", time.strftime("%Y-%m-%d %H:%M"))
    with open(OUT, "w") as f:
        f.write(html)
    print(OUT)


TEMPLATE = r"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Local AI — Statistics</title>
<style>
:root{--bg:#f7f7f8;--card:#fff;--text:#1d1d1f;--muted:#6e6e73;--line:#e5e5ea;--accent:#5b5bd6;--accent2:#30a46c;--warn:#e5484d}
@media (prefers-color-scheme:dark){:root{--bg:#161618;--card:#1f1f22;--text:#ededef;--muted:#9b9ba1;--line:#2e2e33;--accent:#8b8bff;--accent2:#4cc38a;--warn:#ff6369}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 -apple-system,BlinkMacSystemFont,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:24px;margin:0 0 4px}.sub{color:var(--muted);margin-bottom:20px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:20px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.tile .k{color:var(--muted);font-size:12px}.tile .v{font-size:24px;font-weight:650;margin-top:4px;font-variant-numeric:tabular-nums}
.tile .v.save{color:var(--accent2)}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 14px}
.seg{display:inline-flex;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:3px}
.seg button{border:0;background:none;color:var(--text);padding:6px 14px;border-radius:7px;font:inherit;cursor:pointer}
.seg button.on{background:var(--accent);color:#fff}
select,input{font:inherit;color:var(--text);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 8px}
input{width:76px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:6px 0;overflow-x:auto;margin-bottom:20px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:8px 14px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{text-align:left}th{color:var(--muted);font-weight:500;font-size:12px}
tr:last-child td{border-bottom:0}
.mini{display:inline-block;height:8px;border-radius:4px;background:var(--accent);vertical-align:middle;margin-right:8px;opacity:.85}
.note{color:var(--muted);font-size:12px;margin-top:-8px}
h2{font-size:16px;margin:24px 0 10px}
.empty{padding:40px;text-align:center;color:var(--muted)}
</style></head><body><div class="wrap">
<h1 id="t_title"></h1><div class="sub" id="t_sub"></div>
<div class="tiles" id="tiles"></div>
<div class="bar">
  <div class="seg" id="periods"></div>
  <label><span id="t_cmp"></span> <select id="model"></select></label>
  <label><span id="t_img"></span> $<input id="imgp" type="number" step="0.01" min="0" value="0.04"></label>
</div>
<div class="note" id="t_note"></div>
<div class="card"><table id="tbl"></table></div>
<h2 id="t_kinds"></h2>
<div class="card"><table id="kinds"></table></div>
</div>
<script>
const DATA=__DATA__, LANG="__LANG__", GEN="__GENERATED__";
const PRICES={"Claude Haiku 5.5":[0.10,0.50],"Claude Sonnet 5.5":[2,10],"Claude Opus 5.5":[4,20]};
const L={uk:{title:"Статистика Local AI",sub:"Усе, що зроблено на цьому Mac, і скільки б це коштувало в хмарі. Оновлено: ",
 day:"Дні",month:"Місяці",year:"Роки",cmp:"Порівняти з:",img:"Ціна хмарної картинки:",
 note:"Хмарна вартість — оцінка: ваші локальні токени × тариф обраної моделі + картинки × ціна за картинку. Запити до 🆘 Claude йдуть через вашу підписку; «умовна вартість» — це ціна, яку показує Claude Code (з підписки окремо не списується).",
 period:"Період",req:"Запити",in:"Токени вхід",out:"Токени вихід",imgs:"Картинки",time:"Час роботи",cloud:"Було б у хмарі",claude:"🆘 Claude (умовно)",
 kinds:"За типами (весь час)",kind:"Тип",
 t_req:"Запитів усього",t_tok:"Токенів усього",t_img:"Картинок",t_save:"Зекономлено (≈)",t_time:"Час роботи моделей",
 K:{chat:"💬 Чат",code:"💻 Код",vision:"🖼 Фото (опис)",document:"📄 Документи",agent:"🧠 Агент (кроки)",task:"⚙️ Службові (назви, переклад, пам'ять)",image_edit:"🎨 Редагування фото",image_gen:"🖌 Малювання",image_rmbg:"✂️ Видалення фону",image_upscale:"🔍 Збільшення фото",claude:"🆘 Claude (хмара)"},
 empty:"Поки що немає даних. Статистика збирається з моменту оновлення Local AI."},
 en:{title:"Local AI Statistics",sub:"Everything done on this Mac — and what it would have cost in the cloud. Updated: ",
 day:"Days",month:"Months",year:"Years",cmp:"Compare with:",img:"Cloud price per image:",
 note:"Cloud cost is an estimate: your local tokens × the selected model's price + images × price per image. 🆘 Claude requests go through your subscription; the “notional cost” is the price Claude Code reports (not billed separately on a subscription).",
 period:"Period",req:"Requests",in:"Input tokens",out:"Output tokens",imgs:"Images",time:"Compute time",cloud:"Cloud equivalent",claude:"🆘 Claude (notional)",
 kinds:"By type (all time)",kind:"Type",
 t_req:"Total requests",t_tok:"Total tokens",t_img:"Images",t_save:"Saved (≈)",t_time:"Model compute time",
 K:{chat:"💬 Chat",code:"💻 Code",vision:"🖼 Photo (describe)",document:"📄 Documents",agent:"🧠 Agent (steps)",task:"⚙️ Background (titles, translation, memory)",image_edit:"🎨 Photo editing",image_gen:"🖌 Drawing",image_rmbg:"✂️ Background removal",image_upscale:"🔍 Upscaling",claude:"🆘 Claude (cloud)"},
 empty:"No data yet. Statistics are collected since the Local AI update."}}[LANG];
const $=id=>document.getElementById(id), fmt=n=>Math.round(n).toLocaleString(LANG==="en"?"en-US":"uk-UA");
const usd=n=>"$"+(n<1?n.toFixed(3):n.toFixed(2));
const dur=s=>{s=Math.round(s);const h=Math.floor(s/3600),m=Math.floor(s%3600/60);return LANG==="en"?(h?`${h} h ${m} min`:m?`${m} min ${s%60} s`:`${s} s`):(h?`${h} год ${m} хв`:m?`${m} хв ${s%60} с`:`${s} с`)};
let period="day";
for(const k of ["title","sub","cmp","img","note","kinds"]) $("t_"+k).textContent=L[k]+(k==="sub"?GEN:"");
for(const m in PRICES){const o=document.createElement("option");o.textContent=m;$("model").appendChild(o)} $("model").value="Claude Sonnet 5.5";
for(const p of ["day","month","year"]){const b=document.createElement("button");b.textContent=L[p];b.onclick=()=>{period=p;render()};b.dataset.p=p;$("periods").appendChild(b)}
function key(ts){const d=new Date(ts*1000),y=d.getFullYear(),m=String(d.getMonth()+1).padStart(2,"0"),dd=String(d.getDate()).padStart(2,"0");return period==="day"?`${y}-${m}-${dd}`:period==="month"?`${y}-${m}`:`${y}`}
function cost(r){const [pi,po]=PRICES[$("model").value];const ip=+$("imgp").value||0;
 return r[1]==="claude"?0:(r[3]*pi+r[4]*po)/1e6+r[6]*ip}
function render(){
 document.querySelectorAll("#periods button").forEach(b=>b.classList.toggle("on",b.dataset.p===period));
 if(!DATA.length){$("tbl").innerHTML=`<tr><td class="empty">${L.empty}</td></tr>`;$("kinds").innerHTML="";$("tiles").innerHTML="";return}
 const g={};for(const r of DATA){const k=key(r[0]);const a=g[k]||(g[k]={n:0,i:0,o:0,img:0,s:0,c:0,cl:0});
  a.n++;a.i+=r[3];a.o+=r[4];a.img+=r[6];a.s+=r[5];a.c+=cost(r);if(r[1]==="claude")a.cl+=r[7]||0}
 const keys=Object.keys(g).sort().reverse(), max=Math.max(...keys.map(k=>g[k].i+g[k].o),1);
 let h=`<tr><th>${L.period}</th><th>${L.req}</th><th>${L.in}</th><th>${L.out}</th><th>${L.imgs}</th><th>${L.time}</th><th>${L.cloud}</th><th>${L.claude}</th></tr>`;
 for(const k of keys){const a=g[k];h+=`<tr><td><span class="mini" style="width:${Math.max(2,(a.i+a.o)/max*90)}px"></span>${k}</td><td>${fmt(a.n)}</td><td>${fmt(a.i)}</td><td>${fmt(a.o)}</td><td>${fmt(a.img)}</td><td>${dur(a.s)}</td><td>${usd(a.c)}</td><td>${a.cl?usd(a.cl):"—"}</td></tr>`}
 $("tbl").innerHTML=h;
 const T={n:0,t:0,img:0,c:0,s:0};for(const r of DATA){T.n++;T.t+=r[3]+r[4];T.img+=r[6];T.c+=cost(r);T.s+=r[5]}
 $("tiles").innerHTML=[[L.t_req,fmt(T.n)],[L.t_tok,fmt(T.t)],[L.t_img,fmt(T.img)],[L.t_time,dur(T.s)],[L.t_save+" · "+$("model").value.replace("Claude ",""),usd(T.c),"save"]]
  .map(([k,v,c])=>`<div class="tile"><div class="k">${k}</div><div class="v ${c||""}">${v}</div></div>`).join("");
 const kk={};for(const r of DATA){const a=kk[r[1]]||(kk[r[1]]={n:0,i:0,o:0,img:0,s:0,c:0});a.n++;a.i+=r[3];a.o+=r[4];a.img+=r[6];a.s+=r[5];a.c+=r[1]==="claude"?(r[7]||0):cost(r)}
 let kh=`<tr><th>${L.kind}</th><th>${L.req}</th><th>${L.in}</th><th>${L.out}</th><th>${L.imgs}</th><th>${L.time}</th><th>${L.cloud}</th></tr>`;
 for(const k of Object.keys(kk).sort((a,b)=>kk[b].n-kk[a].n)){const a=kk[k];kh+=`<tr><td>${L.K[k]||k}</td><td>${fmt(a.n)}</td><td>${fmt(a.i)}</td><td>${fmt(a.o)}</td><td>${fmt(a.img)}</td><td>${dur(a.s)}</td><td>${usd(a.c)}</td></tr>`}
 $("kinds").innerHTML=kh}
$("model").onchange=render;$("imgp").oninput=render;render();
</script></body></html>"""

if __name__ == "__main__":
    main()
