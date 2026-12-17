import { useEffect, useMemo, useRef, useState } from 'react';
import { api, applyTexture, detectRoomSurfaces, segmentWithSam2 } from './api/client';

const SURFACES = [
  { id: 'floor', label: 'Пол', defaultTexture: 'wood', materials: [
    ['wood','Дуб натуральный'],['wood-light','Дуб светлый'],['wood-dark','Дуб тёмный'],['herringbone','Паркет ёлочкой'],['tile','Плитка'],['tile-large','Крупная плитка'],['marble','Мрамор'],['terrazzo','Терраццо'] ] },
  { id: 'wall', label: 'Стены', defaultTexture: 'paint-white', materials: [
    ['paint-white','Белая краска'],['paint-beige','Тёплый бежевый'],['paint-sage','Шалфейный'],['paint-blue','Пыльно-голубой'],['wallpaper','Обои полосы'],['wallpaper-floral','Обои с узором'],['wallpaper-linen','Текстильные обои'],['concrete','Декоративный бетон'],['brick','Кирпичная кладка'] ] },
  { id: 'ceiling', label: 'Потолок', defaultTexture: 'ceiling-white', materials: [['ceiling-white','Матовый белый'],['paint-white','Белая краска'],['paint-beige','Тёплый оттенок']] },
];
const STYLES = [
  { id:'scandi', name:'Скандинавский', values:{floor:'wood-light',wall:'paint-white',ceiling:'ceiling-white'} },
  { id:'minimal', name:'Минимализм', values:{floor:'tile-large',wall:'paint-white',ceiling:'ceiling-white'} },
  { id:'modern', name:'Современный', values:{floor:'wood-dark',wall:'paint-sage',ceiling:'ceiling-white'} },
  { id:'classic', name:'Классика', values:{floor:'marble',wall:'wallpaper-linen',ceiling:'ceiling-white'} },
];
const initialRegions = () => Object.fromEntries(SURFACES.map(s=>[s.id,{points:[],strokes:[],texture:s.defaultTexture,enabled:false}]));
const styles = { card:{background:'#fff',border:'1px solid #e6e9ed',borderRadius:14,padding:18,marginBottom:22}, btn:{border:'1px solid #d9dee5',borderRadius:9,background:'#fff',padding:'9px 12px',cursor:'pointer',fontWeight:600}, label:{fontSize:13,color:'#596579'} };

export default function RoomVisualizer({ onStageImagesChange }) {
  const [file,setFile]=useState(null), [sourceUrl,setSourceUrl]=useState(''), [resultUrl,setResultUrl]=useState(''), [stagePreviews,setStagePreviews]=useState([]);
  const [resultApproved,setResultApproved]=useState(true);
  const [regions,setRegions]=useState(initialRegions), [active,setActive]=useState('floor'), [mode,setMode]=useState('surface');
  const [protectedPolygons,setProtectedPolygons]=useState([]), [draftProtect,setDraftProtect]=useState([]);
  const [editTool,setEditTool]=useState('brush'), [brushRadius,setBrushRadius]=useState(0.012), [drawing,setDrawing]=useState(false), [draftStroke,setDraftStroke]=useState([]), [detectedObjects,setDetectedObjects]=useState([]);
  const [compare,setCompare]=useState(50), [busy,setBusy]=useState(false), [detecting,setDetecting]=useState(false);
  const [message,setMessage]=useState(''), [error,setError]=useState(''), [history,setHistory]=useState([]), [historyIndex,setHistoryIndex]=useState(-1);
  const [areas,setAreas]=useState({wall:'30',floor:'18',ceiling:'18'}), [materials,setMaterials]=useState({}), [estimate,setEstimate]=useState(null), [estimateBusy,setEstimateBusy]=useState(false);
  const imageRef=useRef(null);
  useEffect(()=>()=>{if(sourceUrl)URL.revokeObjectURL(sourceUrl)},[sourceUrl]);
  useEffect(()=>()=>{if(resultUrl)URL.revokeObjectURL(resultUrl)},[resultUrl]);
  useEffect(()=>()=>{stagePreviews.forEach(stage=>{if(stage.url && stage.url!==sourceUrl)URL.revokeObjectURL(stage.url)})},[stagePreviews,sourceUrl]);
  const current=regions[active];
  const snapshot=()=>({regions:JSON.parse(JSON.stringify(regions)),protectedPolygons:JSON.parse(JSON.stringify(protectedPolygons))});
  function commit(nextRegions=regions,nextProtected=protectedPolygons){
    const snap={regions:JSON.parse(JSON.stringify(nextRegions)),protectedPolygons:JSON.parse(JSON.stringify(nextProtected))};
    setRegions(nextRegions);setProtectedPolygons(nextProtected);setHistory(h=>[...h.slice(0,historyIndex+1),snap].slice(-30));setHistoryIndex(i=>Math.min(i+1,29));setResultUrl('');setEstimate(null);
  }
  function undo(){if(historyIndex<0)return;const prev=history[historyIndex-1]||{regions:initialRegions(),protectedPolygons:[]};setRegions(prev.regions);setProtectedPolygons(prev.protectedPolygons);setHistoryIndex(i=>i-1);setResultUrl('')}
  function redo(){if(historyIndex>=history.length-1)return;const next=history[historyIndex+1];setRegions(next.regions);setProtectedPolygons(next.protectedPolygons);setHistoryIndex(i=>i+1);setResultUrl('')}
  function chooseFile(next){if(!next)return;onStageImagesChange?.([]);if(!next.type.startsWith('image/')){setError('Выберите изображение JPG, PNG или WEBP.');return}if(next.size>8*1024*1024){setError('Размер фото не должен превышать 8 МБ.');return}setFile(next);setSourceUrl(URL.createObjectURL(next));setResultUrl('');setResultApproved(false);setStagePreviews([]);setRegions(initialRegions());setProtectedPolygons([]);setDraftProtect([]);setHistory([]);setHistoryIndex(-1);setError('');setMessage('')}
  async function addPoint(event){if(!imageRef.current||resultUrl)return;const r=imageRef.current.getBoundingClientRect();const pt=[Number(Math.max(0,Math.min(1,(event.clientX-r.left)/r.width)).toFixed(5)),Number(Math.max(0,Math.min(1,(event.clientY-r.top)/r.height)).toFixed(5))];if(mode==='protect'){setDraftProtect(p=>p.length<60?[...p,pt]:p);return}if(mode==='sam2'){if(!file)return;setDetecting(true);setError('');setMessage('SAM 2 выделяет объект по точке. Первый запуск загружает веса модели.');try{const found=await segmentWithSam2(file,[pt]);if(!found.points||found.points.length<3){setMessage('SAM 2 не смогла сформировать контур. Попробуйте другую точку.');return}const next={...regions,[active]:{...current,points:found.points,enabled:true}};commit(next,protectedPolygons);setMessage(`SAM 2 предложила контур (score ${found.score}). Проверьте и при необходимости исправьте границы.`)}catch(e){setError(e.message)}finally{setDetecting(false)}return}const next={...regions,[active]:{...current,points:current.points.length<60?[...current.points,pt]:current.points,enabled:true}};setRegions(next);setResultUrl('')}
  function normalizedPoint(event){const r=imageRef.current.getBoundingClientRect();return [Number(Math.max(0,Math.min(1,(event.clientX-r.left)/r.width)).toFixed(5)),Number(Math.max(0,Math.min(1,(event.clientY-r.top)/r.height)).toFixed(5))]}
  function startStroke(event){if(mode!=='edit'||resultUrl)return;event.preventDefault();event.currentTarget.setPointerCapture?.(event.pointerId);setDrawing(true);setDraftStroke([normalizedPoint(event)])}
  function moveStroke(event){if(!drawing)return;const pt=normalizedPoint(event);setDraftStroke(p=>p.length<600?[...p,pt]:p)}
  function endStroke(){if(!drawing)return;setDrawing(false);if(draftStroke.length){const next={...regions,[active]:{...current,enabled:true,strokes:[...(current.strokes||[]),{tool:editTool,radius:brushRadius,points:draftStroke}]}};commit(next,protectedPolygons)}setDraftStroke([])}
  function clearDetectedObjects(){setDetectedObjects([])}
  function saveRegion(){commit(regions,protectedPolygons)}
  function finishProtect(){if(draftProtect.length<3){setError('Для защиты объекта отметьте минимум 3 точки.');return}commit(regions,[...protectedPolygons,draftProtect]);setDraftProtect([]);setMode('surface');setError('')}
  async function autoDetect(){if(!file){setError('Сначала загрузите фотографию комнаты.');return;}setDetecting(true);setError('');setMessage('Модель анализирует фото. При первом запуске может потребоваться загрузка весов.');try{const found=await detectRoomSurfaces(file);const pts=found.surfaces?.[active];if(!pts||pts.length<3){setMessage(`Не удалось уверенно найти поверхность «${SURFACES.find(s=>s.id===active).label}». Выделите её вручную.`);return}const next={...regions,[active]:{...current,points:pts,enabled:true}};commit(next,protectedPolygons);setMessage(`Найден примерный контур (${pts.length} точек). Проверьте его и при необходимости поправьте вручную.`)}catch(e){setError(e.message)}finally{setDetecting(false)}}
  async function autoDetectObjects(){if(!file){setError('Сначала загрузите фотографию комнаты.');return;}setDetecting(true);setError('');setMessage('Ищем окна, двери и предметы интерьера…');try{const found=await detectRoomSurfaces(file);const objects=found.protected_objects||[];if(!objects.length){setMessage('Модель не нашла достаточно уверенных объектов. Можно обвести их вручную.');return}const polys=objects.map(o=>o.points).filter(p=>p?.length>=3);commit(regions,[...protectedPolygons,...polys]);setDetectedObjects(objects.map(o=>o.label));setMessage(`Автоматически найдено объектов: ${polys.length}. Проверьте красные контуры — модель может ошибаться.`)}catch(e){setError(e.message)}finally{setDetecting(false)}}
  async function applyAll(){
    const selected=SURFACES.filter(s=>regions[s.id].enabled&&regions[s.id].points.length>=3);
    if(!file||!selected.length){setError('Выделите контур хотя бы одной поверхности.');return}
    setBusy(true);setError('');setStagePreviews([]);
    const stageInfo=[
      {order:'01',title:'Подготовка помещения',description:'Рабочая зона освобождена и защищена. Внешний вид комнаты пока не меняется.',surfaces:[]},
      {order:'02',title:'Подготовка стен',description:'Стены очищены, дефекты подготовлены к исправлению. Это скрытые подготовительные работы.',surfaces:[]},
      {order:'03',title:'Подготовка пола',description:'Основание пола очищено и подготовлено к укладке покрытия.',surfaces:[]},
      {order:'04',title:'Отделка потолка',description:'Показан результат выбранной отделки потолка.',surfaces:['ceiling']},
      {order:'05',title:'Отделка стен',description:'К предыдущему результату добавлено выбранное покрытие стен.',surfaces:['wall']},
      {order:'06',title:'Отделка пола',description:'Добавлено напольное покрытие. Комната постепенно приобретает завершённый вид.',surfaces:['floor']},
      {order:'07',title:'Завершающие работы',description:'Итоговый предварительный вид комнаты после выбранных отделочных работ.',surfaces:[]},
    ];
    const previews=[]; let currentBlob=file; let finalUrl='';
    try{
      for(const stage of stageInfo){
        const stageSurfaces=stage.surfaces.map(id=>selected.find(s=>s.id===id)).filter(Boolean);
        if(stageSurfaces.length){
          const payload=stageSurfaces.map(s=>({surface:s.id,texture:regions[s.id].texture,points:regions[s.id].points,strokes:regions[s.id].strokes||[]}));
          const nextUrl=await applyTexture(currentBlob,payload,protectedPolygons);
          const response=await fetch(nextUrl); currentBlob=await response.blob();
          finalUrl=nextUrl;
        }
        const imageUrl=stage.order==='01'||stage.order==='02'||stage.order==='03'?sourceUrl:(stage.order==='07'?finalUrl:(finalUrl||sourceUrl));
        previews.push({...stage,url:imageUrl||sourceUrl,illustrative:stage.order==='01'||stage.order==='02'||stage.order==='03'});
      }
      if(!finalUrl){finalUrl=URL.createObjectURL(currentBlob)}
      setResultUrl(finalUrl);setResultApproved(true);setStagePreviews(previews);setCompare(50);
      if(onStageImagesChange){
        const toJpegDataUrl=async(url)=>{const img=new Image();img.src=url;await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=reject});const scale=Math.min(1,1400/Math.max(img.naturalWidth,img.naturalHeight));const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/jpeg',0.82)};
        const pdfImages=await Promise.all(previews.map(async stage=>({order:stage.order,title:stage.title,description:stage.description,illustrative:stage.illustrative,image:await toJpegDataUrl(stage.url||sourceUrl)})));
        onStageImagesChange(pdfImages);
      }
      setMessage(`Готово: подготовлен предварительный просмотр отделки. Обработано поверхностей — ${selected.length}. Проверьте границы и защищённые объекты.`);
    }catch(e){if(finalUrl)URL.revokeObjectURL(finalUrl);setError(e.message)}finally{setBusy(false)}
  }
  async function loadMaterials(){try{const all={};for(const s of SURFACES){const rows=await api.materials(s.id);all[s.id]=rows.filter(m=>m.is_active!==false)}setMaterials(all)}catch(e){setError(`Не удалось загрузить материалы для сметы: ${e.message}`)}}
  async function createEstimate(){setEstimateBusy(true);setError('');try{const surfaces=[];for(const s of SURFACES){const area=Number(areas[s.id]);if(area>0){const mat=materials[s.id]?.[0];surfaces.push({surface:s.id,area_m2:area,condition:'unfinished',material_id:mat?.id||null,waste_percent:10})}}if(!surfaces.length)throw new Error('Укажите площадь хотя бы одной поверхности.');const result=await api.estimate({scenario:'partial',room_type:'living_room',surfaces,needs_electrical:false,needs_plumbing:false,include_delivery:false,include_waste_removal:false});setEstimate(result)}catch(e){setError(e.message)}finally{setEstimateBusy(false)}}
  const activeLabel=SURFACES.find(s=>s.id===active)?.label;
  const styleBtn=(active)=>({...styles.btn,borderColor:active?'#315b9a':'#d9dee5',background:active?'#eef4ff':'#fff'});
  return <section style={styles.card}>
    <div style={{display:'flex',justifyContent:'space-between',gap:12,alignItems:'center',flexWrap:'wrap'}}><div><div style={{fontSize:11,letterSpacing:1.2,color:'#738091',fontWeight:700}}>ВИЗУАЛИЗАТОР РЕМОНТА</div><h3 style={{margin:'5px 0'}}>Примерьте отделку на фото</h3><p style={{margin:0,color:'#667085',fontSize:13}}>Выделяйте несколько поверхностей, защищайте предметы и сравнивайте варианты.</p></div><label style={{...styles.btn,background:'#172b4d',color:'#fff',borderColor:'#172b4d'}}>Загрузить фото<input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>chooseFile(e.target.files?.[0])} style={{display:'none'}}/></label></div>
    {sourceUrl&&<>
      <div style={{margin:'18px 0 12px',padding:14,border:'1px solid #e5e9ef',borderRadius:12,background:'#fbfcfe'}}>
        <div style={{fontWeight:700,fontSize:14,marginBottom:9}}>Шаг 1. Какую поверхность меняем?</div>
        <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>{SURFACES.map(s=><button key={s.id} onClick={()=>{setActive(s.id);setMode('surface')}} style={{...styleBtn(active===s.id),padding:'10px 18px'}}>{s.label}{regions[s.id].enabled?' ✓':''}</button>)}</div>
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(220px,1fr))',gap:12,marginTop:14}}>
          <label style={{...styles.label,display:'block'}}>Шаг 2. Материал
            <select value={current.texture} onChange={e=>{setRegions(r=>({...r,[active]:{...r[active],texture:e.target.value}}));setResultUrl('')}} style={{display:'block',width:'100%',marginTop:6,padding:'11px 12px',border:'1px solid #d5dce5',borderRadius:9,background:'#fff',fontSize:14,color:'#172b4d'}}>{SURFACES.find(s=>s.id===active).materials.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select>
          </label>
          <label style={{...styles.label,display:'block'}}>Готовый стиль комнаты
            <select defaultValue="" onChange={e=>{const st=STYLES.find(x=>x.id===e.target.value);if(!st)return;const next={...regions};SURFACES.forEach(s=>{next[s.id]={...next[s.id],texture:st.values[s.id]}});commit(next,protectedPolygons);setMessage(`Применён стиль «${st.name}». Теперь выделите поверхности и примените покрытия.`);e.target.value=''}} style={{display:'block',width:'100%',marginTop:6,padding:'11px 12px',border:'1px solid #d5dce5',borderRadius:9,background:'#fff',fontSize:14,color:'#172b4d'}}><option value="">Выберите стиль…</option>{STYLES.map(st=><option key={st.id} value={st.id}>{st.name}</option>)}</select>
          </label>
        </div>
        <p style={{fontSize:12,color:'#667085',lineHeight:1.5,margin:'10px 0 0'}}>Сначала выберите поверхность и материал. Затем отметьте область на фотографии — можно вручную или с помощью автоматического выделения.</p>
      </div>
      <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:10,flexWrap:'wrap',margin:'12px 0'}}>
        <div><b style={{fontSize:14}}>Шаг 3. Отметьте область на фото</b><div style={{fontSize:12,color:'#667085',marginTop:3}}>Активная поверхность: {activeLabel} · {SURFACES.find(s=>s.id===active).materials.find(m=>m[0]===current.texture)?.[1]}</div></div>
        <div style={{display:'flex',gap:8}}><button style={styles.btn} onClick={undo} disabled={historyIndex<0}>↶ Отменить</button><button style={styles.btn} onClick={redo} disabled={historyIndex>=history.length-1}>↷ Повторить</button></div>
      </div>
      <details style={{border:'1px solid #e5e9ef',borderRadius:10,padding:'11px 13px',margin:'12px 0',background:'#fff'}}>
        <summary style={{cursor:'pointer',fontWeight:650,color:'#344054'}}>Дополнительные инструменты выделения и редактирования</summary>
        <div style={{display:'flex',gap:8,flexWrap:'wrap',alignItems:'center',marginTop:12}}>
          <button type="button" style={styleBtn(mode==='surface')} onClick={()=>{setMode('surface');setMessage('Ручное выделение включено: нажимайте по углам поверхности на фотографии. Каждая точка появится на фото.');setError('')}}>Выделить вручную</button>
          <button type="button" style={styleBtn(mode==='protect')} onClick={()=>{setMode('protect');setDraftProtect([]);setMessage('Защита предмета включена: отметьте на фото минимум 3 точки вокруг предмета, затем нажмите «Сохранить защищённую область».');setError('')}}>Защитить предмет</button>
          <button type="button" style={styleBtn(mode==='edit')} onClick={()=>{setMode('edit');setMessage('Режим кисти включён. Рисуйте по фотографии.')}}>Кисть и ластик</button>
          <button type="button" style={styleBtn(mode==='sam2')} onClick={()=>{setMode('sam2');setMessage('SAM 2: нажмите одну точку внутри объекта на фотографии. Для работы нужны torch, transformers и загруженные веса модели.');setError('')}}>Выделить кликом (экспериментально)</button>
          <button style={styles.btn} disabled={detecting} onClick={autoDetect}>{detecting?'Распознаём…':'Автоматически найти поверхность'}</button>
          <button style={styles.btn} disabled={detecting} onClick={autoDetectObjects}>Найти окна и мебель</button>
        </div>
        {mode==='edit'&&<div style={{display:'flex',gap:8,flexWrap:'wrap',alignItems:'center',marginTop:10}}><button style={styleBtn(editTool==='brush')} onClick={()=>setEditTool('brush')}>Кисть: добавить</button><button style={styleBtn(editTool==='eraser')} onClick={()=>setEditTool('eraser')}>Ластик: убрать</button><label style={styles.label}>Размер кисти <input type="range" min="0.003" max="0.05" step="0.001" value={brushRadius} onChange={e=>setBrushRadius(Number(e.target.value))}/></label><button style={styles.btn} onClick={()=>commit({...regions,[active]:{...current,strokes:[]}},protectedPolygons)}>Очистить правки кистью</button></div>}
        <p style={{fontSize:12,color:'#667085',margin:'10px 0 0'}}>Для ручного выделения нажимайте по углам области на фото. Для защиты предмета обведите его точки. Инструменты кисти доступны после выбора режима «Кисть и ластик».</p>
      </details>
      {!resultUrl?<div style={{position:'relative',maxWidth:780,margin:'0 auto',lineHeight:0,cursor:'crosshair'}}><img ref={imageRef} src={sourceUrl} alt="Исходная комната" onClick={mode==='edit'?undefined:addPoint} onPointerDown={startStroke} onPointerMove={moveStroke} onPointerUp={endStroke} onPointerCancel={endStroke} style={{display:'block',width:'100%',height:'auto',borderRadius:10,touchAction:'none'}}/><svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{position:'absolute',inset:0,width:'100%',height:'100%',pointerEvents:'none'}}>{SURFACES.map(s=>{const pts=regions[s.id].points;const color=s.id==='floor'?'#d18a20':s.id==='wall'?'#2874d0':'#23945f';return <g key={s.id}>{pts.length>2&&<polygon points={pts.map(p=>`${p[0]*100},${p[1]*100}`).join(' ')} fill={s.id==='floor'?'#e0a23b33':s.id==='wall'?'#4387e833':'#40a87833'} stroke={color} strokeWidth=".35" vectorEffect="non-scaling-stroke"/>}{pts.map((p,i)=><circle key={`${s.id}-${i}`} cx={p[0]*100} cy={p[1]*100} r=".75" fill={color} stroke="white" strokeWidth=".25" vectorEffect="non-scaling-stroke"/> )}</g>})}{[...protectedPolygons,...(draftProtect.length?[draftProtect]:[])].map((pts,i)=><g key={`protect-${i}`}>{pts.length>2&&<polygon points={pts.map(p=>`${p[0]*100},${p[1]*100}`).join(' ')} fill="#e5393538" stroke="#d32f2f" strokeWidth=".4" vectorEffect="non-scaling-stroke"/>}{pts.map((p,j)=><circle key={j} cx={p[0]*100} cy={p[1]*100} r=".8" fill="#d32f2f" stroke="white" strokeWidth=".25" vectorEffect="non-scaling-stroke"/> )}</g>)}{(current.strokes||[]).map((st,i)=><polyline key={i} points={st.points.map(p=>`${p[0]*100},${p[1]*100}`).join(' ')} fill="none" stroke={st.tool==='eraser'?'#fff':'#16a34a'} strokeWidth={Math.max(1,st.radius*2000)} strokeLinecap="round" opacity=".75" vectorEffect="non-scaling-stroke"/>)}{draftStroke.length>0&&<polyline points={draftStroke.map(p=>`${p[0]*100},${p[1]*100}`).join(' ')} fill="none" stroke={editTool==='eraser'?'#fff':'#16a34a'} strokeWidth={Math.max(1,brushRadius*2000)} strokeLinecap="round" vectorEffect="non-scaling-stroke"/>}</svg></div>:<div style={{maxWidth:780,margin:'0 auto',position:'relative',overflow:'hidden',borderRadius:10,lineHeight:0}}><img src={resultUrl} alt="Вариант отделки" style={{display:'block',width:'100%',height:'auto'}}/><div style={{position:'absolute',inset:0,width:`${compare}%`,overflow:'hidden',borderRight:'2px solid white'}}><img src={sourceUrl} alt="До ремонта" style={{display:'block',width:`${10000/Math.max(compare,1)}%`,height:'auto',maxWidth:'none'}}/></div><span style={{position:'absolute',left:10,top:10,background:'#172b4dcc',color:'white',padding:'5px 8px',borderRadius:6,fontSize:11}}>До</span><span style={{position:'absolute',right:10,top:10,background:'#172b4dcc',color:'white',padding:'5px 8px',borderRadius:6,fontSize:11}}>После</span></div>}
            {resultUrl&&stagePreviews.length>0&&<div style={{marginTop:24}}><h4 style={{margin:'0 0 6px'}}>Как будет меняться комната по этапам</h4><p style={{...styles.label,margin:'0 0 14px'}}>Выберите этап, чтобы увидеть промежуточный результат. На подготовительных этапах фото остаётся исходным: эти работы обычно не меняют видимые поверхности.</p><div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(220px,1fr))',gap:12}}>{stagePreviews.map(stage=><article key={stage.order} style={{border:'1px solid #e4e8ee',borderRadius:12,overflow:'hidden',background:'#fff'}}><img src={stage.url||sourceUrl} alt={`Визуализация: ${stage.title}`} style={{width:'100%',height:150,objectFit:'cover',display:'block'}}/><div style={{padding:12}}><div style={{fontSize:11,color:'#758195',fontWeight:700}}>ЭТАП {stage.order}</div><b style={{display:'block',margin:'4px 0 6px'}}>{stage.title}</b><p style={{fontSize:12,color:'#667085',lineHeight:1.45,margin:0}}>{stage.description}</p>{stage.illustrative&&<span style={{display:'inline-block',marginTop:8,fontSize:10,color:'#8a641d',background:'#fff6df',padding:'4px 7px',borderRadius:20}}>Без видимого изменения отделки</span>}</div></article>)}</div></div>}
      {!resultUrl?<div style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap',marginTop:12}}><span style={{...styles.label,flex:1}}>{mode==='protect'?`Точек защиты: ${draftProtect.length}. Обведите окно, дверь или предмет.`:`Точек контура: ${current.points.length}. Отмечайте углы поверхности по порядку.`}</span>{mode==='protect'?<><button style={styles.btn} onClick={()=>setDraftProtect(p=>p.slice(0,-1))}>Убрать точку</button><button style={styles.btn} onClick={()=>setDraftProtect([])}>Очистить</button><button style={{...styles.btn,background:'#fff2f2'}} onClick={finishProtect}>Сохранить защищённую область</button></>:<><button style={styles.btn} onClick={()=>setRegions(r=>({...r,[active]:{...r[active],points:r[active].points.slice(0,-1)}}))}>Убрать точку</button><button style={styles.btn} onClick={()=>commit({...regions,[active]:{...current,points:[],enabled:false}},protectedPolygons)}>Очистить контур</button><button style={styles.btn} onClick={saveRegion}>Сохранить контур</button><button style={{...styles.btn,background:'#172b4d',color:'#fff'}} disabled={busy} onClick={applyAll}>{busy?'Обрабатываем…':'Применить текстуры'}</button></>}</div>:<div style={{display:'flex',gap:10,alignItems:'center',flexWrap:'wrap',marginTop:12}}><label style={styles.label}>Сравнение: {compare}%<input type="range" min="0" max="100" value={compare} onChange={e=>setCompare(Number(e.target.value))} style={{display:'block',width:220}}/></label><button style={styles.btn} onClick={()=>setResultUrl('')}>Вернуться к настройке</button><a href={resultUrl} download="smart-renovation-preview.png" style={{...styles.btn,textDecoration:'none',color:'#172b4d'}}>Скачать результат</a></div>}
      {protectedPolygons.length>0&&<p style={{fontSize:12,color:'#a33',margin:'8px 0'}}>Защищено областей: {protectedPolygons.length}. Они останутся без нового покрытия.</p>}
      {message&&<p role="status" style={{fontSize:12,color:'#315b45',background:'#f0f8f2',padding:10,borderRadius:8}}>{message}</p>}
      <div style={{borderTop:'1px solid #edf0f2',marginTop:18,paddingTop:14}}><h4 style={{margin:'0 0 8px'}}>Связать визуализацию со сметой</h4><p style={{...styles.label,marginTop:0}}>Укажите площади поверхностей в м². Сервис рассчитает материалы и работы по данным своей базы. Для каждой поверхности пока берётся первый подходящий материал из каталога.</p><button style={styles.btn} onClick={loadMaterials}>Загрузить материалы из каталога</button><div style={{display:'flex',gap:10,flexWrap:'wrap',margin:'10px 0'}}>{SURFACES.map(s=><label key={s.id} style={styles.label}>{s.label}, м²<input type="number" min="0" step="0.1" value={areas[s.id]} onChange={e=>setAreas(a=>({...a,[s.id]:e.target.value}))} style={{display:'block',width:100,padding:8,border:'1px solid #d9dee5',borderRadius:7}}/></label>)}</div><button style={{...styles.btn,background:'#172b4d',color:'#fff'}} disabled={estimateBusy} onClick={createEstimate}>{estimateBusy?'Считаем…':'Рассчитать предварительную смету'}</button>{estimate&&<div style={{marginTop:12,background:'#f7f9fc',padding:12,borderRadius:9}}><b>Предварительный расчёт</b><p style={{margin:'6px 0'}}>Материалы: —</p><p style={{margin:'6px 0'}}>Работы: —</p><b>Итого: —</b>{estimate.warnings?.length>0&&<ul>{estimate.warnings.map((w,i)=><li key={i} style={{fontSize:12}}>{w}</li>)}</ul>}</div>}</div>
    </>}
    {error&&<p role="alert" style={{color:'#b42318',fontSize:13}}>{error}</p>}
    <p style={{fontSize:12,color:'#7a8492',margin:'14px 0 0'}}>Визуализация показывает предварительное наложение выбранных текстур на фото. Результат не является точным проектным рендером. Смета предварительная.</p>
  </section>;
}
