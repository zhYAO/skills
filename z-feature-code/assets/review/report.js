'use strict'

const data = JSON.parse(document.querySelector('#evidence').textContent)
const main = document.querySelector('main')
const originals = document.body.dataset.page === 'originals'
const pageName = originals ? '原稿对照' : '需求核对'
document.title = data.title + ' · ' + pageName

/** 清单中的文案只作纯文本显示，包括从接口复制的报错和特殊符号。 */
function text(value) {
  return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

/** 按清单顺序保留首次出现的分组。 */
function groups(rows) {
  return [...new Set(rows.map(row => row.group))]
}

/** key 对应内嵌图片。缺图时显示具体缺口，不借用其他场景的图。 */
function picture(key, label) {
  return key
    ? `<img data-key="${key}" alt="${text(label)}">`
    : `<p class="missing">${text(label)}暂缺</p>`
}

/** 从图片表还原当前区域的图片，避免把同一幅长图反复写入文件。 */
function loadImages(root) {
  for (const image of root.querySelectorAll('img[data-key]')) {
    image.src = data.images[image.dataset.key]
  }
}

/** counts 是当前报告的全量统计，切换筛选条件时保持不变。 */
function header(counts) {
  return `<header><div class="wrap mast">
    <div><div class="kicker">Z-FEATURE-CODE <span>/</span> ${pageName}</div>
    <h1>${text(data.title)}</h1><p>${text(data.scope)}</p></div>
    <div class="totals">${counts.map(([label, n]) =>
      `<div><strong>${n}</strong>${label}</div>`).join('')}</div>
  </div></header>`
}

/** ref.focus 是相对于整张原稿的百分比。折叠只改变视窗，展开时保留原图比例。 */
function showReferences() {
  const refs = data.references
  const sections = groups(refs)
  main.innerHTML = header([['对照项', refs.length], ['有原稿', refs.filter(r => r.image).length]]) +
    `<div class="wrap">
    <nav>${sections.map((group, i) => `<a href="#group-${i}">${text(group)}</a>`).join('')}</nav>
    ${sections.map((group, i) => `<section id="group-${i}"><h2>${text(group)}</h2><div class="cards">
      ${refs.filter(r => r.group === group).map(ref => `<article class="card">
        <h3><code>${ref.id}</code> ${text(ref.title)}</h3><p>${text(ref.rule)}</p>
        <p class="source">${text(ref.source)}</p>
        ${ref.image ? `<details data-id="${ref.id}"><summary>
          <div class="focus">${picture(ref.image, ref.title)}</div>
          <span class="expand">查看完整原稿 ↓</span><span class="fold">收起原稿 ↑</span>
        </summary>${picture(ref.image, ref.title)}</details>` : picture('', '原稿')}
      </article>`).join('')}
    </div></section>`).join('')}</div>`

  for (const card of main.querySelectorAll('details')) {
    const [x, y, w, h] = refs.find(r => r.id === card.dataset.id).focus
    const frame = card.querySelector('.focus')
    const img = frame.querySelector('img')
    img.style.width = 10000 / w + '%'
    img.style.transform = `translate(-${x}%, -${y}%)`
    img.onload = () => { frame.style.aspectRatio = (img.naturalWidth * w) / (img.naturalHeight * h) }
  }
  loadImages(main)
}

/** status 是最新一轮的结论。复现截图不单独计入用例数。 */
function badge(status, retested = false) {
  const tone = status === '通过' ? 'ok' : status === '未通过' ? 'fail' : 'pending'
  const prefix = retested && (status === '通过' || status === '未通过') ? '复测' : ''
  return `<span class="badge ${tone}">${prefix}${status}</span>`
}

/** 让两张图共用同一个滚动区，长页不必分别拖动。偏移和透明度只作用于叠图层。 */
function bindOverlay(panel) {
  const layer = panel.querySelector('.layer')
  if (!layer) return
  const alpha = panel.querySelector('#alpha')
  const offset = panel.querySelector('#offset')
  function update() {
    layer.style.opacity = Number(alpha.value) / 100
    layer.style.transform = `translateY(${offset.value}px)`
    panel.querySelector('#percent').textContent = alpha.value + '%'
    panel.querySelector('#distance').textContent = offset.value + ' px'
  }
  alpha.oninput = offset.oninput = update
  panel.querySelector('#reset').onclick = () => {
    alpha.value = offset.value = 0
    update()
  }
  update()
}

/** c 为核对项，prior 指定是否查看修复前的现场。旧图只展示当时的实测说明。 */
function displayCase(c, prior) {
  const ref = data.references.find(r => r.id === c.ref)
  const shot = prior ? c.before : c
  const panel = main.querySelector('#comparison')
  const label = prior ? '修复前' : c.before ? '复测' : '实测'
  const canLayer = ref.image && shot.image
  panel.innerHTML = `
    <div class="line"><h2><code>${c.id}</code> ${text(c.title)}</h2>
      ${c.before ? `<div class="switch"><button id="prior" aria-pressed="${prior}">修复前</button>
        <button id="latest" aria-pressed="${!prior}">复测</button></div>` : badge(c.status)}
    </div>
    <p class="env">${text(shot.environment)}</p>
    <div class="image-labels"><strong>原稿 · ${ref.id}</strong><strong>${label}
      ${prior || !c.before ? '' : badge(c.status)}</strong></div>
    <div class="jumps" hidden><span>同步查看</span>
      <button data-to="0">顶部</button><button data-to="0.5">中段</button><button data-to="1">底部</button>
    </div>
    <div class="strip" tabindex="0" aria-label="并排对照，可向下滚动">
      <div>${picture(ref.image, '原稿')}</div>
      <div>${picture(shot.image, label + '截图')}${canLayer ?
        `<div class="layer" aria-hidden="true">${picture(ref.image, '原稿叠图')}</div>` : ''}</div>
    </div>
    ${canLayer ? `<div class="align">
      <label>原稿叠加 <output id="percent" for="alpha"></output>
        <input id="alpha" type="range" min="0" max="100" step="5" value="0"></label>
      <label>垂直偏移 <output id="distance" for="offset"></output>
        <input id="offset" type="range" min="-120" max="120" value="0"></label>
      <button id="reset">复位</button></div>` : ''}
    <dl><dt>依据</dt><dd>${text(c.requirement)} · ${text(ref.source)}</dd>
      <dt>操作</dt><dd>${text(c.steps)}</dd><dt>预期</dt><dd>${text(c.expected)}</dd>
      <dt>${label}</dt><dd>${text(shot.actual || '尚未记录')}</dd>
      ${!prior && c.metric ? `<dt>实测值</dt><dd>${text(c.metric)}</dd>` : ''}
    </dl>`
  if (c.before) {
    panel.querySelector('#prior').onclick = () => displayCase(c, true)
    panel.querySelector('#latest').onclick = () => displayCase(c, false)
  }
  bindOverlay(panel)
  const strip = panel.querySelector('.strip')
  const jumps = panel.querySelector('.jumps')
  // 图片完成解码、窗口缩放时重新判断，短图不显示长页定位按钮。
  for (const button of jumps.querySelectorAll('button')) {
    button.onclick = () => { strip.scrollTop = (strip.scrollHeight - strip.clientHeight) * Number(button.dataset.to) }
  }
  const measure = () => { jumps.hidden = strip.scrollHeight <= strip.clientHeight + 1 }
  strip.querySelectorAll('img').forEach(img => { img.onload = measure })
  window.onresize = measure
  loadImages(panel)
}

/** 只统计本次清单。筛选后在同一组内切换，点击覆盖表时清除筛选。 */
function showReview() {
  const rows = data.cases
  const passed = rows.filter(c => c.status === '通过').length
  const reviewed = rows.filter(c => c.reviewed).length
  const sections = groups(rows)
  main.innerHTML = header([['核对项', rows.length], ['已对照', reviewed], ['最新通过', passed]]) +
    `<div class="wrap">
      ${data.limits ? `<p class="limits">${text(data.limits)}</p>` : ''}
      <div class="desk" id="desk">
        <aside><div class="line"><h2>核对项</h2><span id="index"></span></div>
          <select aria-label="按分组筛选"><option value="">全部分组</option>
            ${sections.map((g, i) => `<option value="${i}">${text(g)}</option>`).join('')}</select>
          <div id="list"></div>
          <div class="pager"><button id="prev">← 上一项</button><button id="next">下一项 →</button></div>
          <a href="#coverage">查看覆盖表 ↓</a>
        </aside>
        <article id="comparison" aria-live="polite"></article>
      </div>
      <section id="coverage"><h2>场景覆盖表</h2><div class="table">
        <table><thead><tr><th>需求</th><th>核对项</th><th>原稿</th><th>实测或缺口</th>
          <th>逐图复核</th><th>结论</th></tr></thead><tbody>
        ${rows.map((c, i) => `<tr><td>${text(c.requirement)}</td>
          <td><button data-row="${i}">${c.id} · ${text(c.title)}</button></td>
          <td>${c.ref}</td><td>${text(c.actual || '尚未记录')}</td>
          <td>${c.reviewed ? '已对照' : '待核对'}</td><td>${badge(c.status)}</td></tr>`).join('')}
        </tbody></table></div>
      </section>
    </div>`

  const filter = main.querySelector('select')
  const list = main.querySelector('#list')
  const prev = main.querySelector('#prev')
  const next = main.querySelector('#next')
  let visible = rows

  /** i 是当前筛选结果内的下标，切换场景时默认回到最新一轮。 */
  function select(i) {
    list.innerHTML = visible.map((c, j) => `<button aria-current="${i === j}" data-index="${j}">
      <span><code>${c.id}</code> ${badge(c.status, c.before)}</span>${text(c.title)}</button>`).join('')
    main.querySelector('#index').textContent = (i + 1) + ' / ' + visible.length
    prev.disabled = i === 0
    next.disabled = i === visible.length - 1
    prev.onclick = () => select(i - 1)
    next.onclick = () => select(i + 1)
    displayCase(visible[i], false)
    const active = list.querySelector('[aria-current=true]')
    if (active.offsetTop < list.scrollTop || active.offsetTop + active.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = active.offsetTop
    }
  }
  filter.onchange = () => {
    visible = filter.value === '' ? rows : rows.filter(c => c.group === sections[filter.value])
    select(0)
  }
  list.onclick = event => {
    const button = event.target.closest('button')
    if (button) select(Number(button.dataset.index))
  }
  for (const link of main.querySelectorAll('[data-row]')) {
    link.onclick = () => {
      filter.value = ''
      visible = rows
      select(Number(link.dataset.row))
      main.querySelector('#desk').scrollIntoView()
    }
  }
  select(0)
}

if (originals) showReferences()
else showReview()
