#!/usr/bin/env node
const fs = require('node:fs')
const path = require('node:path')
const { createHash } = require('node:crypto')

const templates = path.resolve(__dirname, '../assets/review')
const verdicts = ['通过', '未通过', '待复核', '未实测', '受阻']

/** 用字段位置 label 提示缺项，避免报告里出现没有来源或预期的空行。 */
function required(value, label) {
  if (typeof value !== 'string' || !value.trim()) throw Error('请填写 ' + label)
  return value.trim()
}

/** 校验每组的编号，避免矩阵链接跳到同名的另一条记录。 */
function validateIds(rows, label) {
  if (!Array.isArray(rows) || rows.length === 0) throw Error(label + ' 至少需要一项')
  const ids = new Set()
  for (const row of rows) {
    const id = required(row.id, label + '.id')
    if (id !== row.id || !/^[\w.-]+$/.test(id) || ids.has(id)) throw Error('编号重复或格式有误 ' + id)
    ids.add(id)
  }
  return ids
}

/** 只嵌入清单明确指定的本地位图。按文件内容去重，报告里不保留源文件路径。 */
function embedImage(base, file, images) {
  if (!file) return ''
  if (typeof file !== 'string' || path.isAbsolute(file) || /[:\\]/.test(file) || file.split('/').includes('..')) {
    throw Error('图片应使用清单目录内的相对路径，子目录间用 / 分隔')
  }
  const resolved = fs.realpathSync(path.join(base, file))
  const relative = path.relative(base, resolved)
  if (path.isAbsolute(relative) || relative.split(path.sep)[0] === '..') throw Error('图片超出清单目录')
  const bytes = fs.readFileSync(resolved)
  let type
  if (bytes.subarray(0, 8).toString('hex') === '89504e470d0a1a0a') type = 'png'
  else if (bytes.subarray(0, 3).toString('hex') === 'ffd8ff') type = 'jpeg'
  else if (bytes.toString('ascii', 0, 4) === 'RIFF' && bytes.toString('ascii', 8, 12) === 'WEBP') type = 'webp'
  else throw Error('请使用 PNG、JPEG 或 WebP 截图 ' + path.basename(file))
  const key = createHash('sha256').update(bytes).digest('hex')
  images[key] ||= `data:image/${type};base64,${bytes.toString('base64')}`
  return key
}

/** 读取输入清单 input。截图和原稿都在时，仍须由复核者明确填写逐项结论。 */
function prepare(input) {
  const source = JSON.parse(fs.readFileSync(input, 'utf8').replace(/^\uFEFF/, ''))
  const title = required(source.title, 'title')
  const scope = required(source.scope, 'scope')
  const environment = required(source.environment, 'environment')
  const base = path.dirname(fs.realpathSync(input))
  const images = {}
  const image = file => embedImage(base, file, images)
  const refIds = validateIds(source.references, 'references')
  validateIds(source.cases, 'cases')
  const references = source.references.map(ref => {
    const focus = ref.focus || [0, 0, 100, 100]
    if (!Array.isArray(focus)) throw Error(ref.id + ' 的 focus 应为数组')
    const [x, y, w, h] = focus
    if (focus.length !== 4 || !focus.every(Number.isFinite) || x < 0 || y < 0 ||
        w <= 0 || h <= 0 || x + w > 100 || y + h > 100) {
      throw Error(ref.id + ' 的 focus 应为原图内的百分比矩形 [左, 上, 宽, 高]')
    }
    return {
      id: ref.id, title: required(ref.title, ref.id + '.title'),
      group: ref.group || '设计依据', source: required(ref.source, ref.id + '.source'),
      rule: required(ref.rule, ref.id + '.rule'), image: image(ref.image), focus,
    }
  })
  const cases = source.cases.map(item => {
    if (!refIds.has(item.ref)) throw Error(item.id + ' 未找到对应的原稿编号')
    const ref = references.find(r => r.id === item.ref)
    const shot = image(item.image)
    const status = item.status || (shot ? '待复核' : '未实测')
    if (!verdicts.includes(status)) throw Error(item.id + ' 的状态无效')
    if (item.before && !item.before.image) throw Error(item.id + ' 缺少修复前截图')
    if (status === '未实测' && shot) throw Error(item.id + ' 已有实测截图，请核对状态')
    if (status === '未通过' || status === '受阻') required(item.actual, item.id + '.actual')
    if (status === '通过' && (!ref.image || !shot || item.reviewed !== true || !item.actual?.trim())) {
      throw Error(item.id + ' 标记通过前需要原稿、实测截图、实测说明和逐张复核确认')
    }
    if (item.reviewed === true && (!ref.image || !shot)) throw Error(item.id + ' 缺图，无法标记已对照')
    return {
      id: item.id, ref: item.ref, title: required(item.title, item.id + '.title'),
      group: item.group || ref.group, requirement: required(item.requirement, item.id + '.requirement'),
      environment: item.environment || environment, steps: required(item.steps, item.id + '.steps'),
      expected: item.expected || ref.rule, actual: item.actual || '', metric: item.metric || '',
      status, reviewed: Boolean(ref.image && shot && item.reviewed === true), image: shot,
      before: item.before && {
        image: image(item.before.image), actual: required(item.before.actual, item.id + '.before.actual'),
        environment: item.before.environment || item.environment || environment,
      },
    }
  })
  return { title, scope, environment, limits: source.limits || '', references, cases, images }
}

/** page 决定输出原稿页或核对页。data 中的说明全部作为文本渲染。 */
function documentFor(data, page) {
  const load = name => fs.readFileSync(path.join(templates, name), 'utf8')
  const source = page === 'originals'
  const payload = source ? {
    title: data.title, scope: data.scope, references: data.references,
    images: Object.fromEntries(data.references.filter(r => r.image).map(r => [r.image, data.images[r.image]])),
  } : data
  const json = JSON.stringify(payload).replaceAll('<', '\\u003c')
  return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>${source ? '原稿对照' : '需求核对'}</title>
<style>${load('report.css')}</style>
</head>
<body data-page="${page}">
<noscript>请用启用 JavaScript 的浏览器在本地打开。</noscript>
<main></main>
<script type="application/json" id="evidence">${json}</script>
<script>${load('report.js')}</script>
</body></html>`
}

/** 将 input 清单生成两份独立的离线 HTML。output 应指向本次核对的专用目录。 */
function render(input, output) {
  const data = prepare(input)
  const name = data.title.replace(/[<>:"/\\|?*\p{Cc}]/gu, '-').slice(0, 70)
  const files = [
    ['原稿对照.html', documentFor(data, 'originals')],
    [name + '核对.html', documentFor(data, 'review')],
  ]
  fs.mkdirSync(output, { recursive: true })
  for (const [file] of files) {
    if (fs.existsSync(path.join(output, file))) throw Error('文件已存在，请选新的输出目录 ' + file)
  }
  for (const [file, html] of files) {
    fs.writeFileSync(path.join(output, file), html, { flag: 'wx' })
    console.log(path.resolve(output, file))
  }
}

if (require.main === module) {
  try {
    const [input, output] = process.argv.slice(2)
    if (!input || !output) throw Error('用法 node render-review.cjs <核对清单.json> <输出目录>')
    render(path.resolve(input), path.resolve(output))
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}

module.exports = { prepare, render }
