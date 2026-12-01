import { useEffect, useRef, useState } from 'react'
import * as echarts from 'echarts/core'
import { RadarChart } from 'echarts/charts'
import { LegendComponent, RadarComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { apiGet, apiPatch, apiPost } from './api'

echarts.use([RadarChart, RadarComponent, LegendComponent, TooltipComponent, CanvasRenderer])

type Envelope = { method_version?: string; data_status?: string; coverage?: number; sample_count?: number; llm_coverage?: number; updated_at?: string; warnings?: string[] }
type Topic = { id: string; name: string; board_code: string; board_name: string; enabled: boolean }
type Snapshot = Envelope & { topic_id: string; topic_name: string; board_code?: string; enabled?: boolean; comprehensive_heat?: number | null; mom_index?: number | null; buy_index?: number | null; sell_index?: number | null; greed_index?: number | null; fear_index?: number | null; discussion_heat?: number | null; propagation_breadth?: number | null; comment_resonance?: number | null; acceleration?: number | null; summary?: string; stage?: string; week_start?: string; rank?: number; week_change?: number | null }
type Overview = Envelope & { items?: Snapshot[]; snapshots?: Snapshot[]; total_topics?: number; ready_topics?: number }
type SearchResult = Envelope & { candidates?: Array<{ board_code: string; board_name: string; category?: string; constituent_preview?: Array<{ code: string; name: string }> }> }
type HotMember = { source_code: string; source_name: string; source_type: string; source_rank: number; hot_score: number }
type Evidence = { topic_id?: string; topic_name?: string; source_name?: string; source_code?: string; author_name?: string; title?: string; content?: string; url?: string; newbie_score?: number; published_at?: string }
type EvidencePage = Envelope & { items?: Evidence[]; total?: number; limit?: number; offset?: number }
type SourceState = { source_code: string; source_type: string; status: string; validation_blocked?: boolean; consecutive_failures: number; last_error?: string; last_attempt_at?: string; last_success_at?: string; next_recovery_at?: string }
type Detail = Envelope & { topic?: Topic; snapshot?: Snapshot | null; trend?: Snapshot[]; hot_members?: HotMember[]; members?: HotMember[]; source_states?: SourceState[]; evidence?: Evidence[] }

const number = (value: number | null | undefined) => value == null ? '--' : value.toFixed(1)
const sourceStatusClass = (status: string) => status === 'ok' || status === 'success' ? 'is-ok' : status === 'partial' ? 'is-partial' : 'is-bad'
const formatDateTime = (value?: string) => { const raw = String(value || '').replace('T', ' '); return raw.length >= 19 ? raw.slice(0, 19) : raw || '--' }
const formatShortDateTime = (value?: string) => { const text = formatDateTime(value); return text === '--' ? text : text.slice(5, 16) }
const truncate = (value: string | undefined, limit = 120) => { const text = String(value || '').replace(/\s+/g, ' ').trim(); return text.length > limit ? `${text.slice(0, limit)}...` : text || '--' }
const sourceStatusLabel = (state?: SourceState) => {
  if (!state) return '无状态'
  if (state.status === 'partial' && String(state.last_error || '').includes('恢复探针成功')) return '探针成功待补采'
  if (state.status === 'blocked' && state.validation_blocked) return '验证页保护中'
  if (state.status === 'blocked') return '等待恢复探针'
  if (state.status === 'partial') return '部分可用'
  if (state.status === 'ok' || state.status === 'success') return '采集正常'
  return state.status === 'failed' ? '采集失败' : state.status
}
const sourceStatusHint = (state?: SourceState) => {
  if (!state) return '保留最后有效数据'
  if (state.status === 'partial' && String(state.last_error || '').includes('恢复探针成功')) return '下轮补采正文'
  if (state.status === 'blocked' && state.next_recovery_at) return `下次探针 ${formatShortDateTime(state.next_recovery_at)}`
  if (state.status === 'blocked' && state.last_success_at) return `保留最后有效数据 ${String(state.last_success_at).slice(0, 10)}`
  if (state.consecutive_failures) return `失败${state.consecutive_failures}次`
  return state.last_success_at ? `最新成功 ${String(state.last_success_at).slice(0, 10)}` : '保留最后有效数据'
}

export default function MomIndexPage() {
  const [week, setWeek] = useState('')
  const [overview, setOverview] = useState<Overview>({})
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState<SearchResult | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  const load = async () => {
    const suffix = week ? `&week=${encodeURIComponent(week)}` : ''
    setOverview(await apiGet<Overview>(`/api/mom-index/overview?limit=10${suffix}`, { force: true, maxAgeMs: 0 }))
    if (selected) setDetail(await apiGet<Detail>(`/api/mom-index/topics/${encodeURIComponent(selected)}?window=8w`, { force: true, maxAgeMs: 0 }))
  }
  useEffect(() => { void load().catch((error) => setMessage(error instanceof Error ? error.message : '宝妈指数加载失败')) }, [week])

  const snapshots = overview.items || overview.snapshots || []
  const active = detail?.snapshot || snapshots.find((item) => item.topic_id === selected) || null
  const searchTopics = async () => {
    if (!query.trim()) return
    setBusy(true); setMessage('')
    try { setSearch(await apiGet<SearchResult>(`/api/mom-index/topics/search?q=${encodeURIComponent(query.trim())}`, { force: true, maxAgeMs: 0 })) }
    catch (error) { setMessage(error instanceof Error ? error.message : '搜索失败') }
    finally { setBusy(false) }
  }
  const addTopic = async (candidate: NonNullable<SearchResult['candidates']>[number]) => {
    setBusy(true); setMessage('')
    try { const created = await apiPost<{ topic: Topic }>('/api/mom-index/topics', { name: candidate.board_name, board_code: candidate.board_code, board_name: candidate.board_name, aliases: [query.trim()] }); setSelected(created.topic.id); setSearch(null); await load() }
    catch (error) { setMessage(error instanceof Error ? error.message : '添加题材失败') }
    finally { setBusy(false) }
  }
  const refresh = async () => {
    setBusy(true); setMessage('正在刷新题材成员、帖子和规则快照...')
    try { await apiPost('/api/mom-index/refresh', { mode: 'all' }); await load(); setMessage('刷新任务已完成，未满足门槛的题材会显示样本不足') }
    catch (error) { setMessage(error instanceof Error ? error.message : '刷新失败') }
    finally { setBusy(false) }
  }
  const openTopic = async (topicId: string) => {
    setSelected(topicId); setBusy(true)
    try { setDetail(await apiGet<Detail>(`/api/mom-index/topics/${encodeURIComponent(topicId)}?window=8w`, { force: true, maxAgeMs: 0 })) }
    catch (error) { setMessage(error instanceof Error ? error.message : '题材详情加载失败') }
    finally { setBusy(false) }
  }
  const toggleTopic = async (topicId: string, enabled: boolean) => {
    setBusy(true)
    try { await apiPatch(`/api/mom-index/topics/${encodeURIComponent(topicId)}`, { enabled }); if (!enabled && selected === topicId) { setSelected(null); setDetail(null) }; await load(); setMessage(enabled ? '题材已开始采集' : '题材已暂停采集，历史数据仍保留') }
    catch (error) { setMessage(error instanceof Error ? error.message : enabled ? '开始题材失败' : '暂停题材失败') }
    finally { setBusy(false) }
  }

  return <div className="mom-index-page">
    <header className="mom-index-header"><div className="mom-index-actions"><label>周榜<input type="date" value={week} onChange={(event) => setWeek(event.target.value)} /></label><button type="button" onClick={() => setWeek('')}>本周</button><button type="button" className="mom-primary" onClick={() => void refresh()} disabled={busy}>刷新采集</button></div></header>
    {message && <div className="mom-index-notice">{message}</div>}
    <section className="mom-index-layout">
      <div className="mom-index-board"><div className="mom-section-heading"><h2>周榜 · 综合热度</h2><span>默认前10 · 当前周实时累计</span></div>{snapshots.length ? <div className="mom-ranking-list">{snapshots.map((item) => <div role="button" tabIndex={0} className={`mom-ranking-row ${selected === item.topic_id ? 'is-selected' : ''} ${item.enabled === false ? 'is-paused' : ''}`} key={item.topic_id} onClick={() => void openTopic(item.topic_id)} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') void openTopic(item.topic_id) }}><b className="mom-rank">{item.rank ?? '-'}</b><span className="mom-ranking-name"><strong>{item.topic_name}</strong></span><span className="mom-ranking-metrics"><em>宝妈 {number(item.mom_index)}</em><em>追涨 {number(item.greed_index)}</em><em>恐慌 {number(item.fear_index)}</em></span><strong className="mom-ranking-score">{number(item.comprehensive_heat)}</strong><span className="mom-stage">{item.stage || '样本不足'} {item.week_change == null ? '' : `${item.week_change >= 0 ? '+' : ''}${item.week_change.toFixed(1)}`}</span><button type="button" className={`mom-topic-toggle ${item.enabled === false ? 'is-start' : 'is-pause'}`} aria-label={`${item.enabled === false ? '开始' : '暂停'}${item.topic_name}`} onClick={(event) => { event.stopPropagation(); void toggleTopic(item.topic_id, item.enabled === false) }} disabled={busy}>{item.enabled === false ? '开始' : '暂停'}</button></div>)}</div> : <div className="mom-empty">暂无观察题材，请从右侧搜索并确认板块。</div>}</div>
      <div className="mom-index-manage"><div className="mom-section-heading"><h2>题材观察池</h2><span>最多20个</span></div><div className="mom-search"><input value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void searchTopics() }} placeholder="题材名、板块代码或股吧URL" /><button type="button" className="mom-primary" onClick={() => void searchTopics()} disabled={busy}>搜索</button></div>{search?.candidates?.length ? <div className="mom-candidates">{search.candidates.map((candidate) => <button type="button" key={candidate.board_code} onClick={() => void addTopic(candidate)}><strong>{candidate.board_name}</strong><span>{candidate.board_code} · {candidate.constituent_preview?.slice(0, 5).map((item) => item.name).join('、') || '成分预览待更新'}</span><b>确认加入</b></button>)}</div> : <div className="mom-search-hint">先搜索题材，确认东方财富板块和热门成分后加入观察池。</div>}</div>
    </section>
    <section className="mom-index-detail">{active ? <TopicDetail detail={detail} snapshot={active} /> : <div className="mom-empty">选择一个题材查看雷达图、8周趋势、Top 5热门股和帖子证据。</div>}</section>
  </div>
}

function TopicDetail({ detail, snapshot }: { detail: Detail | null; snapshot: Snapshot }) {
  const radarRef = useRef<HTMLDivElement>(null)
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [evidencePage, setEvidencePage] = useState(1)
  const [evidenceData, setEvidenceData] = useState<EvidencePage | null>(null)
  const loadEvidence = async (page = 1) => {
    const result = await apiGet<EvidencePage>(`/api/mom-index/topics/${encodeURIComponent(snapshot.topic_id)}/evidence?limit=10&offset=${(page - 1) * 10}`, { force: true, maxAgeMs: 0 })
    setEvidenceData(result)
    setEvidencePage(page)
  }
  const evidenceTotal = evidenceData?.total ?? detail?.evidence?.length ?? 0
  const evidenceItems = evidenceData?.items || (detail?.evidence || []).slice(0, 10)
  const evidencePages = Math.max(1, Math.ceil(evidenceTotal / 10))
  const values = [snapshot.discussion_heat, snapshot.propagation_breadth, snapshot.mom_index, snapshot.greed_index, snapshot.fear_index, snapshot.comment_resonance].map((value) => value == null ? 0 : value)
  useEffect(() => {
    if (!radarRef.current) return
    const chart = echarts.init(radarRef.current)
    chart.setOption({ animation: false, tooltip: {}, radar: { indicator: ['讨论热度', '传播广度', '宝妈指数', '追涨指数', '恐慌指数', '评论共振'].map((name) => ({ name, max: 100 })), splitNumber: 4, axisName: { color: '#5d6d83' }, splitArea: { areaStyle: { color: ['#fff', '#f6f8fb'] } } }, series: [{ type: 'radar', data: [{ value: values, areaStyle: { color: 'rgba(255, 145, 66, .22)' }, lineStyle: { color: '#e85c3d', width: 2 }, symbol: 'circle', symbolSize: 5 }] }] })
    const resize = () => chart.resize(); window.addEventListener('resize', resize)
    return () => { window.removeEventListener('resize', resize); chart.dispose() }
  }, [snapshot.topic_id, snapshot.updated_at])
  const metrics = [['讨论热度', snapshot.discussion_heat], ['传播广度', snapshot.propagation_breadth], ['宝妈指数', snapshot.mom_index], ['追涨指数', snapshot.greed_index], ['恐慌指数', snapshot.fear_index], ['评论共振', snapshot.comment_resonance]] as const
  const hotMembers = detail?.hot_members || detail?.members || []
  const sourceStates = detail?.source_states || []
  const sourceByCode = new Map(sourceStates.map((item) => [item.source_code.toLowerCase(), item]))
  const sourceRows = [...hotMembers.filter((item) => item.source_type === 'stock').slice(0, 5).map((item) => ({ ...item, display_name: item.source_name })), { source_code: snapshot.board_code || '', source_name: `${snapshot.topic_name}板块`, source_type: 'board', source_rank: 0, hot_score: 0, display_name: `${snapshot.topic_name}板块` }].filter((item) => item.source_code)

  return <div className="mom-detail-inner">
    <div className="mom-detail-hero"><div ref={radarRef} className="mom-radar" /><div className="mom-detail-copy"><p className="mom-eyebrow">{snapshot.topic_name} · {snapshot.data_status === 'ready' ? '正式快照' : '样本不足'}</p><h2>{number(snapshot.comprehensive_heat)}<small>/100</small></h2><div className="mom-bars">{metrics.map(([label, value]) => <div className="mom-bar" key={label}><span>{label}</span><i><b style={{ width: `${Math.max(0, Math.min(100, value || 0))}%` }} /></i><strong>{number(value)}</strong></div>)}</div></div></div>
    <div className="mom-detail-columns"><div><h3>8周趋势 <small>每周最后快照</small></h3><div className="mom-trend-list">{(detail?.trend || []).slice(-8).map((row) => <div key={row.week_start || row.updated_at || row.topic_id}><span>{String(row.week_start || row.updated_at || '').slice(5, 10) || '本周'}</span><i><b style={{ width: `${row.comprehensive_heat || 0}%` }} /></i><strong>{number(row.comprehensive_heat)}</strong></div>)}</div></div><div className="mom-source-combined"><h3>热门股与来源覆盖 <small>板块股吧 + Top 5 个股股吧</small></h3><div className="mom-source-combined-list">{sourceRows.map((item) => { const state = sourceByCode.get(item.source_code.toLowerCase()); return <div key={`${item.source_type}-${item.source_code}`}><strong>{item.display_name}（{item.source_code}）</strong><b>{item.source_type === 'stock' ? item.hot_score.toFixed(1) : '--'}</b><em className={sourceStatusClass(state?.status || 'failed')}>{sourceStatusLabel(state)}</em><small>{sourceStatusHint(state)}</small></div> })}</div></div></div>
    <div className="mom-evidence"><button type="button" className="mom-evidence-toggle" aria-expanded={evidenceOpen} onClick={() => { const next = !evidenceOpen; setEvidenceOpen(next); if (next && !evidenceData) void loadEvidence(1) }}><span>小白信号证据 <small>最近30天 · {evidenceTotal}条</small></span><b>{evidenceOpen ? '收起' : '展开'}</b></button>{evidenceOpen && <>{evidenceItems.length ? <div className="mom-evidence-table"><div className="mom-evidence-head"><span>出处</span><span>作者</span><span>标题</span><span>正文</span><span>小白评分</span><span>记录时间</span></div>{evidenceItems.map((item, index) => <a href={String(item.url || '#')} target="_blank" rel="noreferrer" key={`${String(item.topic_id)}-${index}`}><span title={item.source_name || item.source_code}>{String(item.source_name || item.source_code || snapshot.topic_name)}</span><span title={item.author_name || ''}>{item.author_name || '--'}</span><strong title={item.title || ''}>{truncate(item.title, 64)}</strong><span title={item.content || ''}>{truncate(item.content, 260)}</span><em>{number(Number(item.newbie_score))}</em><small>{formatDateTime(item.published_at)}</small></a>)}</div> : <div className="mom-search-hint">暂无符合条件的小白信号证据。</div>}{evidenceTotal > 10 && <div className="mom-evidence-pagination"><button type="button" onClick={() => void loadEvidence(evidencePage - 1)} disabled={evidencePage <= 1}>上一页</button><span>第 {evidencePage} / {evidencePages} 页</span><button type="button" onClick={() => void loadEvidence(evidencePage + 1)} disabled={evidencePage >= evidencePages}>下一页</button></div>}</>}</div>
  </div>
}
