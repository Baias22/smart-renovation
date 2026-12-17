import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api/client';
import styles from './App.module.css';
import RoomVisualizer from './RoomVisualizer';

const roomIcons = { living_room: '▤', bedroom: '▱', kitchen: '⌂', bathroom: '◌', hallway: '↗', other: '＋' };
const roomDescriptions = { living_room: 'Пространство для отдыха и встреч', bedroom: 'Комната для сна и отдыха', kitchen: 'Рабочая и обеденная зона', bathroom: 'Ванная и санитарная зона', hallway: 'Входная и проходная зона', other: 'Другое помещение' };
const surfaceNames = { wall: 'Стены', floor: 'Пол', ceiling: 'Потолок' };
// Тот же набор визуальных покрытий, который доступен в RoomVisualizer после загрузки фото.
const visualMaterialOptions = {
  floor: [['wood','Дуб натуральный'],['wood-light','Дуб светлый'],['wood-dark','Дуб тёмный'],['herringbone','Паркет ёлочкой'],['tile','Плитка'],['tile-large','Крупная плитка'],['marble','Мрамор'],['terrazzo','Терраццо']],
  wall: [['paint-white','Белая краска'],['paint-beige','Тёплый бежевый'],['paint-sage','Шалфейный'],['paint-blue','Пыльно-голубой'],['wallpaper','Обои полосы'],['wallpaper-floral','Обои с узором'],['wallpaper-linen','Текстильные обои'],['concrete','Декоративный бетон'],['brick','Кирпичная кладка']],
  ceiling: [['ceiling-white','Матовый белый'],['paint-white','Белая краска'],['paint-beige','Тёплый оттенок']],
};
const conditionOptions = [
  { value: 'good', title: 'Хорошее', description: 'Поверхность ровная и прочная. Нет заметных трещин, крупных сколов и отслаивающихся участков. Обычно достаточно очистки, грунтовки и выбранной отделки.', example: 'Например: стены уже ровные и окрашены, пол без повреждений, потолок без осыпающейся отделки.' },
  { value: 'medium', title: 'Среднее', description: 'Есть небольшие дефекты: мелкие трещины, царапины, локальные неровности или отдельные повреждённые места. Потребуется локальный ремонт и подготовка.', example: 'Например: нужно заделать несколько трещин или сколов, местами подшлифовать и выровнять поверхность.' },
  { value: 'poor', title: 'Плохое', description: 'Много заметных дефектов: крупные трещины, сильные неровности, осыпающиеся или отслаивающиеся участки. Может потребоваться удаление старого покрытия и серьёзное выравнивание.', example: 'Например: штукатурка местами отходит, пол имеет выраженные перепады или потолок повреждён.' },
];
const money = (value) => new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 }).format(value || 0) + ' сом';

export default function App() {
  const [rooms, setRooms] = useState([]);
  const [surfaces, setSurfaces] = useState([]);
  const [catalog, setCatalog] = useState([]);
  const [apiStatus, setApiStatus] = useState('checking');
  const [step, setStep] = useState(0);
  const [room, setRoom] = useState('bedroom');
  const [scenario, setScenario] = useState('full_room');
  const [selected, setSelected] = useState(['wall', 'floor', 'ceiling']);
  const [visualMaterials, setVisualMaterials] = useState({ wall: 'paint-white', floor: 'wood', ceiling: 'ceiling-white' });
  const [details, setDetails] = useState({
    wall: { area_m2: '35', condition: 'medium', material_id: '' },
    floor: { area_m2: '16', condition: 'medium', perimeter_m: '16', material_id: '' },
    ceiling: { area_m2: '16', condition: 'medium', material_id: '' },
  });
  const [needsElectrical, setNeedsElectrical] = useState(false);
  const [needsPlumbing, setNeedsPlumbing] = useState(false);
  const [result, setResult] = useState(null);
  const [pdfFile, setPdfFile] = useState(null);
  const [pdfResult, setPdfResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [pdfExporting, setPdfExporting] = useState(false);
  const [stageImages, setStageImages] = useState([]);
  const [error, setError] = useState('');
  const [authUser, setAuthUser] = useState(null);
  const [authEmail, setAuthEmail] = useState('');
  const [authPassword, setAuthPassword] = useState('');
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState('login');
  const [authMessage, setAuthMessage] = useState('');
  const [restored, setRestored] = useState(false);
  const [saveStatus, setSaveStatus] = useState('');
  const saveTimer = useRef(null);

  useEffect(() => {
    Promise.all([api.health(), api.rooms(), api.surfaces(), api.materials()])
      .then(([health, roomData, surfaceData, materialData]) => {
        setApiStatus(health.status === 'ok' ? 'online' : 'offline');
        setRooms(roomData); setSurfaces(surfaceData); setCatalog(materialData);
      })
      .catch((err) => { setApiStatus('offline'); setError(`Не удалось подключиться к Backend: ${err.message}`); });
  }, []);

  async function restoreForUser(user) {
    setAuthUser(user);
    try {
      const response = await api.currentProject();
      const data = response.project?.data;
      if (data) {
        setStep(data.step ?? 0); setRoom(data.room ?? 'bedroom'); setScenario(data.scenario ?? 'full_room');
        setSelected(data.selected ?? ['wall', 'floor', 'ceiling']);
        if (data.details) setDetails(data.details);
        setNeedsElectrical(Boolean(data.needsElectrical)); setNeedsPlumbing(Boolean(data.needsPlumbing));
        setResult(data.result ?? null);
      }
      setAuthMessage(data ? 'Ваш проект восстановлен.' : 'Аккаунт готов. Начните проект — он будет сохраняться автоматически.');
    } catch (err) { setAuthMessage(err.message); }
    finally { setRestored(true); }
  }

  useEffect(() => {
    const token = localStorage.getItem('sr_token');
    if (!token) { setRestored(true); return; }
    api.me().then(({ user }) => restoreForUser(user)).catch(() => { localStorage.removeItem('sr_token'); setRestored(true); });
  }, []);

  useEffect(() => {
    if (!authUser || !restored) return;
    clearTimeout(saveTimer.current);
    setSaveStatus('Сохранение…');
    saveTimer.current = setTimeout(async () => {
      try {
        await api.saveProject({ step, room, scenario, selected, details, needsElectrical, needsPlumbing, result });
        setSaveStatus('Все изменения сохранены');
      } catch (err) { setSaveStatus(`Не удалось сохранить: ${err.message}`); }
    }, 700);
    return () => clearTimeout(saveTimer.current);
  }, [authUser, restored, step, room, scenario, selected, details, needsElectrical, needsPlumbing, result]);

  async function handleAuthSubmit(event) {
    event.preventDefault(); setAuthMessage('');
    try {
      const response = authMode === 'register'
        ? await api.register(authEmail, authPassword)
        : await api.login(authEmail, authPassword);
      localStorage.setItem('sr_token', response.token);
      await restoreForUser(response.user);
      setAuthOpen(false); setAuthPassword('');
    } catch (err) { setAuthMessage(err.message); }
  }

  async function handleLogout() {
    try { await api.logout(); } catch { /* token is cleared locally even if the session expired */ }
    localStorage.removeItem('sr_token'); setAuthUser(null); setRestored(false); setSaveStatus('');
    setStep(0); setRoom('bedroom'); setScenario('full_room'); setSelected(['wall', 'floor', 'ceiling']);
    setDetails({ wall: { area_m2: '35', condition: 'medium', material_id: '' }, floor: { area_m2: '16', condition: 'medium', perimeter_m: '16', material_id: '' }, ceiling: { area_m2: '16', condition: 'medium', material_id: '' } });
    setNeedsElectrical(false); setNeedsPlumbing(false); setResult(null); setAuthMessage('Вы вышли из аккаунта.');
  }

  const roomLabel = rooms.find((item) => item.code === room)?.name || room;
  const chosenSurfaces = useMemo(() => selected.map((key) => ({ key, ...(details[key] || {}) })), [selected, details]);

  function toggleSurface(key) {
    setSelected((current) => current.includes(key) ? current.filter((x) => x !== key) : [...current, key]);
  }
  function updateDetail(key, field, value) {
    setDetails((current) => ({ ...current, [key]: { ...current[key], [field]: value } }));
  }
  function changeScenario(value) {
    setScenario(value);
    if (value === 'full_room') setSelected(['wall', 'floor', 'ceiling']);
  }
  async function submitPdfCheck() {
    if (!pdfFile) { setError('Сначала выберите PDF-файл сметы.'); return; }
    if (!/\.(pdf|jpe?g|png|webp)$/i.test(pdfFile.name)) {
      setError('Поддерживаются PDF, JPG, PNG и WEBP.'); return;
    }
    if (pdfFile.size > 10 * 1024 * 1024) {
      setError('Размер PDF не должен превышать 10 МБ.'); return;
    }
    setError(''); setLoading(true);
    try { setPdfResult(await api.checkEstimate(pdfFile, room, selected.length ? details[selected[0]].area_m2 : '')); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  async function downloadPlanPdf() {
    if (!result) return;
    setPdfExporting(true); setError('');
    try {
      const blob = await api.exportPdf({ ...result, room_type: roomLabel, stage_images: stageImages });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = url; link.download = 'smart-renovation-plan.pdf';
      document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
    } catch (err) { setError(`Не удалось скачать PDF: ${err.message}`); }
    finally { setPdfExporting(false); }
  }

  async function submitEstimate() {
    if (selected.length === 0) { setError('Выберите хотя бы одну поверхность.'); return; }
    for (const surface of selected) {
      const item = details[surface];
      if (!Number.isFinite(Number(item.area_m2)) || Number(item.area_m2) <= 0) {
        setError(`Укажите корректную площадь для поверхности «${surfaceNames[surface]}».`); return;
      }
      if (surface === 'floor' && item.perimeter_m && (!Number.isFinite(Number(item.perimeter_m)) || Number(item.perimeter_m) <= 0)) {
        setError('Укажите корректный периметр комнаты или оставьте поле пустым.'); return;
      }
      if (!item.condition) {
        setError(`Выберите состояние поверхности «${surfaceNames[surface]}».`); return;
      }
      if (item.condition !== 'good' && !item.material_id) {
        setError(`Выберите отделочный материал для поверхности «${surfaceNames[surface]}», чтобы рассчитать количество и стоимость.`); return;
      }
    }
    setError(''); setLoading(true);
    try {
      const body = {
        scenario, room_type: room,
        surfaces: selected.map((surface) => {
          const item = details[surface];
          const entry = { surface, area_m2: Number(item.area_m2), condition: item.condition, material_id: item.material_id ? Number(item.material_id) : null };
          if (surface === 'floor' && item.perimeter_m) entry.perimeter_m = Number(item.perimeter_m);
          return entry;
        }),
        needs_electrical: needsElectrical,
        needs_plumbing: needsPlumbing,
      };
      const data = await api.estimate(body);
      setResult(data); setStep(4);
    } catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }

  const steps = ['Комната', 'Тип ремонта', 'Параметры и материалы', 'Результат'];
  const next = () => { setError(''); setStep((s) => Math.min(4, s + 1)); };
  const back = () => { setError(''); setStep((s) => Math.max(0, s - 1)); };

  return <div className={styles.app}>
    <header className={styles.header}>
      <a className={styles.brand} href="#top" onClick={() => setStep(0)}><span className={styles.brandMark}>S</span><span>smart<span className={styles.brandAccent}>renovation</span></span></a>
      <div className={styles.headerRight}>
        <span className={`${styles.statusDot} ${apiStatus === 'online' ? styles.online : ''}`} />{apiStatus === 'online' ? 'Сервис подключён' : apiStatus === 'checking' ? 'Подключение…' : 'Backend недоступен'}
        {authUser ? <><span style={{marginLeft:16,fontSize:12}}>{authUser.email}</span><button className={styles.textButton} onClick={handleLogout}>Выйти</button></> : <button className={styles.textButton} onClick={() => { setAuthOpen(v => !v); setAuthMessage(''); }}>{authOpen ? 'Закрыть' : 'Войти / Регистрация'}</button>}
      </div>
    </header>
    {authOpen && !authUser && <section style={{maxWidth:520,margin:'16px auto',padding:20,background:'#fff',border:'1px solid #e5e7eb',borderRadius:14}}>
      <h3 style={{marginTop:0}}>{authMode === 'login' ? 'Вход в аккаунт' : 'Создать аккаунт'}</h3>
      <form onSubmit={handleAuthSubmit} style={{display:'grid',gap:10}}>
        <input type="email" required placeholder="Email" value={authEmail} onChange={e=>setAuthEmail(e.target.value)} style={{padding:12,border:'1px solid #d1d5db',borderRadius:8}} />
        <input type="password" required minLength={8} placeholder="Пароль (минимум 8 символов)" value={authPassword} onChange={e=>setAuthPassword(e.target.value)} style={{padding:12,border:'1px solid #d1d5db',borderRadius:8}} />
        <button className={styles.primaryButton} type="submit">{authMode === 'login' ? 'Войти' : 'Зарегистрироваться'}</button>
      </form>
      <button className={styles.textButton} onClick={()=>{setAuthMode(authMode==='login'?'register':'login');setAuthMessage('');}}>{authMode==='login'?'Нет аккаунта? Зарегистрироваться':'Уже есть аккаунт? Войти'}</button>
      {authMessage && <p role="status">{authMessage}</p>}
    </section>}
    {authUser && <div style={{textAlign:'right',maxWidth:1200,margin:'8px auto',fontSize:12,color:'#64748b'}}>{saveStatus || authMessage}</div>}

    <main id="top" className={styles.main}>
      {step === 0 ? <section className={styles.hero}>
        <div className={styles.heroCopy}>
          <div className={styles.eyebrow}><span /> ПЛАНИРУЙТЕ РЕМОНТ УВЕРЕННО</div>
          <h1>Ремонт начинается<br/><em>с понятного плана.</em></h1>
          <p className={styles.heroText}>Выберите комнату, укажите поверхности и материалы — Smart Renovation составит последовательность работ и предварительную смету.</p>
          <button className={styles.primaryButton} onClick={next} disabled={apiStatus !== 'online'}>Начать планирование <span>→</span></button>
          <div className={styles.heroNote}>Просто. Поэтапно. Без лишних догадок.</div>
          <div className={styles.heroSteps} aria-label="Как это работает">
            <div><span>01</span><b>Выберите комнату</b><small>Укажите тип помещения и объём ремонта</small></div>
            <div><span>02</span><b>Введите параметры</b><small>Площади, состояние и материалы</small></div>
            <div><span>03</span><b>Получите план</b><small>Этапы, список покупок и бюджет</small></div>
          </div>
          <button className={styles.heroSecondary} onClick={() => { setError(''); setPdfResult(null); setStep(5); }}>Уже есть смета от мастера? Проверить PDF →</button>
        </div>
        <div className={styles.heroVisual}>
          <div className={styles.visualLabel}>ВАШ РЕМОНТ — ПО ПЛАНУ</div>
          <div className={styles.roomIllustration}><div className={styles.window}><i/><i/><i/><i/></div><div className={styles.wallArt}/><div className={styles.floorLine}/><div className={styles.plant}>♧</div><div className={styles.sofa}><b/><i/><i/></div><div className={styles.rug}/></div>
          <div className={styles.floatingCard}><span className={styles.checkIcon}>✓</span><div><b>План готов</b><small>Этапы и список материалов</small></div></div>
        </div>
      </section> : step === 5 ? <section className={styles.panel}>
        <button className={styles.textButton} onClick={() => { setStep(0); setError(''); }}>← На главную</button>
        <div className={styles.stepEyebrow}>ДОПОЛНИТЕЛЬНАЯ ВОЗМОЖНОСТЬ</div>
        <h2>Проверка сметы мастера</h2>
        <p className={styles.muted}>Загрузите PDF или фотографию сметы. Сервис извлечёт текст из PDF, распознает сканы и фотографии, проверит арифметику строк и отметит разделы, которые стоит уточнить.</p>
        {!pdfResult ? <div className={styles.pdfUpload}>
          <label className={styles.pdfDrop}>
            <span>↑</span><b>{pdfFile ? pdfFile.name : 'Выберите PDF или фото сметы'}</b>
            <small>PDF, JPG, PNG или WEBP · до 10 МБ · до 20 страниц в PDF</small>
            <input type="file" accept="application/pdf,.pdf,image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" onChange={(e) => { setPdfFile(e.target.files?.[0] || null); setPdfResult(null); setError(''); }}/>
          </label>
          <button className={styles.primaryButton} onClick={submitPdfCheck} disabled={loading || !pdfFile}>{loading ? 'Проверяем…' : 'Проверить смету'} <span>→</span></button>
          <div className={styles.pdfHint}>Поддерживаются обычные PDF, сканированные PDF и фотографии JPG/PNG/WEBP. Для OCR на компьютере должен быть установлен Tesseract с языками Russian и English.</div>
        </div> : <div className={styles.pdfResults}>
          {(() => {
            const analysis = pdfResult.analysis || {};
            const items = analysis.line_items || [];
            const issues = analysis.arithmetic_issues || [];
            const missing = analysis.possibly_missing_sections || [];
            const sectionLabels = { demolition: 'Демонтаж', electrical: 'Электрика', plumbing: 'Сантехника', rough_materials: 'Черновые работы', finish_materials: 'Чистовые материалы', waste_removal: 'Вывоз мусора', delivery: 'Доставка' };
            return <>
              <div className={styles.pdfSummary}>
                <div><b>Документ обработан</b><small>{pdfResult.filename}</small></div>
                <span>{items.length} {items.length === 1 ? 'позиция' : 'позиций'} найдено</span>
              </div>
              <div className={styles.pdfMetricGrid}>
                <div className={styles.pdfMetric}><small>Распознано позиций</small><b>{items.length}</b></div>
                <div className={styles.pdfMetric}><small>Арифметические ошибки</small><b className={issues.length ? styles.metricWarning : ''}>{issues.length}</b></div>
                <div className={styles.pdfMetric}><small>Итог в документе</small><b>{analysis.declared_total_kgs == null ? 'Не найден' : money(analysis.declared_total_kgs)}</b></div>
              </div>
              {issues.length > 0 ? <div className={styles.warningCard}>
                <b>Обнаружены возможные арифметические расхождения</b>
                {issues.map((issue, i) => <p key={i}>Строка {issue.line}: {issue.description}. Указано {money(issue.shown_total)}, расчёт по количеству и цене — {money(issue.calculated_total)} (разница {money(Math.abs(issue.difference))}).</p>)}
              </div> : <div className={styles.successNote}>В распознанных строках арифметические расхождения не обнаружены. Это не подтверждает рыночную обоснованность цен.</div>}
              <div className={styles.resultCard}>
                <h3>Позиции из сметы</h3>
                {items.length ? <div className={styles.pdfTableWrap}><table className={styles.pdfTable}>
                  <thead><tr><th>Позиция</th><th>Кол-во</th><th>Цена за ед.</th><th>Сумма</th><th>Проверка</th></tr></thead>
                  <tbody>{items.map((item, i) => <tr key={`${item.line}-${i}`}>
                    <td>{item.description}<small>Строка {item.line}</small></td>
                    <td>{item.quantity}</td><td>{money(item.unit_price)}</td><td>{money(item.line_total)}</td>
                    <td><span className={`${styles.pdfStatus} ${item.arithmetic_matches ? styles.pdfStatusOk : styles.pdfStatusBad}`}>{item.arithmetic_matches ? 'Сходится' : 'Проверить'}</span></td>
                  </tr>)}</tbody>
                </table></div> : <p className={styles.muted}>Не удалось уверенно распознать строки с количеством, ценой и суммой.</p>}
                {analysis.declared_total_kgs != null && <p className={styles.pdfTotal}>Сумма распознанных строк: <b>{money(analysis.parsed_line_totals_sum)}</b> · Итог в документе: <b>{money(analysis.declared_total_kgs)}</b></p>}
              </div>
              <div className={styles.resultCard}>
                <h3>Разделы, найденные в документе</h3>
                <div className={styles.pdfTags}>{(analysis.detected_sections || []).length ? analysis.detected_sections.map((code) => <span className={styles.pdfTag} key={code}>✓ {sectionLabels[code] || code}</span>) : <span className={styles.muted}>Не удалось определить разделы.</span>}</div>
                {missing.length > 0 && <><h3 className={styles.pdfSubheading}>Разделы, которые стоит уточнить</h3><p className={styles.muted}>Это не означает, что все эти работы обязательно нужны. Уточните применимость у мастера.</p><div className={styles.pdfTags}>{missing.map((code) => <span className={styles.pdfTagMuted} key={code}>{sectionLabels[code] || code}</span>)}</div></>}
              </div>
              {(analysis.questions_for_contractor || []).length > 0 && <div className={styles.warningCard}><b>Вопросы для мастера</b>{analysis.questions_for_contractor.map((q, i) => <p key={i}>{i + 1}. {q}</p>)}</div>}
              <details className={styles.rawPdf}><summary>Показать извлечённый текст документа</summary><pre>{pdfResult.raw_text || 'Текст не возвращён.'}</pre></details>
              <p className={styles.pdfDisclaimer}>{analysis.note || 'Автоматическая проверка предварительная.'} Тип файла: {pdfResult.source_type === 'image' ? 'фотография' : 'PDF'} · страниц: {pdfResult.page_count || 1} · страниц распознано через OCR: {pdfResult.ocr_pages || 0}. Сравнение с рыночными ценами пока не подключено.</p>
              <button className={styles.secondaryButton} onClick={() => { setPdfResult(null); setPdfFile(null); setError(''); }}>Проверить другой файл</button>
            </>;
          })()}
        </div>}
        {error && <div className={styles.errorBox}>{error}</div>}
      </section> : <>
        <div className={styles.workflowHead}><div><div className={styles.eyebrow}>ВАШ ПЛАН РЕМОНТА</div><h1 className={styles.pageTitle}>{step === 4 ? 'Ваш план готов' : 'Давайте спланируем ремонт'}</h1></div><button className={styles.textButton} onClick={() => { setStep(0); setResult(null); }}>На главную ↗</button></div>
        <div className={styles.progress} aria-label="Этапы планирования">{steps.map((label, index) => { const currentIndex = Math.min(Math.max(step - 1, 0), steps.length - 1); const completed = index < currentIndex; const current = index === currentIndex; return <div key={label} aria-current={current ? 'step' : undefined} className={`${styles.progressItem} ${completed ? styles.progressActive : ''} ${current ? styles.progressCurrent : ''}`}><span>{completed ? '✓' : index + 1}</span><small>{label}</small></div>; })}</div>
        <div className={styles.workflowTip}><span>ⓘ</span><p>{step === 1 ? 'Сначала выберите помещение. На следующем шаге укажите, ремонтируете ли вы его целиком или частично.' : step === 2 ? 'Выберите поверхности, которые хотите обновить. Для полного ремонта уже выбраны стены, пол и потолок.' : step === 3 ? 'Заполните площадь, состояние и материал для каждой поверхности. Чем точнее данные, тем полезнее будет предварительная смета.' : 'Проверьте этапы, материалы и ориентировочную стоимость. При необходимости вернитесь и измените параметры.'}</p></div>

        {step === 1 && <section className={styles.panel}><div className={styles.sectionHeading}><div><div className={styles.stepEyebrow}>ШАГ 01</div><h2>Какую комнату ремонтируем?</h2><p>Выберите помещение, для которого хотите составить план.</p></div></div><div className={styles.roomGrid}>{rooms.map((item) => <button key={item.code} onClick={() => setRoom(item.code)} className={`${styles.roomCard} ${room === item.code ? styles.selectedCard : ''}`}><span className={styles.roomIcon}>{roomIcons[item.code] || '⌂'}</span><b>{item.name}</b><small>{roomDescriptions[item.code]}</small>{room === item.code && <span className={styles.cardCheck}>✓</span>}</button>)}</div></section>}

        {step === 2 && <section className={styles.panel}><div className={styles.stepEyebrow}>ШАГ 02</div><h2>Какой ремонт планируете?</h2><p className={styles.muted}>Можно отремонтировать всю комнату или только выбранные поверхности.</p><div className={styles.choiceGrid}><button className={`${styles.choiceCard} ${scenario === 'full_room' ? styles.selectedCard : ''}`} onClick={() => changeScenario('full_room')}><span className={styles.choiceIcon}>⌂</span><b>Полный ремонт</b><small>План работ для всей комнаты: стены, пол и потолок.</small></button><button className={`${styles.choiceCard} ${scenario === 'partial' ? styles.selectedCard : ''}`} onClick={() => changeScenario('partial')}><span className={styles.choiceIcon}>▧</span><b>Частичный ремонт</b><small>Выберите только те поверхности, которые хотите обновить.</small></button></div>{scenario === 'partial' && <div className={styles.surfacePicker}><h3>Какие поверхности ремонтируем?</h3><div className={styles.surfaceOptions}>{surfaces.map((item) => <label key={item.code} className={`${styles.surfaceOption} ${selected.includes(item.code) ? styles.surfaceChosen : ''}`}><input type="checkbox" checked={selected.includes(item.code)} onChange={() => toggleSurface(item.code)}/><span>{surfaceNames[item.code]}</span><small>{item.unit}</small></label>)}</div></div>}</section>}

        {step === 3 && <section className={styles.panel}><div className={styles.stepEyebrow}>ШАГ 03–04</div><h2>Параметры и материалы</h2><p className={styles.muted}>Укажите площадь каждой поверхности и выберите отделочный материал. Цены — ориентиры по открытым прайсам Бишкека; перед покупкой уточните стоимость и наличие у продавца.</p><div className={styles.surfaceForms}>{chosenSurfaces.map(({ key, ...item }) => <div className={styles.surfaceForm} key={key}><div className={styles.surfaceFormTitle}><span className={styles.surfaceBadge}>{key === 'wall' ? '▤' : key === 'floor' ? '▱' : '▰'}</span><div><b>{surfaceNames[key]}</b><small>Площадь и состояние поверхности</small></div></div><div className={styles.conditionBlock}><b>В каком состоянии поверхность сейчас?</b><p>Выберите вариант, который лучше всего описывает большую часть этой поверхности. Если сомневаетесь, ориентируйтесь на примеры ниже.</p><div className={styles.conditionOptions}>{conditionOptions.map((option) => <button type="button" key={option.value} className={`${styles.conditionOption} ${item.condition === option.value ? styles.conditionSelected : ''}`} onClick={() => updateDetail(key, 'condition', option.value)}><span className={styles.conditionOptionHead}><strong>{option.title}</strong>{item.condition === option.value && <i>Выбрано</i>}</span><span>{option.description}</span><small>{option.example}</small></button>)}</div></div><div className={styles.fieldGrid}><label>Площадь, м²<input type="number" min="0.1" step="0.1" value={item.area_m2} onChange={(e) => updateDetail(key, 'area_m2', e.target.value)}/></label>{key === 'floor' && <label>Периметр комнаты, м<input type="number" min="0.1" step="0.1" placeholder="Например, 16" value={item.perimeter_m || ''} onChange={(e) => updateDetail(key, 'perimeter_m', e.target.value)}/><small>Нужен для расчёта плинтуса</small></label>}<label className={styles.materialField}>Вариант покрытия (как в выборе после загрузки фото)<select value={visualMaterials[key] || visualMaterialOptions[key]?.[0]?.[0] || ''} onChange={(e) => setVisualMaterials((current) => ({ ...current, [key]: e.target.value }))}>{(visualMaterialOptions[key] || []).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label><label className={styles.materialField}>Материал для расчёта сметы<select value={item.material_id} onChange={(e) => updateDetail(key, 'material_id', e.target.value)}><option value="">Выберите материал</option>{catalog.filter((m) => !m.compatible_surface || m.compatible_surface === key).map((m) => <option key={m.id} value={m.id}>{m.name} · {{ finish: 'отделка', base: 'подготовка', auxiliary: 'вспомогательный' }[m.category] || 'материал'} · {m.price_kgs == null ? 'цена не указана' : `${money(m.price_kgs)} / ${m.unit}`}</option>)}</select></label></div></div>)}</div><div className={styles.extraOptions}><label><input type="checkbox" checked={needsElectrical} onChange={(e) => setNeedsElectrical(e.target.checked)}/> Нужны электрические работы</label><label><input type="checkbox" checked={needsPlumbing} onChange={(e) => setNeedsPlumbing(e.target.checked)}/> Нужны сантехнические работы</label></div></section>}

        {step === 4 && result && <><RoomVisualizer onStageImagesChange={setStageImages} /><section className={styles.results}><div className={styles.resultIntro}><div><div className={styles.stepEyebrow}>ПРЕДВАРИТЕЛЬНЫЙ РЕЗУЛЬТАТ</div><h2>{roomLabel}: план ремонта</h2><p>{result.scenario === 'full_room' ? 'Полный ремонт' : 'Частичный ремонт'} · {result.plan.length} этапов</p></div><div style={{display:"flex",gap:10,alignItems:"center",flexWrap:"wrap"}}><span className={styles.demoPill}>Цены Бишкека · ориентировочно</span><button className={styles.primaryButton} onClick={downloadPlanPdf} disabled={pdfExporting}>{pdfExporting ? "Готовим PDF…" : "↓ Скачать план в PDF"}</button></div></div><div className={styles.resultGrid}><div className={styles.resultMain}><div className={styles.resultCard}><h3>Этапы ремонта</h3><div className={styles.timeline}>{result.plan.map((stage) => <div className={styles.timelineItem} key={`${stage.order}-${stage.code}`}><span className={styles.timelineNumber}>{String(stage.order).padStart(2, '0')}</span><div className={styles.timelineContent}><b>{stage.title}</b><p>{stage.description}</p>{stage.actions?.length > 0 && <ul>{stage.actions.map((action) => <li key={action}>{action}</li>)}</ul>}</div></div>)}</div></div><div className={styles.resultCard}><h3>Список материалов</h3>{result.purchase_list.length ? <div className={styles.purchaseList}>{result.purchase_list.map((item, index) => <div className={styles.purchaseRow} key={`${item.material_id}-${index}`}><div><b>{item.name}</b><small>{surfaceNames[item.surface] || item.surface} · {item.role === 'main_material' ? 'Основной материал' : 'Дополнительный материал'}</small></div><div className={styles.purchaseAmount}><b>{item.purchase_quantity == null ? 'Нужны данные' : `${item.purchase_quantity} ${item.unit}`}</b><small>{item.estimated_total_kgs == null ? 'Стоимость не рассчитана' : money(item.estimated_total_kgs)}</small><small>{item.required_base_quantity != null ? `Расход: ${item.required_base_quantity} ${item.required_base_unit || ''} · к покупке: ${item.purchase_quantity} ${item.unit}` : item.needed_quantity == null ? (item.note || 'Нужны дополнительные данные') : `Расчётно: ${item.needed_quantity} ${item.unit}`} {item.coats > 1 ? `· ${item.coats} слоя` : ''} · запас ${item.waste_percent}%</small>{item.assumptions?.length > 0 && <small className={styles.muted}>{item.assumptions.join(' ')}</small>}</div></div>)}</div> : <p className={styles.muted}>Материалы не выбраны. Вернитесь к параметрам, чтобы добавить их.</p>}</div><div className={styles.resultCard}><h3>Источники цен</h3><p className={styles.muted}>Цены взяты из открытых каталогов, прайс-листов и объявлений. Нажмите на сайт, чтобы проверить актуальную информацию.</p>{[...new Map([...(result.purchase_list || []), ...(result.costs.labor.items || [])].filter(x => x.source).map(x => [x.source, x])).values()].map((source, index) => <div key={`${source.source}-${index}`} style={{padding:"9px 0",borderBottom:"1px solid #edf0f4"}}><b style={{fontSize:13}}>{source.source.split(/[,:—]/)[0]}</b><div style={{fontSize:12,color:"#667085",marginTop:3}}>{source.source}</div>{source.source_url && <a href={source.source_url} target="_blank" rel="noreferrer" style={{fontSize:12,color:"#315ea8"}}>Открыть сайт ↗</a>}<small style={{display:"block",color:"#8992a3",marginTop:3}}>Дата проверки: {source.price_date || "не указана"}</small></div>)}</div></div><aside className={styles.resultSide}><div className={styles.costCard}><div className={styles.stepEyebrow}>ПРЕДВАРИТЕЛЬНАЯ СМЕТА</div><h3>Ориентировочная стоимость</h3><div className={styles.costRange}><b>{money(result.costs.total.total_kgs)}</b></div><small>Ориентировочная оценка по максимальным тарифам работ</small><div className={styles.costBreakdown}><div><span>Материалы</span><b>{money(result.costs.materials.total_kgs)}</b></div><div><span>Работы</span><b>{money(result.costs.labor.total_kgs)}</b></div></div><div className={styles.incompleteNote}>{result.costs.total.is_complete ? 'Расчёт сформирован по выбранным данным.' : 'Расчёт неполный: проверьте предупреждения и недостающие данные.'}</div></div>{result.warnings?.length > 0 && <div className={styles.warningCard}><b>Обратите внимание</b>{result.warnings.map((warning, i) => <p key={i}>{warning}</p>)}</div>}<button className={styles.secondaryButton} onClick={() => { setResult(null); setStep(3); }}>Изменить параметры</button><button className={styles.primaryButton} onClick={() => { setResult(null); setStep(0); }}>Новый расчёт <span>→</span></button></aside></div></section></>}

        {error && <div className={styles.errorBox}>{error}</div>}
        {step < 4 && <div className={styles.navigation}><button className={styles.backButton} onClick={back} disabled={step === 1}>← Назад</button><div className={styles.navigationHint}>Шаг {step} из 4</div>{step === 3 ? <button className={styles.primaryButton} onClick={submitEstimate} disabled={loading || selected.length === 0}>{loading ? 'Рассчитываем…' : 'Составить план'} <span>→</span></button> : <button className={styles.primaryButton} onClick={next} disabled={step === 2 && scenario === 'partial' && selected.length === 0}>Продолжить <span>→</span></button>}</div>}
      </>}
    </main>
    <footer className={styles.footer}><span>© 2026 Smart Renovation</span><span>Планируйте ремонт с ясностью.</span></footer>
  </div>;
}
