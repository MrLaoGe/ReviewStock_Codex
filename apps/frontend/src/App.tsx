import { Component, useCallback, useEffect, useId, useMemo, useRef, useState, type ErrorInfo, type ReactNode } from 'react'
import { Background, Controls, Handle, MarkerType, Position, ReactFlow } from '@xyflow/react'
import type { Edge, Node, NodeMouseHandler, NodeProps, ReactFlowInstance } from '@xyflow/react'
import * as echarts from 'echarts/core'
import { CandlestickChart, LineChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsType } from 'echarts/core'
import xiaoxieStrategyBrand from './assets/xiaoxie-strategy-brand.png'
import MomIndexPage from './MomIndexPage'
import {
  apiGet,
  apiDelete,
  apiPatch,
  apiPost,
  getCachedApiData,
  invalidateApiCache,
  warmApiGet,
  type ActionCard,
  type BoardIndexDefinition,
  type CapitalFlowBoardPoint,
  type CapitalFlowHistory,
  type CapitalFlowLatest,
  type CapitalFlowSettings,
  type CapitalFlowStock,
  type CrowdingHistoryResponse,
  type CrowdingItem,
  type CrowdingOverview,
  type CrowdingWatchlistResponse,
  type DataAuditItem,
  type DataAuditProbeResult,
  type EmotionBoardSnapshot,
  type EmotionTrendStage,
  type EmotionTimelinePoint,
  type HealthStatus,
  type IntradayTOverview,
  type HeatmapNode,
  type HeatmapIndustry,
  type HeatmapReplayPoint,
  type HomepageBoardIndexSettings,
  type MarketHeatmap,
  type HomepageRefreshSettings,
  type SkillGraph,
  type TaskDefinition,
  type TaskRun,
  type TradeAction,
  type ImportPreview,
  type MarketMonitorDataStatus,
  type MarketMonitorIndexQuote,
  type MarketMonitorOverview,
  type MarketMonitorRankItem,
  type MarketEventCalendarResponse,
  type MarketEventItem,
  type ThemeCalendarResponse,
  type ThemeLeadershipItem,
  type NewsEvent,
  type NewsEventDetail,
  type NewsRadarEvent,
  type NewsRadarResponse,
  type NewsTopicCluster,
  type TradingModelDocument,
  type StrategyReportIndex,
  type StockMonitorAlert,
  type StockMonitorItem,
  type StockMonitorResponse,
} from './api'

echarts.use([CandlestickChart, LineChart, GridComponent, TooltipComponent, DataZoomComponent, MarkLineComponent, CanvasRenderer])

const BLUEPRINT_NODE_WIDTH = 240
const BLUEPRINT_NODE_HEIGHT = 72
const BLUEPRINT_GROUP_NODE_WIDTH = 320
const BLUEPRINT_GROUP_HEADER_HEIGHT = 76
const BLUEPRINT_GROUP_ROW_HEIGHT = 30
const BLUEPRINT_GROUP_MAX_VISIBLE_ROWS = 5
const BLUEPRINT_GROUP_VISIBLE_ITEM_LIMIT = BLUEPRINT_GROUP_MAX_VISIBLE_ROWS - 1
const BLUEPRINT_MINDMAP_ENTRY_WIDTH = 260
const BLUEPRINT_MINDMAP_ENTRY_HEIGHT = 82
const BLUEPRINT_MINDMAP_ROUTER_WIDTH = 310
const BLUEPRINT_MINDMAP_ROUTER_HEIGHT = 118
const BLUEPRINT_MINDMAP_CATEGORY_WIDTH = 290
const BLUEPRINT_MINDMAP_CATEGORY_HEIGHT = 92
const BLUEPRINT_MINDMAP_SKILL_WIDTH = 360
const BLUEPRINT_MINDMAP_SKILL_HEIGHT = 112
const BLUEPRINT_MINDMAP_ASSET_WIDTH = 300
const BLUEPRINT_MINDMAP_ENTRY_X = 0
const BLUEPRINT_MINDMAP_ROUTER_X = 360
const BLUEPRINT_MINDMAP_CATEGORY_X = 760
const BLUEPRINT_MINDMAP_SKILL_X = 1160
const BLUEPRINT_MINDMAP_ASSET_X = 1600
const BLUEPRINT_MINDMAP_SKILL_LANE_GAP = 430
const BLUEPRINT_MINDMAP_TOP = 70
const BLUEPRINT_MINDMAP_ROW_GAP = 40
const BLUEPRINT_MINDMAP_ASSET_STEP_X = 120
const BLUEPRINT_SCRIPT_DISPLAY_KEY = 'skill-blueprint-script-display-mode-v2'
const BLUEPRINT_DOCUMENT_DISPLAY_KEY = 'skill-blueprint-document-display-mode-v2'
const BLUEPRINT_CACHE_REFRESH_MS = 60 * 60 * 1000
const BLUEPRINT_LAYOUT_OPTIONS_EXPANDED = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.spacing.nodeNode': '70',
  'elk.layered.spacing.nodeNodeBetweenLayers': '140',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.cycleBreaking.strategy': 'GREEDY',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES'
}
const BLUEPRINT_LAYOUT_OPTIONS_GROUPED = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.spacing.nodeNode': '58',
  'elk.layered.spacing.nodeNodeBetweenLayers': '115',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.cycleBreaking.strategy': 'GREEDY',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES'
}
const BLUEPRINT_LAYOUT_OPTIONS_HIDDEN = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.spacing.nodeNode': '45',
  'elk.layered.spacing.nodeNodeBetweenLayers': '90',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.cycleBreaking.strategy': 'GREEDY',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES'
}

type LoadState<T> = {
  data?: T
  error?: string
}

type RefreshableLoadState<T> = LoadState<T> & {
  loading: boolean
  refresh: (nextPath?: string) => Promise<T | undefined>
}

type SkillGraphNode = SkillGraph['nodes'][number]
type SkillGraphEdge = SkillGraph['edges'][number]
type BlueprintDisplayMode = 'expanded' | 'grouped' | 'hidden'
type BlueprintGroupKind = 'scriptGroup' | 'documentGroup'
type BlueprintNodeRole = 'entry' | 'router' | 'category' | 'skill' | 'task' | 'asset'
type BlueprintModuleId =
  | 'maintenance'
  | 'governance'
  | 'deploy'
  | 'git'
  | 'strategy'
  | 'business'
  | 'trading'
  | 'data'
  | 'external'
  | 'other'
type BlueprintRouteCategory = {
  id: BlueprintModuleId
  label: string
  subtitle: string
  keywords: string[]
  skills: string[]
  color: string
}
type BlueprintGroupItem = SkillGraphNode & {
  handleId: string
  filePath: string
}
type BlueprintNode = SkillGraphNode & {
  role?: BlueprintNodeRole
  moduleId?: BlueprintModuleId
  moduleLabel?: string
  routeHint?: string
  taskCount?: number
  assetCounts?: {
    scripts: number
    documents: number
  }
  groupKind?: BlueprintGroupKind
  groupItems?: BlueprintGroupItem[]
  originalNodeIds?: string[]
  incomingSources?: string[]
  outgoingTargets?: string[]
  parentNodeId?: string
}
type BlueprintEdge = SkillGraphEdge & {
  collapsedVia?: string[]
  edgeKind?: 'normal' | 'collapsedScript' | 'collapsedDocument' | 'scriptGroup' | 'documentGroup'
  sourceHandle?: string
  targetHandle?: string
}
type DisplayBlueprintGraph = {
  nodes: BlueprintNode[]
  edges: BlueprintEdge[]
  hiddenScriptIds: Set<string>
  hiddenDocumentIds: Set<string>
  scriptGroupCount: number
  documentGroupCount: number
  bridgeEdgeCount: number
  warnings: string[]
}
type BlueprintNodeDetail = {
  title: string
  kind: BlueprintGroupKind
  items: BlueprintGroupItem[]
  incomingSources: string[]
  outgoingTargets: string[]
  parentNodeId?: string
  parentSkill?: SkillGraphNode
}
type BlueprintSelectedNodeDetail = {
  title: string
  node: SkillGraphNode
  issues: SkillGraph['validation_issues']
}

type ErrorBoundaryState = {
  error?: string
}

class AppErrorBoundary extends Component<{ children: React.ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = {}

  static getDerivedStateFromError(error: Error) {
    return { error: error.message }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("小蟹 3.0 前端渲染异常", error, info)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="app-crash">
          <strong>页面渲染异常</strong>
          <p>{this.state.error}</p>
          <button type="button" onClick={() => this.setState({ error: undefined })}>尝试恢复</button>
        </div>
      )
    }
    return this.props.children
  }
}

function toStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === "string" && item.length > 0)
}

function normalizeSkillNode(node: Partial<SkillGraphNode> & { id: string; label?: string }): SkillGraphNode {
  return {
    id: node.id,
    label: node.label || node.id,
    node_type: node.node_type || '未知',
    path: node.path || '',
    description: node.description || '',
    source_path: node.source_path || '',
    modified_at: node.modified_at || null,
    scan_status: node.scan_status || '正常',
    template_missing: toStringList(node.template_missing),
    issues: toStringList(node.issues),
    summary: node.summary || '',
    inputs: toStringList(node.inputs),
    outputs: toStringList(node.outputs),
    dependencies: toStringList(node.dependencies),
    scenarios: toStringList(node.scenarios),
    scripts: toStringList(node.scripts),
    references: toStringList(node.references),
    full_text: node.full_text || ''
  } as SkillGraphNode
}

function getGraphNodes(graph?: SkillGraph): SkillGraphNode[] {
  return Array.isArray(graph?.nodes) ? graph.nodes.map((node) => normalizeSkillNode(node)) : []
}

function getGraphEdges(graph?: SkillGraph): SkillGraphEdge[] {
  return Array.isArray(graph?.edges) ? graph.edges : []
}

function getValidationIssues(graph?: SkillGraph): SkillGraph['validation_issues'] {
  return Array.isArray(graph?.validation_issues) ? graph.validation_issues : []
}

function getGraphWarnings(graph?: SkillGraph): string[] {
  return Array.isArray(graph?.warnings) ? graph.warnings : []
}
const BLUEPRINT_DISPLAY_OPTIONS: { mode: BlueprintDisplayMode; label: string }[] = [
  { mode: 'expanded', label: '展开' },
  { mode: 'grouped', label: '合并' },
  { mode: 'hidden', label: '隐藏' }
]

const BLUEPRINT_ROUTE_CATEGORIES: BlueprintRouteCategory[] = [
  {
    id: 'maintenance',
    label: '项目维护',
    subtitle: '启动诊断 / 编码巡查 / 依赖恢复',
    keywords: ['维护', '巡检', '编码', '乱码', '健康检查', '依赖', '启动', '打不开', 'maintenance', 'bootstrap', 'healthcheck'],
    skills: ['project-maintenance'],
    color: '#f97316'
  },
  {
    id: 'governance',
    label: 'Skill 治理',
    subtitle: '注册表 / 蓝图 / 文档与脚本索引',
    keywords: ['治理', '注册表', '蓝图', '索引', '合并', '废弃', '新增', 'localize', 'govern', 'asset-registry'],
    skills: ['skill-asset-registry'],
    color: '#eab308'
  },
  {
    id: 'deploy',
    label: '部署恢复',
    subtitle: '迁移 / 新机器 / token / workspace',
    keywords: ['部署', '恢复', '迁移', '新机器', '路径', 'token', 'workspace', 'deployment', 'recovery'],
    skills: ['deployment-recovery'],
    color: '#06b6d4'
  },
  {
    id: 'git',
    label: 'Git 工作流',
    subtitle: '提交 / 推送 / 分支 / 发布边界',
    keywords: ['git', '提交', '推送', '分支', '合并', '发布', 'commit', 'push'],
    skills: ['repository-git-workflow'],
    color: '#64748b'
  },
  {
    id: 'strategy',
    label: '策略报告',
    subtitle: '总工作流 / 盘前 / 盘中 / 盘后',
    keywords: ['策略报告', '三段式', 'strategy-report'],
    skills: ['strategy-report-workflow', 'premarket-trading-plan', 'intraday-strategy-report', 'postmarket-strategy-report'],
    color: '#0284c7'
  },
  {
    id: 'business',
    label: '业务分析',
    subtitle: '复盘 / 事件 / 盘前 / 个股 / 股票池',
    keywords: ['复盘', '事件', '消息', '流言', '盘前', '个股', '股票池', '持仓', 'daily', 'event', 'premarket', 'stock-pool', 'analysis'],
    skills: ['daily-review-report', 'market-event-calendar', 'premarket-trading-plan', 'single-stock-analysis', 'stock-pool-management'],
    color: '#22c55e'
  },
  {
    id: 'trading',
    label: '盘中与交易模型',
    subtitle: '日内 T / 主升 / 尾盘 / 模型库',
    keywords: ['日内', '盘中', '做T', '分时', '主升', '尾盘', '隔夜', '交易模型', 'trading', 'intraday', 'tail-close', 'uptrend'],
    skills: ['intraday-t-monitoring', 'intraday-note-archive', 'main-uptrend-decision', 'tail-close-overnight-strategy', 'trading-model-library'],
    color: '#ef4444'
  },
  {
    id: 'data',
    label: '数据与展示',
    subtitle: '数据源 / Tushare / 知兔数据 / 东方财富 / 网站 / 情绪值 / 市场云图 / 及格收益',
    keywords: ['数据', '数据源', 'Tushare', '知兔', '东方财富', '网站', '展示', '云图', '热力图', '情绪值', '及格收益', '平均收益', '中位收益', '可视化', 'tushare', 'zhitu', 'eastmoney', 'site', 'heatmap', 'emotion', 'pass-line', 'average-return'],
    skills: ['market-data-source-router', 'tushare-market-data', 'zhitu-market-data', 'eastmoney-market-data', 'review-site-builder', 'market-heatmap', 'market-emotion-indicator', 'market-pass-line'],
    color: '#14b8a6'
  },
  {
    id: 'external',
    label: '外部与移植',
    subtitle: 'JoinQuant / 开源吸收 / 日线链路',
    keywords: ['JoinQuant', '开源', '移植', '外部', '日线', 'pipeline', 'integration', 'port'],
    skills: ['joinquant-strategy-export', 'open-source-integration', 'daily-analysis-pipeline'],
    color: '#a855f7'
  },
  {
    id: 'other',
    label: '待归类 Skill',
    subtitle: '新增模块自动兜底，后续补充规则',
    keywords: [],
    skills: [],
    color: '#94a3b8'
  }
]

const BLUEPRINT_CATEGORY_ORDER = new Map<BlueprintModuleId, number>(
  BLUEPRINT_ROUTE_CATEGORIES.map((category, index) => [category.id, index])
)

const BLUEPRINT_SKILL_ORDER = new Map<string, number>([
  ['strategy-report-workflow', 0],
  ['premarket-trading-plan', 1],
  ['intraday-strategy-report', 2],
  ['postmarket-strategy-report', 3]
])

const businessTabs = ['市场监控', '个股监控', '资金流动', '新闻时报', '情绪大盘', '宝妈指数', '热力大图'] as const
const maintenanceTabs = ['自动任务', 'Skill蓝图', '数据审计'] as const
type Tab = (typeof businessTabs)[number] | (typeof maintenanceTabs)[number]
const navigationGroups: { title: string; items: readonly Tab[] }[] = [
  { title: '业务板块', items: businessTabs },
  { title: '维护板块', items: maintenanceTabs }
]
const MARKET_MONITOR_FAST_PATH = '/api/realtime/market-monitor?mode=fast'
const MARKET_MONITOR_FULL_PATH = '/api/realtime/market-monitor?mode=full'
// The first paint must be snapshot-only. Full aggregation is deliberately
// requested later by MarketMonitor after the cached view is visible.
const MARKET_MONITOR_PATH = MARKET_MONITOR_FAST_PATH
const PRELOAD_PATHS_BY_TAB: Partial<Record<Tab, string[]>> = {
  '市场监控': [MARKET_MONITOR_FAST_PATH],
  '个股监控': ['/api/stock-monitor?refresh=false'],
  '资金流动': ['/api/settings/capital-flow', '/api/capital-flow/dates', '/api/capital-flow/latest?category=industry'],
  '新闻时报': ['/api/news/radar?limit=40&offset=0&refresh_key=0&sort=smart'],
  '情绪大盘': ['/api/emotion/composite-timeline?refresh_key=0', '/api/emotion/boards?limit=365&refresh_key=0'],
  '宝妈指数': ['/api/mom-index/overview?limit=10'],
  '热力大图': ['/api/realtime/heatmap', '/api/heatmap/replay/dates'],
  '自动任务': ['/api/tasks?refresh=0', '/api/runs?refresh=0'],
  'Skill蓝图': ['/api/skills/graph'],
  '数据审计': ['/api/data-audit']
}
const PAGE_CACHE_MAX_AGE_MS = 5 * 60 * 1000
const HOMEPAGE_REFRESH_SETTINGS_PATH = '/api/settings/homepage-refresh'
const HOMEPAGE_BOARD_INDEX_SETTINGS_PATH = '/api/settings/homepage-board-indices'
const DEFAULT_HOMEPAGE_REFRESH: HomepageRefreshSettings = {
  index_seconds: 60,
  breadth_seconds: 30,
  emotion_seconds: 60,
  market_monitor_poll_seconds: 30
}

function warmTabData(tab: Tab) {
  const paths = PRELOAD_PATHS_BY_TAB[tab] || []
  paths.forEach((path) => {
    void warmApiGet(path, { maxAgeMs: PAGE_CACHE_MAX_AGE_MS }).catch(() => undefined)
  })
}

function useApi<T>(path: string): LoadState<T> {
  const [state, setState] = useState<LoadState<T>>(() => {
    const cached = getCachedApiData<T>(path)
    return cached === undefined ? {} : { data: cached }
  })

  useEffect(() => {
    let alive = true
    const cached = getCachedApiData<T>(path)
    if (cached !== undefined) {
      setState((value) => ({ ...value, data: cached, error: undefined }))
    }
    apiGet<T>(path, { maxAgeMs: PAGE_CACHE_MAX_AGE_MS })
      .then((data) => {
        if (alive) setState({ data, error: undefined })
      })
      .catch((error: Error) => {
        if (alive) setState((value) => ({ ...value, error: error.message }))
      })
    return () => {
      alive = false
    }
  }, [path])

  return state
}

function useRefreshableApi<T>(path: string): RefreshableLoadState<T> {
  const cached = getCachedApiData<T>(path)
  const requestIdRef = useRef(0)
  const [state, setState] = useState<RefreshableLoadState<T>>({
    data: cached,
    loading: cached === undefined,
    // Keep the first visibility-triggered refresh live. A placeholder here
    // can be captured by the stock monitor's initial 250ms refresh window.
    refresh
  })

  async function refresh(nextPath?: string): Promise<T | undefined> {
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId
    setState((value) => ({ ...value, loading: true, error: undefined }))
    try {
      const data = await apiGet<T>(nextPath || path, { force: true })
      if (requestId !== requestIdRef.current) return data
      setState((value) => ({ ...value, data, error: undefined, loading: false, refresh }))
      return data
    } catch (error) {
      if (requestId !== requestIdRef.current) return undefined
      const message = error instanceof Error ? error.message : String(error)
      setState((value) => ({ ...value, error: message, loading: false, refresh }))
      return undefined
    }
  }

  useEffect(() => {
    let alive = true
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId
    const cached = getCachedApiData<T>(path)
    setState((value) => ({ ...value, data: cached ?? value.data, loading: cached === undefined && !value.data, error: undefined }))
    apiGet<T>(path, { maxAgeMs: PAGE_CACHE_MAX_AGE_MS })
      .then((data) => {
        if (alive && requestId === requestIdRef.current) setState({ data, error: undefined, loading: false, refresh })
      })
      .catch((error: Error) => {
        if (alive && requestId === requestIdRef.current) setState((value) => ({ ...value, error: error.message, loading: false, refresh }))
      })
    return () => {
      alive = false
    }
  }, [path])

  return state
}

function useLazyRefreshableApi<T>(path: string): RefreshableLoadState<T> {
  const cached = getCachedApiData<T>(path)
  const requestIdRef = useRef(0)
  const [state, setState] = useState<RefreshableLoadState<T>>({
    data: cached,
    loading: false,
    refresh
  })

  async function refresh(nextPath?: string): Promise<T | undefined> {
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId
    setState((value) => ({ ...value, loading: true, error: undefined }))
    try {
      const data = await apiGet<T>(nextPath || path, { force: true })
      if (requestId !== requestIdRef.current) return data
      setState((value) => ({ ...value, data, error: undefined, loading: false, refresh }))
      return data
    } catch (error) {
      if (requestId !== requestIdRef.current) return undefined
      const message = error instanceof Error ? error.message : String(error)
      setState((value) => ({ ...value, error: message, loading: false, refresh }))
      return undefined
    }
  }

  return state
}

function StatusPill({ value }: { value: string }) {
  return <span className={`pill pill-${value}`}>{value}</span>
}

function Section({
  title,
  children,
  tone = 'white',
  showTitle = true,
  className = '',
  headerAction
}: {
  title: string
  children: React.ReactNode
  tone?: string
  showTitle?: boolean
  className?: string
  headerAction?: React.ReactNode
}) {
  return (
    <section className={`panel panel-${tone} ${className}`.trim()}>
      {showTitle && <div className="section-title"><span>{title}</span>{headerAction}</div>}
      {children}
    </section>
  )
}

function LoadingBlock({ error }: { error?: string }) {
  if (error) return <div className="empty error">加载失败：{error}</div>
  return <div className="empty">正在读取 3.0 后端数据...</div>
}

function TradingModelDialog({
  visible,
  onClose
}: {
  visible: boolean
  onClose: () => void
}) {
  const model = useApi<TradingModelDocument>('/api/trading-model')
  const [opening, setOpening] = useState(false)

  if (!visible) return null

  async function openOriginal() {
    setOpening(true)
    try {
      await apiPost('/api/trading-model/open')
    } finally {
      setOpening(false)
    }
  }

  return (
    <div className="board-index-dialog-backdrop trading-model-backdrop" role="presentation" onClick={onClose}>
      <section
        className="board-index-dialog trading-model-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="交易模型"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="board-index-dialog-head">
          <div>
            <strong>{model.data?.title || '交易模型'}</strong>
          </div>
          <div className="trading-model-actions">
            <button type="button" className="board-index-dialog-close" onClick={() => void openOriginal()} disabled={opening}>
              {opening ? '打开中' : '打开原件'}
            </button>
            <button type="button" className="board-index-dialog-close" onClick={onClose}>关闭</button>
          </div>
        </div>
        <div className="trading-model-doc">
          {!model.data ? (
            <LoadingBlock error={model.error} />
          ) : model.data.exists ? (
            <div className="trading-model-html" dangerouslySetInnerHTML={{ __html: model.data.html }} />
          ) : (
            <div className="empty">尚未创建交易模型记录，可直接编辑根目录的 TRADING_MODELS.md。</div>
          )}
        </div>
      </section>
    </div>
  )
}

function ActionCardView({ card }: { card: ActionCard }) {
  return (
    <article className="action-card">
      <div className="card-head">
        <span className="module">{card.module}</span>
        <StatusPill value={card.action_level} />
      </div>
      <h3>{card.title}</h3>
      <p className="big-conclusion">{card.current_conclusion}</p>
      <div className="split">
        <div>
          <b>能不能做</b>
          <p>{card.can_do}</p>
        </div>
        <div>
          <b>该不该做</b>
          <p>{card.should_do}</p>
        </div>
      </div>
      <ul>
        {card.how_to_do.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <div className="muted">下一检查：{card.next_check_time || '待定'}，置信度：{card.confidence}</div>
    </article>
  )
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function textValue(value: unknown, emptyText = '暂无') {
  if (value === undefined || value === null || value === '') return emptyText
  return String(value)
}

function compactDateTime(value?: string | null) {
  if (!value) return '暂无时间'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function signedPercent(value: unknown) {
  const number = safeNumber(value)
  return `${number > 0 ? '+' : ''}${formatPercent(number)}%`
}

function pickNumericValue(record: Record<string, unknown>, keys: string[]) {
  for (const key of keys) {
    const value = record[key]
    if (value !== undefined && value !== null && value !== '') {
      return safeNumber(value, Number.NaN)
    }
  }
  return Number.NaN
}

function formatMarketCount(value: number) {
  return Number.isFinite(value) ? Math.round(value).toLocaleString('zh-CN') : '--'
}

function formatMarketCacheAge(value: number) {
  if (!Number.isFinite(value) || value <= 0) return '缓存'
  if (value < 60) return `缓存 ${Math.round(value)} 秒`
  return `缓存 ${Math.round(value / 60)} 分钟`
}

function emotionToneClass(value: unknown) {
  const tone = String(value || '').toLowerCase()
  if (['hot', 'strong', 'repair', 'divergence', 'split', 'cold'].includes(tone)) {
    return tone === 'split' ? 'divergence' : tone
  }
  return 'neutral'
}

function emotionScoreColor(scoreValue: number) {
  const score = Math.max(0, Math.min(100, scoreValue))
  if (score >= 50) {
    const intensity = (score - 50) / 50
    const saturation = 62 + intensity * 26
    const lightness = 48 - intensity * 13
    return `hsl(8deg ${saturation.toFixed(0)}% ${lightness.toFixed(0)}%)`
  }
  const intensity = (50 - score) / 50
  const saturation = 58 + intensity * 26
  const lightness = 45 - intensity * 12
  return `hsl(188deg ${saturation.toFixed(0)}% ${lightness.toFixed(0)}%)`
}

function DataStatusSection({
  dataStatus,
  error,
  loading = false
}: {
  dataStatus?: MarketMonitorDataStatus[]
  error?: string
  loading?: boolean
}) {
  return (
    <Section title="数据状态">
      {dataStatus && dataStatus.length > 0 ? (
        <div className="monitor-status-grid">
          {dataStatus.map((item, index) => (
            <article className="monitor-status-card" key={`${item.data_id}-${item.name}-${item.source}-${index}`}>
              <div>
                <b>{item.name}</b>
                <StatusPill value={item.status} />
              </div>
              <p>{item.message}</p>
              <small>{item.source} · {item.cache_hit ? `缓存 ${item.cache_age_seconds ?? 0} 秒` : '实时/未缓存'} · 置信度 {item.confidence}</small>
              {item.error && <small className="rank-down">{item.error}</small>}
            </article>
          ))}
        </div>
      ) : (
        <div className={`empty${error ? ' error' : ''}`}>
          {error || (loading ? '正在读取 3.0 后端数据...' : '暂无数据状态')}
        </div>
      )}
    </Section>
  )
}

function boardCategoryLabel(category: string) {
  return category === 'industry' ? '行业' : '概念'
}

function formatBoardHeat(value: unknown) {
  const number = safeNumber(value, 0)
  if (!Number.isFinite(number) || number <= 0) return '待更新'
  return number >= 10 ? number.toFixed(0) : number.toFixed(1)
}

function boardDefinitionToIndexQuote(
  item: BoardIndexDefinition,
  settings?: HomepageBoardIndexSettings
): MarketMonitorIndexQuote {
  return {
    code: item.code,
    name: item.name,
    category: item.category,
    latest: item.latest ?? null,
    change_pct: item.change_pct ?? null,
    amount: item.amount ?? null,
    advance_count: item.advance_count ?? null,
    decline_count: item.decline_count ?? null,
    breadth_ratio: item.breadth_ratio ?? null,
    heat_score: item.heat_score,
    heat_rank: item.heat_rank ?? null,
    updated_at: item.heat_updated_at || settings?.updated_at || null,
    source: item.source || settings?.source || 'homepage-board-index-settings',
    status: '本地已选',
    message: '勾选后已在首页即时展示，等待行情刷新补齐最新报价。'
  }
}

function CustomBoardIndexDialog({
  visible,
  settings,
  draftCodes,
  updatingCode,
  error,
  searchText,
  page,
  onSearchChange,
  onToggle,
  onClose,
  onPageChange
}: {
  visible: boolean
  settings?: HomepageBoardIndexSettings
  draftCodes: string[]
  updatingCode: string
  error: string
  searchText: string
  page: number
  onSearchChange: (value: string) => void
  onToggle: (code: string) => void
  onClose: () => void
  onPageChange: (page: number) => void
}) {
  if (!visible) return null
  const keyword = searchText.trim().toLowerCase()
  const selectedSet = new Set(draftCodes)
  const selectedOrder = new Map(draftCodes.map((code, index) => [code, index]))
  const allIndices = [...(settings?.available_indices || [])].sort((left, right) => (
    (selectedSet.has(left.code) ? 0 : 1) - (selectedSet.has(right.code) ? 0 : 1) ||
    (selectedOrder.get(left.code) ?? 999999) - (selectedOrder.get(right.code) ?? 999999) ||
    safeNumber(right.heat_score) - safeNumber(left.heat_score) ||
    safeNumber(left.heat_rank, 999999) - safeNumber(right.heat_rank, 999999) ||
    left.name.localeCompare(right.name, 'zh-CN')
  ))
  const displayLimit = Math.max(10, settings?.display_limit || 50)
  const matchedIndices = allIndices.filter((item) => {
    if (!keyword) return true
    return item.name.toLowerCase().includes(keyword) || item.code.toLowerCase().includes(keyword)
  })
  const totalPages = Math.max(1, Math.ceil(matchedIndices.length / displayLimit))
  const currentPage = Math.max(1, Math.min(page, totalPages))
  const startIndex = (currentPage - 1) * displayLimit
  const available = matchedIndices.slice(startIndex, startIndex + displayLimit)

  return (
    <div className="board-index-dialog-backdrop" role="presentation" onClick={onClose}>
      <section
        className="board-index-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="自定义扩展板块指数"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="board-index-dialog-head">
          <div>
            <strong>自定义扩展板块指数</strong>
            <p>已选板块置顶；默认按热度分页展示，搜索覆盖全部 {allIndices.length} 个板块。</p>
          </div>
          <button type="button" className="board-index-dialog-close" onClick={onClose}>关闭</button>
        </div>
        <div className="board-index-dialog-toolbar">
          <input
            value={searchText}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder="搜索板块名或 BK 代码"
          />
          <span>已选 {draftCodes.length} 个</span>
          <span>{keyword ? `匹配 ${matchedIndices.length} 个` : `总计 ${allIndices.length} 个`}</span>
          <span>热度 {settings?.heat_refresh_seconds || 60}s 刷新</span>
        </div>
        {error && <div className="empty error">{error}</div>}
        <div className="board-index-dialog-body">
          {available.length > 0 ? (
            <div className="board-index-option-grid">
              {available.map((item) => {
                const isSelected = selectedSet.has(item.code)
                const isUpdating = updatingCode === item.code
                return (
                  <label
                    className={`board-index-option${isSelected ? ' selected' : ''}${isUpdating ? ' updating' : ''}`}
                    key={item.code}
                  >
                    <input
                      type="checkbox"
                      checked={isSelected}
                      aria-label={`${isSelected ? '取消选择' : '选择'}${item.name}`}
                      onChange={() => onToggle(item.code)}
                    />
                    <div className="board-index-option-main">
                      <b>{item.name}</b>
                      <small>
                        {boardCategoryLabel(item.category)} · {item.code}
                        {item.change_pct !== null && item.change_pct !== undefined ? ` · ${signedPercent(item.change_pct)}` : ''}
                      </small>
                    </div>
                    <div className="board-index-option-side">
                      <span className={`board-index-heat${safeNumber(item.heat_score) > 0 ? ' active' : ''}`}>
                        热度 {formatBoardHeat(item.heat_score)}
                      </span>
                    </div>
                  </label>
                )
              })}
            </div>
          ) : (
            <div className="empty">当前没有可选板块指数</div>
          )}
        </div>
        <div className="board-index-dialog-pager">
          <span>第 {currentPage} / {totalPages} 页</span>
          <div>
            <button type="button" onClick={() => onPageChange(currentPage - 1)} disabled={currentPage <= 1}>上一页</button>
            <button type="button" onClick={() => onPageChange(currentPage + 1)} disabled={currentPage >= totalPages}>下一页</button>
          </div>
        </div>
      </section>
    </div>
  )
}

const CROWDING_FACTOR_LABELS: Record<string, string> = {
  top5_amount_concentration: '前5%成交集中',
  turnover_heat: '换手热度',
  amount_expansion: '成交扩张',
  price_strength_breadth: '强势宽度',
  volatility: '波动率',
  comovement: '个股共振',
  market_amount_share: '成交占比',
  relative_momentum_ma20: '相对收益与乖离',
  relative_volatility: '相对波动率',
  member_comovement: '成分共振',
  internal_top5_concentration: '内部前5集中',
  ma20_bias_industry_excess: '乖离与行业超额',
  industry_correlation: '行业相关性',
  valuation: 'PE/PB估值'
}

function crowdingScoreText(score: number | null | undefined) {
  return score === null || score === undefined ? '--' : score.toFixed(1)
}

function crowdingTone(level: string) {
  if (level === '极端拥挤' || level === '高度拥挤') return 'danger'
  if (level === '拥挤') return 'hot'
  if (level === '升温') return 'warm'
  if (level === '冷清') return 'cold'
  return 'normal'
}

function crowdingBackfillText(item: CrowdingItem) {
  if (item.backfill_status === 'pending' || item.backfill_status === 'running') return '历史补齐中'
  if (item.backfill_status === 'partial') return '部分可用'
  if (item.backfill_status === 'failed') return '回补失败'
  if (item.score === null || item.score === undefined) return '数据不足'
  return `${item.level} · ${item.trend}`
}

function MarketMonitor({ active }: { active: boolean }) {
  const monitor = useRefreshableApi<MarketMonitorOverview>(MARKET_MONITOR_PATH)
  const crowding = useRefreshableApi<CrowdingOverview>('/api/crowding/overview')
  const themeCalendar = useRefreshableApi<ThemeCalendarResponse>('/api/theme-calendar?days=60')
  const refreshSettings = useApi<HomepageRefreshSettings>(HOMEPAGE_REFRESH_SETTINGS_PATH)
  const boardIndexSettings = useLazyRefreshableApi<HomepageBoardIndexSettings>(HOMEPAGE_BOARD_INDEX_SETTINGS_PATH)
  const monitorRefreshRef = useRef(monitor.refresh)
  const monitorHasDataRef = useRef(Boolean(monitor.data))
  const monitorFullHydratedRef = useRef(false)
  const monitorFullRefreshInFlightRef = useRef(false)
  const crowdingRefreshRef = useRef(crowding.refresh)
  const crowdingHasDataRef = useRef(Boolean(crowding.data))
  const themeCalendarRefreshRef = useRef(themeCalendar.refresh)
  const themeCalendarHasDataRef = useRef(Boolean(themeCalendar.data))
  const boardDraftDirtyRef = useRef(false)
  const boardDraftCodesRef = useRef<string[]>([])
  const boardToggleRequestRef = useRef(0)
  const boardSaveQueueRef = useRef<Promise<void>>(Promise.resolve())
  const [boardDialogOpen, setBoardDialogOpen] = useState(false)
  const [boardDraftCodes, setBoardDraftCodes] = useState<string[]>([])
  const [boardSearchText, setBoardSearchText] = useState('')
  const [boardPage, setBoardPage] = useState(1)
  const [boardSaveError, setBoardSaveError] = useState('')
  const [boardUpdatingCode, setBoardUpdatingCode] = useState('')
  const [crowdingBoardTab, setCrowdingBoardTab] = useState<'industry' | 'concept'>('industry')
  const [crowdingCode, setCrowdingCode] = useState('')
  const [crowdingMutationError, setCrowdingMutationError] = useState('')
  const [crowdingMutationBusy, setCrowdingMutationBusy] = useState(false)
  const [crowdingStockIdentityHidden, setCrowdingStockIdentityHidden] = useState(false)
  const [selectedCrowdingKey, setSelectedCrowdingKey] = useState('market:all-a')
  const [crowdingHistory, setCrowdingHistory] = useState<CrowdingHistoryResponse | null>(null)
  const [crowdingHistoryError, setCrowdingHistoryError] = useState('')
  const [themeCalendarMode, setThemeCalendarMode] = useState<'leaders' | 'laggards'>('leaders')
  const [themeCalendarEndIndex, setThemeCalendarEndIndex] = useState(-1)
  const [themeCalendarWindow, setThemeCalendarWindow] = useState(7)
  const [selectedThemeCalendarKey, setSelectedThemeCalendarKey] = useState('')
  const [showMonthlyPassLine, setShowMonthlyPassLine] = useState(false)
  const [passLineIsExiting, setPassLineIsExiting] = useState(false)
  const pollSeconds = Math.max(5, Number(refreshSettings.data?.market_monitor_poll_seconds || DEFAULT_HOMEPAGE_REFRESH.market_monitor_poll_seconds))
  const boardHeatPollSeconds = Math.max(10, Number(boardIndexSettings.data?.heat_refresh_seconds || 60))
  const monitorHasData = Boolean(monitor.data)
  const crowdingWatchlistHistoryKey = (crowding.data?.watchlist || [])
    .map((item) => `${item.scope_id}:${item.backfill_status || ''}:${item.history_points ?? 0}:${item.missing_history_dates ?? 0}:${item.trade_date || ''}`)
    .join('|')

  async function refreshMonitorFull() {
    if (monitorFullRefreshInFlightRef.current) return
    monitorFullRefreshInFlightRef.current = true
    try {
      await monitorRefreshRef.current(MARKET_MONITOR_FULL_PATH)
    } finally {
      monitorFullRefreshInFlightRef.current = false
    }
  }

  useEffect(() => {
    monitorRefreshRef.current = monitor.refresh
  }, [monitor.refresh])

  useEffect(() => {
    monitorHasDataRef.current = monitorHasData
  }, [monitorHasData])

  useEffect(() => {
    if (!active) {
      setShowMonthlyPassLine(false)
      setPassLineIsExiting(false)
      return undefined
    }

    let timer: number | undefined
    let transitionTimer: number | undefined
    const stopTimer = () => {
      if (timer !== undefined) {
        window.clearInterval(timer)
        timer = undefined
      }
    }
    const stopTransition = () => {
      if (transitionTimer !== undefined) {
        window.clearTimeout(transitionTimer)
        transitionTimer = undefined
      }
      setPassLineIsExiting(false)
    }
    const switchPassLine = () => {
      if (transitionTimer !== undefined) return
      setPassLineIsExiting(true)
      transitionTimer = window.setTimeout(() => {
        setShowMonthlyPassLine((current) => !current)
        setPassLineIsExiting(false)
        transitionTimer = undefined
      }, 170)
    }
    const startTimer = () => {
      stopTimer()
      if (document.visibilityState !== 'visible') return
      timer = window.setInterval(() => {
        switchPassLine()
      }, 5000)
    }
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        stopTransition()
        setShowMonthlyPassLine(false)
        startTimer()
      } else {
        stopTimer()
        stopTransition()
      }
    }

    startTimer()
    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () => {
      stopTimer()
      stopTransition()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  }, [active])

  useEffect(() => {
    if (!active || !monitorHasData || monitorFullHydratedRef.current) return undefined
    monitorFullHydratedRef.current = true
    const timer = window.setTimeout(() => {
      void refreshMonitorFull()
    }, 10_000)
    return () => window.clearTimeout(timer)
  }, [active, monitorHasData])

  useEffect(() => {
    if (!active || !monitorHasData) return undefined
    const crowdingTimer = window.setTimeout(() => {
      void crowdingRefreshRef.current()
    }, 1600)
    const themeTimer = window.setTimeout(() => {
      void themeCalendarRefreshRef.current()
    }, 2800)
    return () => {
      window.clearTimeout(crowdingTimer)
      window.clearTimeout(themeTimer)
    }
  }, [active, monitorHasData])

  useEffect(() => {
    crowdingRefreshRef.current = crowding.refresh
  }, [crowding.refresh])

  useEffect(() => {
    crowdingHasDataRef.current = Boolean(crowding.data)
  }, [crowding.data])

  useEffect(() => {
    themeCalendarRefreshRef.current = themeCalendar.refresh
  }, [themeCalendar.refresh])

  useEffect(() => {
    themeCalendarHasDataRef.current = Boolean(themeCalendar.data)
  }, [themeCalendar.data])

  useEffect(() => {
    const updateWindow = () => {
      const width = window.innerWidth
      setThemeCalendarWindow(width <= 720 ? 3 : width <= 1100 ? 7 : 10)
    }
    updateWindow()
    window.addEventListener('resize', updateWindow)
    return () => window.removeEventListener('resize', updateWindow)
  }, [])

  useEffect(() => {
    const length = themeCalendar.data?.days.length || 0
    if (!length) {
      setThemeCalendarEndIndex(-1)
      return
    }
    setThemeCalendarEndIndex((current) => current < 0 || current >= length ? length - 1 : current)
  }, [themeCalendar.data?.days.length])

  useEffect(() => {
    if (!active) return undefined
    const [scopeType, scopeId] = selectedCrowdingKey.split(':', 2)
    if (!scopeType || !scopeId) return undefined
    let cancelled = false
    setCrowdingHistoryError('')
    void apiGet<CrowdingHistoryResponse>(
      `/api/crowding/history?scope_type=${encodeURIComponent(scopeType)}&scope_id=${encodeURIComponent(scopeId)}&days=60`,
      { force: true, maxAgeMs: 0 }
    ).then((result) => {
      if (!cancelled) setCrowdingHistory(result)
    }).catch((error) => {
      if (!cancelled) {
        setCrowdingHistory(null)
        setCrowdingHistoryError(error instanceof Error ? error.message : String(error))
      }
    })
    return () => {
      cancelled = true
    }
  }, [active, selectedCrowdingKey, crowding.data?.as_of, crowdingWatchlistHistoryKey])

  useEffect(() => {
    if (!active) return undefined
    const items = crowding.data?.watchlist || []
    const hasRunningBackfill = items.some((item) => item.backfill_status === 'pending' || item.backfill_status === 'running')
    if (!hasRunningBackfill) return undefined
    const timer = window.setInterval(() => {
      invalidateApiCache('/api/crowding')
      void crowdingRefreshRef.current()
    }, 5000)
    return () => window.clearInterval(timer)
  }, [active, crowding.data?.watchlist, crowding.data?.as_of])

  useEffect(() => {
    boardDraftCodesRef.current = boardDraftCodes
  }, [boardDraftCodes])

  useEffect(() => {
    if (!active) return undefined
    const refreshWhenVisible = () => {
      if (document.visibilityState === 'visible') {
        if (monitorHasDataRef.current) {
          if (monitorFullHydratedRef.current) {
            void refreshMonitorFull()
          } else {
            void monitorRefreshRef.current()
          }
        }
        if (crowdingHasDataRef.current) void crowdingRefreshRef.current()
        if (themeCalendarHasDataRef.current) void themeCalendarRefreshRef.current()
      }
    }
    const timer = window.setInterval(refreshWhenVisible, pollSeconds * 1000)
    window.addEventListener('focus', refreshWhenVisible)
    document.addEventListener('visibilitychange', refreshWhenVisible)
    if (monitorHasDataRef.current) refreshWhenVisible()
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refreshWhenVisible)
      document.removeEventListener('visibilitychange', refreshWhenVisible)
    }
  }, [active, pollSeconds])

  useEffect(() => {
    if (boardDialogOpen) {
      const selectedCodes = boardIndexSettings.data?.selected_codes || monitor.data?.custom_board_indexes.map((item) => item.code) || []
      boardDraftDirtyRef.current = false
      boardDraftCodesRef.current = selectedCodes
      setBoardDraftCodes(selectedCodes)
      setBoardSearchText('')
      setBoardPage(1)
      setBoardSaveError('')
    } else {
      boardDraftDirtyRef.current = false
    }
  }, [boardDialogOpen])

  useEffect(() => {
    if (boardDialogOpen && !boardDraftDirtyRef.current) {
      const selectedCodes = boardIndexSettings.data?.selected_codes || monitor.data?.custom_board_indexes.map((item) => item.code) || []
      boardDraftCodesRef.current = selectedCodes
      setBoardDraftCodes(selectedCodes)
    }
  }, [boardDialogOpen, boardIndexSettings.data?.selected_codes])

  useEffect(() => {
    if (!active || !boardDialogOpen) return undefined
    const refreshBoardSettings = () => {
      void boardIndexSettings.refresh(`${HOMEPAGE_BOARD_INDEX_SETTINGS_PATH}?refresh_key=${Date.now()}`)
    }
    refreshBoardSettings()
    const timer = window.setInterval(refreshBoardSettings, boardHeatPollSeconds * 1000)
    return () => window.clearInterval(timer)
  }, [active, boardDialogOpen, boardHeatPollSeconds])

  async function toggleBoardCode(code: string) {
    boardDraftDirtyRef.current = true
    const requestId = boardToggleRequestRef.current + 1
    boardToggleRequestRef.current = requestId
    const previousCodes = boardDraftCodesRef.current
    const nextCodes = previousCodes.includes(code)
      ? previousCodes.filter((item) => item !== code)
      : [...previousCodes, code]
    boardDraftCodesRef.current = nextCodes
    setBoardDraftCodes(nextCodes)
    setBoardUpdatingCode(code)
    setBoardSaveError('')
    const persistSelection = async () => {
      try {
        const saved = await apiPatch<HomepageBoardIndexSettings>(HOMEPAGE_BOARD_INDEX_SETTINGS_PATH, {
          selected_codes: nextCodes
        })
        invalidateApiCache('/api/realtime/market-monitor')
        invalidateApiCache(HOMEPAGE_BOARD_INDEX_SETTINGS_PATH)
        if (requestId !== boardToggleRequestRef.current) return
        boardDraftCodesRef.current = saved.selected_codes
        setBoardDraftCodes(saved.selected_codes)
        const [refreshedSettings] = await Promise.all([
          boardIndexSettings.refresh(`${HOMEPAGE_BOARD_INDEX_SETTINGS_PATH}?refresh_key=${Date.now()}`),
          monitor.refresh(MARKET_MONITOR_FULL_PATH)
        ])
        if (requestId !== boardToggleRequestRef.current) return
        if (refreshedSettings?.selected_codes) {
          boardDraftCodesRef.current = refreshedSettings.selected_codes
          setBoardDraftCodes(refreshedSettings.selected_codes)
        }
        boardDraftDirtyRef.current = false
      } catch (error) {
        if (requestId !== boardToggleRequestRef.current) return
        boardDraftCodesRef.current = previousCodes
        setBoardDraftCodes(previousCodes)
        setBoardSaveError(error instanceof Error ? error.message : String(error))
      } finally {
        if (requestId === boardToggleRequestRef.current) {
          boardDraftDirtyRef.current = false
          setBoardUpdatingCode('')
        }
      }
    }
    const queuedSave = boardSaveQueueRef.current.then(persistSelection, persistSelection)
    boardSaveQueueRef.current = queuedSave.catch(() => undefined)
    await queuedSave
  }

  async function saveCrowdingWatchlist(codes: string[]) {
    setCrowdingMutationBusy(true)
    setCrowdingMutationError('')
    try {
      await apiPatch<CrowdingWatchlistResponse>('/api/crowding/watchlist', { codes })
      invalidateApiCache('/api/crowding')
      await crowding.refresh()
      void apiPost<CrowdingOverview>('/api/crowding/watchlist/refresh')
        .then(() => {
          invalidateApiCache('/api/crowding')
          void crowding.refresh()
        })
        .catch((error) => {
          console.warn('crowding watchlist refresh failed', error)
        })
    } catch (error) {
      setCrowdingMutationError(error instanceof Error ? error.message : String(error))
    } finally {
      setCrowdingMutationBusy(false)
    }
  }

  async function addCrowdingCode() {
    const code = crowdingCode.trim()
    if (!/^\d{6}$/.test(code)) {
      setCrowdingMutationError('请输入六位A股代码')
      return
    }
    const current = crowding.data?.watchlist.map((item) => item.scope_id) || []
    if (current.includes(code)) {
      setCrowdingMutationError('该股票已在跟踪列表中')
      return
    }
    await saveCrowdingWatchlist([...current, code])
    setCrowdingCode('')
  }

  async function removeCrowdingCode(code: string) {
    const current = crowding.data?.watchlist.map((item) => item.scope_id) || []
    await saveCrowdingWatchlist(current.filter((item) => item !== code))
    if (selectedCrowdingKey === `stock:${code}`) setSelectedCrowdingKey('market:all-a')
  }

  if (!monitor.data) {
    return <LoadingBlock error={monitor.error} />
  }

  const breadth = asRecord(monitor.data.breadth)
  const advanceCount = pickNumericValue(breadth, ['advance_count', 'up_count'])
  const flatCount = pickNumericValue(breadth, ['flat_count', 'unchanged_count'])
  const declineCount = pickNumericValue(breadth, ['decline_count', 'down_count'])
  const turnoverAmount = pickNumericValue(breadth, ['turnover_amount', 'amount'])
  const previousTurnoverAmount = pickNumericValue(breadth, [
    'previous_turnover_amount',
    'previous_same_time_turnover_amount',
    'prev_turnover_amount',
    'yesterday_same_time_turnover_amount'
  ])
  const turnoverDelta = Number.isFinite(turnoverAmount) && Number.isFinite(previousTurnoverAmount)
    ? turnoverAmount - previousTurnoverAmount
    : Number.NaN
  const previousTurnoverReferenceDate = textValue(breadth.previous_turnover_reference_date, '')
  const previousTurnoverExpectedDate = textValue(breadth.previous_turnover_expected_date, '')
  const previousTurnoverLabel = previousTurnoverReferenceDate
    ? `较 ${previousTurnoverReferenceDate.slice(5).replace('-', '/')} 同刻`
    : previousTurnoverExpectedDate
      ? `缺少 ${previousTurnoverExpectedDate.slice(5).replace('-', '/')} 对照`
      : '较上一交易日同刻'
  const totalBreadth = Math.max(advanceCount, 0) + Math.max(flatCount, 0) + Math.max(declineCount, 0)
  const advanceRatio = totalBreadth > 0 ? (Math.max(advanceCount, 0) / totalBreadth) * 100 : 0
  const flatRatio = totalBreadth > 0 ? (Math.max(flatCount, 0) / totalBreadth) * 100 : 0
  const declineRatio = totalBreadth > 0 ? (Math.max(declineCount, 0) / totalBreadth) * 100 : 0
  const breadthCacheAge = pickNumericValue(breadth, ['cache_age_seconds'])
  const breadthIsStale = breadth.is_stale === true || textValue(breadth.status, '') === '过期'
  const passReturnPct = pickNumericValue(breadth, ['pass_return_pct'])
  const passReturnStatus = textValue(breadth.pass_return_status, Number.isFinite(passReturnPct) ? '有效' : '数据不足')
  const passReturnIsStale = breadth.pass_return_is_stale === true || passReturnStatus === '过期'
  const passReturnTone = !Number.isFinite(passReturnPct)
    ? 'missing'
    : passReturnPct > 0
      ? 'positive'
      : passReturnPct < 0
        ? 'negative'
        : 'flat'
  const monthlyPassLine = monitor.data.monthly_pass_line
  const monthlyPassReturnPct = typeof monthlyPassLine?.pass_return_pct === 'number'
    ? monthlyPassLine.pass_return_pct
    : Number.NaN
  const displayedPassReturnPct = showMonthlyPassLine ? monthlyPassReturnPct : passReturnPct
  const displayedPassReturnStatus = showMonthlyPassLine
    ? monthlyPassLine?.status || '数据不足'
    : passReturnStatus
  const displayedPassReturnIsStale = showMonthlyPassLine
    ? monthlyPassLine?.is_stale === true
    : passReturnIsStale
  const displayedPassReturnTone = !Number.isFinite(displayedPassReturnPct)
    ? 'missing'
    : displayedPassReturnPct > 0
      ? 'positive'
      : displayedPassReturnPct < 0
        ? 'negative'
        : 'flat'
  const displayedPassReturnText = Number.isFinite(displayedPassReturnPct)
    ? (displayedPassReturnPct > 0 ? '+' : '') + displayedPassReturnPct.toFixed(2) + '%'
    : '--'
  const displayedPassReturnLabel = showMonthlyPassLine ? '本月韭菜及格线' : '今日韭菜及格线'
  const displayedPassReturnMeta = showMonthlyPassLine && monthlyPassLine
    ? '已统计 ' + monthlyPassLine.sample_day_count + '/' + monthlyPassLine.expected_trading_day_count + ' 个交易日'
    : ''
  const emotion = asRecord(monitor.data.emotion_summary)
  const compositeEmotionLatest = asRecord(emotion.composite_latest)
  const compositeEmotionPrevious = asRecord(emotion.composite_previous)
  const emotionLatest = asRecord(emotion.latest)
  const emotionScoreSource = Object.keys(compositeEmotionLatest).length > 0 ? compositeEmotionLatest : emotionLatest
  const previousEmotionScore = pickNumericValue(compositeEmotionPrevious, ['score'])
  const emotionScore = pickNumericValue(emotionScoreSource, ['score'])
  const emotionLabel = textValue(emotionScoreSource.level || emotionScoreSource.tone, '暂无')
  const emotionTone = emotionToneClass(emotionScoreSource.tone)
  const emotionScoreText = Number.isFinite(emotionScore) ? Math.round(emotionScore).toString() : '--'
  const previousEmotionScoreText = Number.isFinite(previousEmotionScore) ? Math.round(previousEmotionScore).toString() : '--'
  const emotionGradient = Number.isFinite(previousEmotionScore) && Number.isFinite(emotionScore)
    ? `linear-gradient(105deg, ${emotionScoreColor(previousEmotionScore)} 0%, ${emotionScoreColor(emotionScore)} 100%)`
    : Number.isFinite(emotionScore)
      ? emotionScoreColor(emotionScore)
      : undefined
  const serverCustomBoardIndexes = monitor.data.custom_board_indexes || []
  const boardDefinitionsByCode = new Map(
    (boardIndexSettings.data?.available_indices || []).map((item) => [item.code, item])
  )
  const serverCustomBoardIndexesByCode = new Map(serverCustomBoardIndexes.map((item) => [item.code, item]))
  const hasLocalBoardSelection = boardDialogOpen || Boolean(boardIndexSettings.data) || boardDraftCodes.length > 0
  const displayBoardCodes = hasLocalBoardSelection
    ? boardDraftCodes
    : serverCustomBoardIndexes.map((item) => item.code)
  const customBoardIndexes = displayBoardCodes
    .map((code) => {
      const serverItem = serverCustomBoardIndexesByCode.get(code)
      if (serverItem) return serverItem
      const boardDefinition = boardDefinitionsByCode.get(code)
      return boardDefinition ? boardDefinitionToIndexQuote(boardDefinition, boardIndexSettings.data) : undefined
    })
    .filter((item): item is MarketMonitorIndexQuote => Boolean(item))
  const indexItems = [
    ...monitor.data.indexes.map((item) => ({ item, custom: false })),
    ...customBoardIndexes.map((item) => ({ item, custom: true }))
  ]
  const indexPlaceholderCount = customBoardIndexes.length > 0 ? (4 - (indexItems.length % 4)) % 4 : 0
  const riskOpportunity = monitor.data.risk_opportunity
  const formatRiskOpportunityTransition = (
    current: number | null | undefined,
    previous: number | null | undefined,
    options: { digits?: number; suffix?: string } = {}
  ) => {
    if (current === null || current === undefined) return '--'
    const digits = options.digits ?? 0
    const suffix = options.suffix ?? ''
    const currentText = `${Math.round(current).toFixed(digits)}${suffix}`
    if (previous === null || previous === undefined || Math.round(previous) === Math.round(current)) {
      return currentText
    }
    const previousText = `${Math.round(previous).toFixed(digits)}${suffix}`
    return `${previousText} → ${currentText}`
  }
  const themeState = riskOpportunity?.theme_state
  const themeLeaderText = themeState?.leaders?.length
    ? themeState.leaders.slice(0, 3).map((item) => item.name).join('、')
    : '暂无明确主线'
  const riskScoreText = formatRiskOpportunityTransition(riskOpportunity?.risk_score, riskOpportunity?.previous_risk_score)
  const opportunityScoreText = formatRiskOpportunityTransition(riskOpportunity?.opportunity_score, riskOpportunity?.previous_opportunity_score)
  const marketEffects = riskOpportunity?.market_effects
  const profitEffectText = formatRiskOpportunityTransition(marketEffects?.profit.score, marketEffects?.profit.previous_score)
  const lossEffectText = formatRiskOpportunityTransition(marketEffects?.loss.score, marketEffects?.loss.previous_score)
  const profitEffectDisplayText = marketEffects?.profit.score === null || marketEffects?.profit.score === undefined
    ? marketEffects?.profit.previous_score !== null && marketEffects?.profit.previous_score !== undefined
      ? `${Math.round(marketEffects.profit.previous_score)}`
      : '--'
    : profitEffectText
  const lossEffectDisplayText = marketEffects?.loss.score === null || marketEffects?.loss.score === undefined
    ? marketEffects?.loss.previous_score !== null && marketEffects?.loss.previous_score !== undefined
      ? `${Math.round(marketEffects.loss.previous_score)}`
      : '--'
    : lossEffectText
  const profitEffectSummary = marketEffects?.profit.score === null || marketEffects?.profit.score === undefined
    ? marketEffects?.profit.previous_score !== null && marketEffects?.profit.previous_score !== undefined
      ? `上日冻结 · ${marketEffects.data_status}`
      : marketEffects?.data_status || '数据不足'
    : `${marketEffects.profit.level} · ${marketEffects.data_status}`
  const lossEffectSummary = marketEffects?.loss.score === null || marketEffects?.loss.score === undefined
    ? marketEffects?.loss.previous_score !== null && marketEffects?.loss.previous_score !== undefined
      ? `上日冻结 · ${marketEffects.data_status}`
      : marketEffects?.data_status || '数据不足'
    : `${marketEffects.loss.level} · ${marketEffects.data_status}`
  const modelValidationText = riskOpportunity
    ? `模型验证：${riskOpportunity.validation_status} · 正式样本${riskOpportunity.validation_samples}/120\n${riskOpportunity.validation_evidence}`
    : '模型验证：等待首个快照'
  const historicalAudit = riskOpportunity?.historical_audit
  const historicalAuditText = historicalAudit
    ? `历史重放：${historicalAudit.status} · 日终样本${historicalAudit.replayed_rows}\n${historicalAudit.risk_conclusion}\n${historicalAudit.opportunity_conclusion}`
    : '历史重放：尚未生成审计结论'
  const riskIndexTitle = `风险指数分级：\n0-25：低风险\n26-45：正常\n46-65：风险升温\n66-80：高风险\n81-100：极端风险\n\n${historicalAuditText}\n\n${modelValidationText}`
  const opportunityIndexTitle = `机遇指数分级：\n0-29：机会稀缺\n30-49：观察\n50-69：机会积累\n70-84：主升机会\n85-100：强主升机会\n\n${historicalAuditText}\n\n${modelValidationText}`
  const profitEffectTitle = '赚钱指数分级：\n0-39：弱\n40-69：中\n70-100：强'
  const lossEffectTitle = '亏钱指数分级：\n0-39：低\n40-69：中\n70-100：高'
  const recommendedPositionText = formatRiskOpportunityTransition(
    riskOpportunity?.recommended_position,
    riskOpportunity?.previous_recommended_position,
    { suffix: '%' }
  )
  // Compare recommendations across trading days. Actual portfolio settings are
  // execution state and must not be mixed into the model's recommendation trend.
  const displayPositionText = recommendedPositionText
  const positionSummaryText = riskOpportunity
    ? `大盘${riskOpportunity.market_stage} / ${themeState?.state || '题材数据不足'}`
    : '等待首个快照'
  const positionTitle = historicalAudit
    ? `上一交易日建议仓位 → 今日建议仓位；${historicalAudit.position_conclusion}`
    : '上一交易日建议仓位 → 今日建议仓位；周期路径：底部筑底、复苏启动、主升浪、高位狂热、见顶分歧、下跌回落、恐慌杀跌'
  const cyclePosition = riskOpportunity?.cycle_position
  const cycleAnchorText = cyclePosition?.position_60 !== null && cyclePosition?.position_60 !== undefined
    && cyclePosition?.position_120 !== null && cyclePosition?.position_120 !== undefined
    && cyclePosition?.position_250 !== null && cyclePosition?.position_250 !== undefined
    ? `60日${Math.round(cyclePosition.position_60)}% · 120日${Math.round(cyclePosition.position_120)}% · 250日${Math.round(cyclePosition.position_250)}% · ${cyclePosition.long_cycle_state}`
    : '等待上证60/120/250日周期位置'
  const crowdingOverview = crowding.data
  const crowdingMarket = crowdingOverview?.market
  const crowdingBoards = (crowdingBoardTab === 'industry'
    ? crowdingOverview?.industry_rankings || []
    : crowdingOverview?.concept_rankings || [])
    .filter((item) => item.score !== null && item.score !== undefined)
  const allCrowdingItems = crowdingOverview
    ? [crowdingOverview.market, ...crowdingOverview.industry_rankings, ...crowdingOverview.concept_rankings, ...crowdingOverview.watchlist]
    : []
  const selectedCrowdingItem = allCrowdingItems.find(
    (item) => `${item.scope_type}:${item.scope_id}` === selectedCrowdingKey
  ) || crowdingMarket
  const crowdingMarketBoardInterval = Math.max(1, Number(crowdingOverview?.update_policy?.market_board_interval_minutes || 15))
  const crowdingStockMode = crowdingOverview?.update_policy?.stock_mode || '正式日K'
  const crowdingSnapshotStatus = crowdingOverview
    ? crowdingOverview.trade_date || '盘中快照'
    : '快照读取中'
  const themeCalendarDays = themeCalendar.data?.days || []
  const themeCalendarMinIndex = Math.min(Math.max(0, themeCalendarWindow - 1), Math.max(0, themeCalendarDays.length - 1))
  const resolvedThemeCalendarEnd = themeCalendarDays.length
    ? Math.max(themeCalendarMinIndex, Math.min(themeCalendarEndIndex < 0 ? themeCalendarDays.length - 1 : themeCalendarEndIndex, themeCalendarDays.length - 1))
    : -1
  const visibleThemeCalendarDays = resolvedThemeCalendarEnd >= 0
    ? themeCalendarDays.slice(Math.max(0, resolvedThemeCalendarEnd - themeCalendarWindow + 1), resolvedThemeCalendarEnd + 1)
    : []
  const themeCalendarWindowStart = Math.max(0, resolvedThemeCalendarEnd - themeCalendarWindow + 1)
  const themeCalendarScrollableRange = Math.max(0, themeCalendarDays.length - themeCalendarWindow)
  const themeCalendarThumbPercent = themeCalendarDays.length
    ? Math.min(100, Math.max(12, (themeCalendarWindow / themeCalendarDays.length) * 100))
    : 100
  const themeCalendarThumbLeftPercent = themeCalendarScrollableRange
    ? (themeCalendarWindowStart / themeCalendarScrollableRange) * (100 - themeCalendarThumbPercent)
    : 0
  const moveThemeCalendarFromPointer = (clientX: number, track: HTMLDivElement) => {
    if (!themeCalendarScrollableRange) return
    const rect = track.getBoundingClientRect()
    const thumbWidth = rect.width * (themeCalendarThumbPercent / 100)
    const travel = Math.max(1, rect.width - thumbWidth)
    const offset = Math.min(Math.max(clientX - rect.left - thumbWidth / 2, 0), travel)
    const startIndex = Math.round((offset / travel) * themeCalendarScrollableRange)
    setThemeCalendarEndIndex(startIndex + themeCalendarWindow - 1)
  }
  let selectedThemeCalendarItem: ThemeLeadershipItem | undefined
  let selectedThemeCalendarDate = ''
  let selectedThemeCalendarSnapshot: 'official' | 'intraday_estimate' | '' = ''
  for (const day of themeCalendarDays) {
    const items = themeCalendarMode === 'leaders' ? day.leaders : day.laggards
    const match = items.find((item) => `${day.trade_date}:${themeCalendarMode}:${item.theme_id}` === selectedThemeCalendarKey)
    if (match) {
      selectedThemeCalendarItem = match
      selectedThemeCalendarDate = day.trade_date
      selectedThemeCalendarSnapshot = day.snapshot_type
      break
    }
  }
  const selectedThemeCalendarThemeId = selectedThemeCalendarItem?.theme_id || ''

  return (
    <div className="market-monitor market-monitor-board">
      <div className="market-secondary-row">
        <section className="market-breadth-board" aria-label="市场宽度与今日韭菜及格线">
          <div className="market-breadth-main">
            <div className="market-breadth-labels">
              <div className="market-breadth-up">
                <span>上涨</span>
                <strong>{formatMarketCount(advanceCount)}家</strong>
              </div>
              <div className="market-breadth-down">
                <span>下跌</span>
                <strong>{formatMarketCount(declineCount)}家</strong>
              </div>
            </div>
            <div className="market-breadth-bar" aria-label={`上涨 ${formatMarketCount(advanceCount)} 家，平盘 ${formatMarketCount(flatCount)} 家，下跌 ${formatMarketCount(declineCount)} 家`}>
              <span className="market-breadth-bar-up" style={{ width: `${advanceRatio}%` }} />
              <span className="market-breadth-bar-flat" style={{ width: `${flatRatio}%` }} />
              <span className="market-breadth-bar-down" style={{ width: `${declineRatio}%` }} />
            </div>
            <div className="market-turnover-row">
              <div>
                <span>实时成交额</span>
                <strong>{Number.isFinite(turnoverAmount) ? formatAmount(turnoverAmount) : '暂无'}</strong>
                {breadthIsStale && <em>{formatMarketCacheAge(breadthCacheAge)}</em>}
              </div>
              <div className={Number.isFinite(turnoverDelta) ? (turnoverDelta >= 0 ? 'rank-up' : 'rank-down') : ''}>
                <span>{previousTurnoverLabel}</span>
                <strong>{Number.isFinite(turnoverDelta) ? `${turnoverDelta >= 0 ? '+' : ''}${formatAmount(turnoverDelta)}` : '暂无对照'}</strong>
              </div>
            </div>
          </div>
          <div
            role="group"
            aria-label={displayedPassReturnLabel}
            className={'market-pass-line market-pass-line-' + displayedPassReturnTone + (displayedPassReturnIsStale ? ' is-stale' : '')}
            title={showMonthlyPassLine
              ? '本月每个有效交易日的今日韭菜及格线简单累加，不进行复利计算'
              : '有效A股剔除无成交及涨跌幅达到正负10%的样本后，取当日涨跌幅中位数'}
          >
            <div
              className={'market-pass-line-content' + (passLineIsExiting ? ' is-exiting' : '')}
              key={showMonthlyPassLine ? 'monthly' : 'daily'}
            >
              <div className="market-pass-line-head">
                <span>{displayedPassReturnLabel}</span>
                <em>{displayedPassReturnStatus}</em>
              </div>
              <strong>{displayedPassReturnText}</strong>
              {displayedPassReturnMeta && <small>{displayedPassReturnMeta}</small>}
            </div>
          </div>
        </section>

        <section
          className={`market-emotion-card market-emotion-${emotionTone}`}
          aria-label="情绪值"
          style={emotionGradient ? { background: emotionGradient } : undefined}
        >
          <strong>{previousEmotionScoreText}<i>→</i>{emotionScoreText}</strong>
          <em>{emotionLabel}</em>
        </section>
      </div>

      <div className="market-top-row">
        <section className="market-index-band" aria-label="市场指数">
          <button
            type="button"
            className="market-index-fold-trigger"
            title="扩展更多指数"
            aria-label="扩展更多指数"
            onClick={() => setBoardDialogOpen(true)}
          />
          <div className="market-index-strip">
            {indexItems.map(({ item, custom }) => (
              <article
                className={`market-index-chip${custom ? ' market-custom-index-chip' : ''}`}
                key={`${custom ? 'custom' : 'core'}-${item.code}`}
                title={`${item.message || item.source}${item.updated_at ? ` · ${compactDateTime(item.updated_at)}` : ''}`}
              >
                <b>{item.name || item.code}</b>
                <strong>{custom && item.status === '过期' ? '过期缓存' : item.latest ?? (custom ? '待刷新' : '暂无')}</strong>
                <em className={item.change_pct === null || item.change_pct === undefined ? '' : safeNumber(item.change_pct) >= 0 ? 'rank-up' : 'rank-down'}>
                  {custom && (item.change_pct === null || item.change_pct === undefined)
                    ? item.status === '过期' ? '待刷新' : boardCategoryLabel(item.category || '')
                    : signedPercent(item.change_pct)}
                </em>
                {custom && (
                  <div
                    className="market-index-breadth"
                    aria-label={`${item.name || item.code}上涨下跌与上涨宽度`}
                  >
                    <span className="market-index-advance">涨 {item.advance_count ?? '--'}</span>
                    <span className="market-index-decline">跌 {item.decline_count ?? '--'}</span>
                    <span className="market-index-breadth-ratio">
                      宽度 {item.breadth_ratio === null || item.breadth_ratio === undefined ? '--' : `${item.breadth_ratio.toFixed(1)}%`}
                    </span>
                  </div>
                )}
              </article>
            ))}
            {Array.from({ length: indexPlaceholderCount }).map((_, index) => (
              <article
                className="market-index-chip market-index-chip-placeholder"
                key={`index-placeholder-${index}`}
                aria-hidden="true"
              />
            ))}
          </div>
        </section>
      </div>

      <section className="market-risk-opportunity-band" aria-label="市场风险、机遇与建议仓位">
        <div className="market-model-metric market-model-risk" title={riskIndexTitle}>
          <span>风险指数</span>
          <strong>{riskScoreText}</strong>
          <em>{riskOpportunity?.risk_level || '数据不足'}</em>
        </div>
        <div className="market-model-metric market-model-opportunity" title={opportunityIndexTitle}>
          <span>机遇指数</span>
          <strong>{opportunityScoreText}</strong>
          <em>{riskOpportunity?.opportunity_level || '数据不足'}</em>
        </div>
        <div className="market-model-metric market-model-profit" title={profitEffectTitle}>
          <span>赚钱指数</span>
          <strong>{profitEffectDisplayText}</strong>
          <em>{profitEffectSummary}</em>
        </div>
        <div className="market-model-metric market-model-loss" title={lossEffectTitle}>
          <span>亏钱指数</span>
          <strong>{lossEffectDisplayText}</strong>
          <em>{lossEffectSummary}</em>
        </div>
          <div
            className="market-model-metric market-model-position"
            title={positionTitle}
          >
            <span>建议仓位</span>
          <strong>{displayPositionText}</strong>
          <em>{positionSummaryText}</em>
        </div>
        <div className="market-model-status">
          <strong>{cycleAnchorText}</strong>
          <em>{themeState && themeState.state !== '数据不足'
            ? `领先题材：${themeLeaderText} · ${themeState.confirmation_days}/3日确认`
            : cyclePosition?.reasons?.[1] || riskOpportunity?.warnings?.[0] || '稳定行情因子每5分钟更新'}</em>
          {riskOpportunity?.as_of && <time>{compactDateTime(riskOpportunity.as_of)}</time>}
        </div>
      </section>

      <section className="market-crowding-band" aria-label="拥挤度">
        <header className="market-crowding-head">
          <div>
            <span>拥挤度</span>
            <strong>{crowdingSnapshotStatus}</strong>
          </div>
          <div className="market-crowding-source-state">
            <em>每{crowdingMarketBoardInterval}分钟更新</em>
            {crowdingOverview?.as_of && <time>{compactDateTime(crowdingOverview.as_of)}</time>}
          </div>
        </header>

        <div className="market-crowding-layout">
          <button
            type="button"
            className={`market-crowding-market crowding-tone-${crowdingTone(crowdingMarket?.level || '')}`}
            onClick={() => setSelectedCrowdingKey('market:all-a')}
            aria-pressed={selectedCrowdingKey === 'market:all-a'}
          >
            <span>大盘拥挤度</span>
            <strong>{crowdingScoreText(crowdingMarket?.score)}</strong>
            <b>{crowdingMarket?.score === null || crowdingMarket?.score === undefined
              ? '数据不足'
              : `${crowdingMarket.level} · ${crowdingMarket.side}`}</b>
            <dl>
              <div><dt>五日变化</dt><dd>{crowdingMarket?.trend || '数据不足'}</dd></div>
              <div><dt>前5%成交集中</dt><dd>{crowdingMarket?.raw_concentration === null || crowdingMarket?.raw_concentration === undefined ? '--' : `${(crowdingMarket.raw_concentration * 100).toFixed(1)}%`}</dd></div>
              <div><dt>市场覆盖</dt><dd>{crowdingMarket ? `${Math.round(crowdingMarket.coverage * 100)}%` : '--'}</dd></div>
            </dl>
          </button>

          <div className="market-crowding-boards">
            <div className="market-crowding-tabs" role="tablist" aria-label="板块拥挤度榜类型">
              <button type="button" className={crowdingBoardTab === 'industry' ? 'active' : ''} onClick={() => setCrowdingBoardTab('industry')}>申万一级</button>
              <button type="button" className={crowdingBoardTab === 'concept' ? 'active' : ''} onClick={() => setCrowdingBoardTab('concept')}>概念板块</button>
            </div>
            <div className="market-crowding-ranking" role="list">
              {crowdingBoards.length > 0 ? crowdingBoards.slice(0, 12).map((item, index) => (
                <button
                  type="button"
                  key={`${item.scope_type}-${item.scope_id}`}
                  onClick={() => setSelectedCrowdingKey(`${item.scope_type}:${item.scope_id}`)}
                  className={`${selectedCrowdingKey === `${item.scope_type}:${item.scope_id}` ? 'active ' : ''}crowding-tone-${crowdingTone(item.level)}`}
                  role="listitem"
                >
                  <i>{index + 1}</i>
                  <span>{item.scope_name}</span>
                  <b>{crowdingScoreText(item.score)}</b>
                  <em>{item.trend}</em>
                </button>
              )) : <p>{crowdingOverview ? '板块历史或成分快照不足' : '正在读取板块榜'}</p>}
            </div>
          </div>

          <div className="market-crowding-watchlist">
            <div className="market-crowding-watchlist-form">
              <div className="market-crowding-watchlist-title">
                <label htmlFor="crowding-stock-code">个股拥挤度 <small>{crowdingStockMode}</small></label>
                <button
                  type="button"
                  className={`market-crowding-privacy-toggle${crowdingStockIdentityHidden ? ' active' : ''}`}
                  onClick={() => setCrowdingStockIdentityHidden((value) => !value)}
                  title={crowdingStockIdentityHidden ? '显示个股名称和代码' : '隐藏个股名称和代码'}
                  aria-label={crowdingStockIdentityHidden ? '显示个股名称和代码' : '隐藏个股名称和代码'}
                  aria-pressed={crowdingStockIdentityHidden}
                >
                  <span aria-hidden="true">{crowdingStockIdentityHidden ? '⊘' : '◉'}</span>
                </button>
              </div>
              <div className="market-crowding-watchlist-actions">
                <input
                  id="crowding-stock-code"
                  value={crowdingCode}
                  inputMode="numeric"
                  maxLength={6}
                  placeholder="六位代码"
                  onChange={(event) => setCrowdingCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') void addCrowdingCode()
                  }}
                />
                <button type="button" onClick={() => void addCrowdingCode()} disabled={crowdingMutationBusy} title="添加跟踪股票">+</button>
              </div>
            </div>
            {crowdingMutationError && <p className="market-crowding-error">{crowdingMutationError}</p>}
            <div className="market-crowding-stock-list">
              {(crowdingOverview?.watchlist || []).map((item) => (
                <div key={item.scope_id} className={selectedCrowdingKey === `stock:${item.scope_id}` ? 'active' : ''}>
                  <button type="button" onClick={() => setSelectedCrowdingKey(`stock:${item.scope_id}`)}>
                    <span>
                      {crowdingStockIdentityHidden ? '****' : item.scope_name}
                      <small>
                        {crowdingStockIdentityHidden ? '****' : item.scope_id} · {item.snapshot_type} {item.trade_date || '待回补'}
                        {item.backfill_status && item.backfill_status !== 'done' ? ` · 历史${item.history_points ?? 0}/120` : ''}
                      </small>
                    </span>
                    <b>{crowdingScoreText(item.score)}</b>
                    <em>{crowdingBackfillText(item)}</em>
                  </button>
                  <button
                    type="button"
                    className="market-crowding-remove"
                    onClick={() => void removeCrowdingCode(item.scope_id)}
                    disabled={crowdingMutationBusy}
                    title={crowdingStockIdentityHidden ? '删除****' : `删除${item.scope_name}`}
                    aria-label={crowdingStockIdentityHidden ? '删除****' : `删除${item.scope_name}`}
                  >×</button>
                </div>
              ))}
              {crowdingOverview && crowdingOverview.watchlist.length === 0 && <p>输入代码开始跟踪，最多30只</p>}
            </div>
          </div>
        </div>

        <div className="market-crowding-detail">
          <div className="market-crowding-detail-copy">
            <span>因子贡献</span>
            <strong>
              {crowdingStockIdentityHidden && selectedCrowdingItem?.scope_type === 'stock' ? '****' : selectedCrowdingItem?.scope_name || '全A'} · {crowdingScoreText(selectedCrowdingItem?.score)}分
              {selectedCrowdingItem && <small>{selectedCrowdingItem.snapshot_type} · {selectedCrowdingItem.trade_date}</small>}
            </strong>
            <div className="market-crowding-factors">
              {(selectedCrowdingItem?.components || []).map((component) => (
                <div key={component.id} className={component.available ? '' : 'missing'}>
                  <span>{CROWDING_FACTOR_LABELS[component.id] || component.id}</span>
                  <b>{component.score === null || component.score === undefined ? '缺失' : component.score.toFixed(1)}</b>
                  <em>权重 {Math.round(component.weight * 100)}%</em>
                </div>
              ))}
              {selectedCrowdingItem && selectedCrowdingItem.components.length === 0 && <p>完成历史初始化后显示因子贡献</p>}
            </div>
            {(selectedCrowdingItem?.warnings || crowdingOverview?.warnings || []).slice(0, 2).map((warning) => <p className="market-crowding-warning" key={warning}>{warning}</p>)}
          </div>
          <div className="market-crowding-chart-wrap">
            <span>最近60日</span>
            {crowdingHistoryError
              ? <p>{crowdingHistoryError}</p>
              : <CrowdingHistoryChart points={crowdingHistory?.points || []} />}
          </div>
        </div>
      </section>

      <section className="market-theme-calendar-band" aria-label="主线日历">
        <header className="market-theme-calendar-head">
          <div>
            <span>主线日历</span>
          </div>
          <div className="market-theme-calendar-modes" role="tablist" aria-label="主线板块方向">
            <button
              type="button"
              role="tab"
              aria-selected={themeCalendarMode === 'leaders'}
              className={themeCalendarMode === 'leaders' ? 'active leader' : ''}
              onClick={() => {
                setThemeCalendarMode('leaders')
                setSelectedThemeCalendarKey('')
              }}
            >领涨前5</button>
            <button
              type="button"
              role="tab"
              aria-selected={themeCalendarMode === 'laggards'}
              className={themeCalendarMode === 'laggards' ? 'active laggard' : ''}
              onClick={() => {
                setThemeCalendarMode('laggards')
                setSelectedThemeCalendarKey('')
              }}
            >领跌前5</button>
          </div>
        </header>

        {themeCalendar.error ? (
          <p className="market-theme-calendar-empty">{themeCalendar.error}</p>
        ) : visibleThemeCalendarDays.length ? (
          <>
            <div
              className={`market-theme-calendar-grid mode-${themeCalendarMode}`}
              style={{ gridTemplateColumns: `52px repeat(${visibleThemeCalendarDays.length}, minmax(0, 1fr))` }}
            >
              <div className="market-theme-calendar-corner">排名</div>
              {visibleThemeCalendarDays.map((day) => (
                <div
                  key={`date-${day.trade_date}`}
                  className={`market-theme-calendar-date ${day.snapshot_type === 'intraday_estimate' ? 'estimate' : ''}`}
                >
                  <strong>{new Date(`${day.trade_date}T00:00:00`).toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' })}</strong>
                  <span>{day.snapshot_type === 'intraday_estimate' ? '盘中暂估' : '正式'}</span>
                </div>
              ))}
              {[1, 2, 3, 4, 5].flatMap((rank) => [
                <div className="market-theme-calendar-rank" key={`rank-${rank}`}>{rank}</div>,
                ...visibleThemeCalendarDays.map((day) => {
                  const items = themeCalendarMode === 'leaders' ? day.leaders : day.laggards
                  const item = items.find((candidate) => candidate.rank === rank)
                  if (!item) {
                    return <div className="market-theme-calendar-cell empty" key={`${day.trade_date}-${rank}`}>--</div>
                  }
                  const itemKey = `${day.trade_date}:${themeCalendarMode}:${item.theme_id}`
                  return (
                    <button
                      type="button"
                      key={`${day.trade_date}-${item.theme_id}-${rank}`}
                      className={`market-theme-calendar-cell ${item.qualification === 'watch' ? 'watch' : 'core'} ${selectedThemeCalendarKey === itemKey ? 'selected' : ''} ${selectedThemeCalendarThemeId === item.theme_id ? 'linked' : ''}`}
                      onClick={() => setSelectedThemeCalendarKey(itemKey)}
                      aria-pressed={selectedThemeCalendarKey === itemKey}
                      title={`${item.theme_name} · 强度 ${Math.round(item.score * 100)}`}
                    >
                      <strong>{item.theme_name}</strong>
                      <span>强度 {Math.round(item.score * 100)}</span>
                      {item.qualification === 'watch' && <em>观察</em>}
                    </button>
                  )
                }),
              ])}
            </div>

            <div className="market-theme-calendar-timeline">
              <button
                type="button"
                title="上一组交易日"
                aria-label="上一组交易日"
                disabled={resolvedThemeCalendarEnd <= themeCalendarMinIndex}
                onClick={() => setThemeCalendarEndIndex(Math.max(themeCalendarMinIndex, resolvedThemeCalendarEnd - themeCalendarWindow))}
              >‹</button>
              <div
                className="market-theme-calendar-drag-track"
                role="slider"
                tabIndex={0}
                aria-label="拖动切换主线板块日历日期"
                aria-valuemin={0}
                aria-valuemax={themeCalendarScrollableRange}
                aria-valuenow={themeCalendarWindowStart}
                aria-valuetext={themeCalendarDays[resolvedThemeCalendarEnd]?.trade_date || ''}
                onPointerDown={(event) => {
                  event.currentTarget.setPointerCapture(event.pointerId)
                  moveThemeCalendarFromPointer(event.clientX, event.currentTarget)
                }}
                onPointerMove={(event) => {
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                    moveThemeCalendarFromPointer(event.clientX, event.currentTarget)
                  }
                }}
                onPointerUp={(event) => {
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                    event.currentTarget.releasePointerCapture(event.pointerId)
                  }
                }}
                onKeyDown={(event) => {
                  if (event.key === 'ArrowLeft') {
                    event.preventDefault()
                    setThemeCalendarEndIndex(Math.max(themeCalendarMinIndex, resolvedThemeCalendarEnd - 1))
                  } else if (event.key === 'ArrowRight') {
                    event.preventDefault()
                    setThemeCalendarEndIndex(Math.min(themeCalendarDays.length - 1, resolvedThemeCalendarEnd + 1))
                  } else if (event.key === 'Home') {
                    event.preventDefault()
                    setThemeCalendarEndIndex(themeCalendarMinIndex)
                  } else if (event.key === 'End') {
                    event.preventDefault()
                    setThemeCalendarEndIndex(themeCalendarDays.length - 1)
                  }
                }}
              >
                <span
                  className="market-theme-calendar-drag-thumb"
                  style={{ width: `${themeCalendarThumbPercent}%`, left: `${themeCalendarThumbLeftPercent}%` }}
                />
              </div>
              <button
                type="button"
                title="下一组交易日"
                aria-label="下一组交易日"
                disabled={resolvedThemeCalendarEnd >= themeCalendarDays.length - 1}
                onClick={() => setThemeCalendarEndIndex(Math.min(themeCalendarDays.length - 1, resolvedThemeCalendarEnd + themeCalendarWindow))}
              >›</button>
              <button
                type="button"
                className="latest"
                disabled={resolvedThemeCalendarEnd >= themeCalendarDays.length - 1}
                onClick={() => setThemeCalendarEndIndex(themeCalendarDays.length - 1)}
              >最新</button>
            </div>
          </>
        ) : (
          <p className="market-theme-calendar-empty">正在等待主线日历快照</p>
        )}

        {selectedThemeCalendarItem && (
          <div className={`market-theme-calendar-detail mode-${themeCalendarMode}`}>
            <div className="market-theme-calendar-detail-title">
              <span>{selectedThemeCalendarDate} · {selectedThemeCalendarSnapshot === 'intraday_estimate' ? '盘中暂估' : '正式'}</span>
              <strong>{selectedThemeCalendarItem.theme_name}</strong>
              <em>{selectedThemeCalendarItem.qualification === 'core' ? '核心' : '观察候选'} · 强度 {Math.round(selectedThemeCalendarItem.score * 100)}</em>
              <button type="button" title="关闭详情" aria-label="关闭详情" onClick={() => setSelectedThemeCalendarKey('')}>×</button>
            </div>
            <dl className="market-theme-calendar-metrics">
              <div><dt>板块涨跌</dt><dd>{selectedThemeCalendarItem.change_pct === null || selectedThemeCalendarItem.change_pct === undefined ? '--' : `${selectedThemeCalendarItem.change_pct >= 0 ? '+' : ''}${selectedThemeCalendarItem.change_pct.toFixed(2)}%`}</dd></div>
              <div><dt>相对全A</dt><dd>{selectedThemeCalendarItem.relative_return === null || selectedThemeCalendarItem.relative_return === undefined ? '--' : `${selectedThemeCalendarItem.relative_return >= 0 ? '+' : ''}${selectedThemeCalendarItem.relative_return.toFixed(2)}pct`}</dd></div>
              <div><dt>{themeCalendarMode === 'leaders' ? '上涨宽度' : '下跌宽度'}</dt><dd>{selectedThemeCalendarItem.breadth === null || selectedThemeCalendarItem.breadth === undefined ? '--' : `${Math.round((themeCalendarMode === 'leaders' ? selectedThemeCalendarItem.breadth : 1 - selectedThemeCalendarItem.breadth) * 100)}%`}</dd></div>
              <div><dt>成交关注</dt><dd>{selectedThemeCalendarItem.turnover_attention === null || selectedThemeCalendarItem.turnover_attention === undefined ? '--' : Math.round(Math.abs(selectedThemeCalendarItem.turnover_attention) * 100)}</dd></div>
              <div><dt>龙头贡献</dt><dd>{selectedThemeCalendarItem.leader_contribution === null || selectedThemeCalendarItem.leader_contribution === undefined ? '--' : `${selectedThemeCalendarItem.leader_contribution >= 0 ? '+' : ''}${selectedThemeCalendarItem.leader_contribution.toFixed(2)}%`}</dd></div>
              <div><dt>三日持续</dt><dd>{selectedThemeCalendarItem.persistence === null || selectedThemeCalendarItem.persistence === undefined ? '--' : `${selectedThemeCalendarItem.persistence >= 0 ? '+' : ''}${selectedThemeCalendarItem.persistence.toFixed(2)}pct`}</dd></div>
              <div><dt>成分覆盖</dt><dd>{Math.round(selectedThemeCalendarItem.data_quality.coverage * 100)}% · {selectedThemeCalendarItem.data_quality.member_count}只</dd></div>
            </dl>
            <div className="market-theme-calendar-leaders">
              <span>{themeCalendarMode === 'leaders' ? '核心领涨' : '核心领跌'}</span>
              <strong>{selectedThemeCalendarItem.leader_stocks.length ? selectedThemeCalendarItem.leader_stocks.join('、') : '暂无'}</strong>
            </div>
          </div>
        )}
      </section>

      <CustomBoardIndexDialog
        visible={boardDialogOpen}
        settings={boardIndexSettings.data}
        draftCodes={boardDraftCodes}
        updatingCode={boardUpdatingCode}
        error={boardSaveError || boardIndexSettings.error || ''}
        searchText={boardSearchText}
        page={boardPage}
        onSearchChange={(value) => {
          setBoardSearchText(value)
          setBoardPage(1)
        }}
        onToggle={(code) => void toggleBoardCode(code)}
        onClose={() => setBoardDialogOpen(false)}
        onPageChange={setBoardPage}
      />
    </div>
  )
}

const STOCK_MONITOR_PAIR_LABELS: Record<string, string> = {
  open_price: '开盘价',
  high_price: '最高价',
  low_price: '最低价',
  latest: '最新价'
}

const STOCK_MONITOR_PAIR_TONES: Record<string, string> = {
  open_price: 'pair-open',
  high_price: 'pair-high',
  low_price: 'pair-low',
  latest: 'pair-latest'
}

function stockMonitorPrice(value?: number | null) {
  return value === null || value === undefined || !Number.isFinite(value) ? '--' : value.toFixed(2)
}

function stockMonitorPercent(value?: number | null) {
  return value === null || value === undefined || !Number.isFinite(value) ? '--' : `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
}

function stockMonitorTone(value?: number | null, previousClose?: number | null) {
  if (value === null || value === undefined || previousClose === null || previousClose === undefined) return ''
  if (!Number.isFinite(value) || !Number.isFinite(previousClose) || value === previousClose) return 'flat'
  return value > previousClose ? 'up' : 'down'
}

function stockMonitorPairValue(item: StockMonitorItem, field: string) {
  if (field === 'open_price') return item.open_price
  if (field === 'high_price') return item.high_price
  if (field === 'low_price') return item.low_price
  if (field === 'latest') return item.latest
  return null
}

function stockMonitorPairCountClass(item: StockMonitorItem) {
  return `pair-count-${Math.min(item.pair_fields.length, 4)}`
}

function StockMonitorPage({ active }: { active: boolean }) {
  // Render the persisted snapshot first; a live refresh runs in the background.
  const monitor = useRefreshableApi<StockMonitorResponse>('/api/stock-monitor?refresh=false')
  const refreshRef = useRef(monitor.refresh)
  const liveRefreshInFlightRef = useRef(false)
  const [code, setCode] = useState('')
  const [tag, setTag] = useState('')
  const [pressure, setPressure] = useState('')
  const [stop, setStop] = useState('')
  const [editingId, setEditingId] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [busyMonitorIds, setBusyMonitorIds] = useState<Set<number>>(() => new Set())
  const [message, setMessage] = useState('')

  useEffect(() => {
    refreshRef.current = monitor.refresh
  }, [monitor.refresh])

  async function refreshLiveSnapshot() {
    if (!active || document.visibilityState !== 'visible' || liveRefreshInFlightRef.current) return
    liveRefreshInFlightRef.current = true
    try {
      await refreshRef.current(`/api/stock-monitor?refresh=true&refresh_key=${Date.now()}`)
    } finally {
      liveRefreshInFlightRef.current = false
    }
  }

  useEffect(() => {
    const refreshWhenVisible = () => {
      void refreshLiveSnapshot()
    }
    const initialTimer = window.setTimeout(refreshWhenVisible, 250)
    const timer = window.setInterval(refreshWhenVisible, 60_000)
    window.addEventListener('focus', refreshWhenVisible)
    document.addEventListener('visibilitychange', refreshWhenVisible)
    return () => {
      window.clearTimeout(initialTimer)
      window.clearInterval(timer)
      window.removeEventListener('focus', refreshWhenVisible)
      document.removeEventListener('visibilitychange', refreshWhenVisible)
    }
  }, [active])

  function resetForm() {
    setCode('')
    setTag('')
    setPressure('')
    setStop('')
    setEditingId(null)
  }

  function editItem(item: StockMonitorItem) {
    setEditingId(item.id)
    setCode(item.code)
    setTag(item.tag || '')
    setPressure(item.pressure_price === null || item.pressure_price === undefined ? '' : String(item.pressure_price))
    setStop(item.stop_price === null || item.stop_price === undefined ? '' : String(item.stop_price))
    setMessage('')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  async function submitForm(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage('')
    const normalizedCode = code.trim()
    const pressureValue = pressure.trim() ? Number(pressure) : null
    const stopValue = stop.trim() ? Number(stop) : null
    if (!/^[03648]\d{5}$/.test(normalizedCode)) {
      setMessage('请输入有效的六位沪深 A 股代码')
      return
    }
    if ((pressureValue === null && stopValue === null) || (pressureValue !== null && (!Number.isFinite(pressureValue) || pressureValue <= 0)) || (stopValue !== null && (!Number.isFinite(stopValue) || stopValue <= 0))) {
      setMessage('压力位和支撑位至少填写一个，价格必须大于 0')
      return
    }
    if (pressureValue !== null && stopValue !== null && stopValue >= pressureValue) {
      setMessage('支撑位必须低于压力位')
      return
    }
    setBusy(true)
    try {
      const body = { tag: tag.trim(), pressure_price: pressureValue, stop_price: stopValue }
      if (editingId === null) {
        await apiPost<StockMonitorResponse>('/api/stock-monitor', { code: normalizedCode, ...body, enabled: true })
        setMessage('已加入个股监控')
      } else {
        await apiPatch<StockMonitorResponse>(`/api/stock-monitor/${editingId}`, body)
        setMessage('监控条件已更新')
      }
      resetForm()
      invalidateApiCache('/api/stock-monitor')
      await refreshRef.current(`/api/stock-monitor?refresh=false&refresh_key=${Date.now()}`)
      // Live quotes are refreshed by the page timer or the explicit refresh
      // button; saving configuration must remain an immediate local action.
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy(false)
    }
  }

  async function mutateItem(monitorId: number, path: string, body?: unknown) {
    setBusyMonitorIds((current) => new Set(current).add(monitorId))
    setMessage('')
    try {
      if (body === undefined) await apiDelete<{ ok: boolean }>(path)
      else await apiPatch<StockMonitorResponse>(path, body)
      invalidateApiCache('/api/stock-monitor')
      await refreshRef.current(`/api/stock-monitor?refresh=false&refresh_key=${Date.now()}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusyMonitorIds((current) => {
        const next = new Set(current)
        next.delete(monitorId)
        return next
      })
    }
  }

  async function acknowledge(alert: StockMonitorAlert) {
    setBusy(true)
    try {
      await apiPost<{ ok: boolean }>(`/api/stock-monitor/alerts/${alert.id}/ack`)
      invalidateApiCache('/api/stock-monitor')
      await refreshRef.current(`/api/stock-monitor?refresh=false&refresh_key=${Date.now()}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy(false)
    }
  }

  async function acknowledgeAll() {
    if (alerts.length === 0) return
    setBusy(true)
    try {
      await Promise.all(alerts.map((alert) => apiPost<{ ok: boolean }>(`/api/stock-monitor/alerts/${alert.id}/ack`)))
      invalidateApiCache('/api/stock-monitor')
      await refreshRef.current(`/api/stock-monitor?refresh=false&refresh_key=${Date.now()}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy(false)
    }
  }

  const items = monitor.data?.items || []
  const alerts = monitor.data?.alerts || []

  return (
    <div className="stock-monitor-page">
      <Section title={editingId === null ? '添加监控' : '编辑监控'} tone="yellow" showTitle={false} className="stock-monitor-form-section">
        <form className="stock-monitor-form" onSubmit={submitForm}>
          <div className="stock-monitor-form-grid">
            <label>股票代码<input className="stock-monitor-input" value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(-6))} placeholder="例如 600000" inputMode="numeric" maxLength={6} /></label>
            <label>个股标签 / 备注（可选）<input className="stock-monitor-input" value={tag} onChange={(event) => setTag(event.target.value.slice(0, 80))} placeholder="例如 突破观察、低吸计划" maxLength={80} /></label>
            <label>压力位<input className="stock-monitor-input" value={pressure} onChange={(event) => setPressure(event.target.value)} placeholder="可选，例如 12.50" inputMode="decimal" /></label>
            <label>支撑位 / 止损位<input className="stock-monitor-input" value={stop} onChange={(event) => setStop(event.target.value)} placeholder="可选，例如 10.80" inputMode="decimal" /></label>
          </div>
          <div className="stock-monitor-form-foot">
            <div className="stock-monitor-actions">
              {editingId !== null && <button type="button" className="button-secondary" onClick={resetForm}>取消编辑</button>}
              <button type="button" className="button-secondary" onClick={() => void refreshLiveSnapshot()} disabled={monitor.loading || busy}>刷新行情</button>
              <button type="submit" className="button-primary" disabled={busy}>{editingId === null ? '加入监控' : '保存修改'}</button>
            </div>
          </div>
        </form>
        {message && <p className="stock-monitor-form-message" role="alert">{message}</p>}
      </Section>

      {!monitor.data && <LoadingBlock error={monitor.error} />}
      {monitor.data && items.length === 0 && <div className="stock-monitor-empty">还没有监控股票，请先输入代码和压力位或支撑位。</div>}
      <div className="stock-monitor-list">
        {items.map((item) => {
          const cardAlertClass = item.pressure_status === '已突破'
            ? ' is-pressure-broken'
            : item.stop_status === '已跌破' ? ' is-stop-broken' : ''
          const itemBusy = busyMonitorIds.has(item.id)
          return <article className={`stock-monitor-card${item.enabled ? '' : ' is-disabled'}${cardAlertClass}`} key={item.id}>
            <div className="stock-monitor-card-head">
              <div><strong>{item.name || '未命名股票'}</strong><span>{item.code}</span></div>
              <div className="stock-monitor-latest"><strong className={stockMonitorTone(item.latest, item.previous_close)}>{stockMonitorPrice(item.latest)}</strong><span className={stockMonitorTone(item.latest, item.previous_close)}>{stockMonitorPercent(item.change_pct)}</span></div>
              <div className="stock-monitor-card-state"><div className="stock-monitor-state-badges"><b className={item.enabled ? 'state-on' : 'state-off'}>{item.enabled ? '监控中' : '已暂停'}</b><b className={`data-state data-state-${item.data_status}`}>{item.data_status}</b></div>{item.tag && <span className="stock-monitor-tag" title={item.tag}>{item.tag}</span>}</div>
            </div>
            <div className="stock-monitor-metrics">
              <div className="stock-monitor-metric"><span>开盘</span><strong className={stockMonitorTone(item.open_price, item.previous_close)}>{stockMonitorPrice(item.open_price)}</strong></div>
              <div className="stock-monitor-metric"><span>最高</span><strong className={stockMonitorTone(item.high_price, item.previous_close)}>{stockMonitorPrice(item.high_price)}</strong></div>
              <div className="stock-monitor-metric"><span>最低</span><strong className={stockMonitorTone(item.low_price, item.previous_close)}>{stockMonitorPrice(item.low_price)}</strong></div>
              <div className="stock-monitor-metric"><span>压力位</span><strong>{stockMonitorPrice(item.pressure_price)}</strong><em className={item.pressure_status === '已突破' ? 'alert-text' : ''}>{item.pressure_status} · {stockMonitorPrice(item.distance_to_pressure)} ({stockMonitorPercent(item.distance_to_pressure_pct)})</em></div>
              <div className="stock-monitor-metric"><span>支撑位</span><strong>{stockMonitorPrice(item.stop_price)}</strong><em className={item.stop_status === '已跌破' ? 'alert-text' : ''}>{item.stop_status} · {stockMonitorPrice(item.distance_to_stop)} ({stockMonitorPercent(item.distance_to_stop_pct)})</em></div>
              <div className="stock-monitor-metric"><span>对子数状态</span><strong className={`stock-monitor-pair-values ${stockMonitorPairCountClass(item)}`}>{item.pair_fields.length > 0 ? item.pair_fields.map((field) => <span className={STOCK_MONITOR_PAIR_TONES[field] || 'pair-latest'} key={field}>{STOCK_MONITOR_PAIR_LABELS[field] || field} {stockMonitorPrice(stockMonitorPairValue(item, field))}</span>) : '无对子数'}</strong></div>
            </div>
            <div className="stock-monitor-card-actions">
              <button type="button" className="button-secondary" onClick={() => void mutateItem(item.id, `/api/stock-monitor/${item.id}`, { enabled: !item.enabled })} disabled={itemBusy}>{item.enabled ? '暂停' : '启用'}</button>
              <button type="button" className="button-secondary" onClick={() => editItem(item)} disabled={itemBusy}>编辑</button>
              <button type="button" className="button-danger" onClick={() => { if (window.confirm(`确认删除 ${item.code} 的监控吗？`)) void mutateItem(item.id, `/api/stock-monitor/${item.id}`) }} disabled={itemBusy}>删除</button>
            </div>
          </article>
        })}
      </div>

      <Section title="未确认提醒" tone="white" headerAction={alerts.length > 0 ? <button type="button" className="button-secondary" onClick={() => void acknowledgeAll()} disabled={busy}>一键确认</button> : undefined} className="stock-monitor-alert-section">
        {alerts.length === 0 ? <p className="stock-monitor-empty-inline">暂无未确认的个股监控提醒。</p> : <div className="stock-monitor-alerts">{alerts.map((alert) => <div className={`stock-monitor-alert${alert.alert_type === '对子数提醒' ? '' : ' stock-monitor-alert--high'}`} key={alert.id}><div><strong>{alert.title}</strong><p>{alert.message}</p><small>{alert.code} · {alert.trigger_basis} · {compactDateTime(alert.created_at)}</small></div><button type="button" className="button-secondary" onClick={() => void acknowledge(alert)} disabled={busy}>确认提醒</button></div>)}</div>}
      </Section>
    </div>
  )
}

function usQuoteClass(value?: number | null) {
  if (value === null || value === undefined || !Number.isFinite(value) || value === 0) return 'flat'
  return value > 0 ? 'up' : 'down'
}

function usPrice(value?: number | null) {
  return value === null || value === undefined || !Number.isFinite(value) ? '--' : value.toFixed(2)
}

function usPercent(value?: number | null) {
  return value === null || value === undefined || !Number.isFinite(value) ? '--' : `${value > 0 ? '+' : ''}${value.toFixed(2)}%`
}

function RankList({ title, items, mode }: { title: string; items: MarketMonitorRankItem[]; mode: 'change' | 'amount' }) {
  return (
    <div className="rank-list">
      <b>{title}</b>
      {items.length === 0 && <p className="muted">暂无样本</p>}
      {items.map((item, index) => (
        <div className="rank-row" key={`${title}-${item.code || item.name}-${index}`}>
          <span>{index + 1}</span>
          <div>
            <strong>{item.name}</strong>
            <small>{item.code || item.industry || item.extra} {item.industry && item.code ? `· ${item.industry}` : ''}</small>
          </div>
          <em className={safeNumber(item.change_pct) >= 0 ? 'rank-up' : 'rank-down'}>
            {mode === 'amount' ? formatAmount(safeNumber(item.amount ?? item.value)) : signedPercent(item.change_pct ?? item.value)}
          </em>
        </div>
      ))}
    </div>
  )
}

type HeatmapTile = {
  node: HeatmapNode
  x: number
  y: number
  width: number
  height: number
}

type IndustryTile = {
  industry: string
  changePct: number
  stockCount: number
  totalStockCount: number
  turnoverAmount: number
  x: number
  y: number
  width: number
  height: number
  labelLevel: 'full' | 'compact' | 'hidden'
  children: HeatmapTile[]
}

type HeatmapCanvasSize = {
  width: number
  height: number
}

function normalizeStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && item.length > 0) : []
}

function newsBusinessTags(event: NewsEvent | NewsRadarEvent) {
  return normalizeStringArray(event.tags)
    .filter((tag) => tag.startsWith('标的:') || tag.startsWith('关键词:'))
    .map((tag) => ({
      kind: tag.startsWith('标的:') ? 'target' : 'keyword',
      label: tag.replace(/^(标的|关键词):/, '')
    }))
    .slice(0, 8)
}

function normalizeInsightText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') {
    const text = value.trim()
    if (!text) return ''
    const normalizedJson = text
      .replace(/'/g, '"')
      .replace(/\bNone\b/g, 'null')
      .replace(/\bTrue\b/g, 'true')
      .replace(/\bFalse\b/g, 'false')
    if ((normalizedJson.startsWith('[') && normalizedJson.endsWith(']')) || (normalizedJson.startsWith('{') && normalizedJson.endsWith('}'))) {
      try {
        return normalizeInsightText(JSON.parse(normalizedJson))
      } catch {
        return text
      }
    }
    return text
  }
  if (Array.isArray(value)) {
    return value.map(normalizeInsightText).filter(Boolean).join(' / ')
  }
  if (typeof value === 'object') {
    const record = value as Record<string, unknown>
    const parts: string[] = []
    const sector = normalizeInsightText(record.sector)
    const logic = normalizeInsightText(record.logic)
    const targets = Array.isArray(record.targets) ? record.targets.map(normalizeInsightText).filter(Boolean).join('、') : normalizeInsightText(record.targets)
    if (sector) parts.push(sector)
    if (logic) parts.push(logic)
    if (targets) parts.push(`相关标的：${targets}`)
    if (parts.length > 0) return parts.join(' - ')
    return Object.values(record).map(normalizeInsightText).filter(Boolean).join(' / ')
  }
  return String(value)
}

function joinStringList(value: unknown, separator = '、', emptyText = '无') {
  const items = normalizeStringArray(value)
  return items.length > 0 ? items.join(separator) : emptyText
}

type NewsListEntry = {
  id: string
  kind: 'single' | 'group'
  items: NewsRadarEvent[]
  groupKey?: string
  groupLabel?: string
}

type NewsFloatingPanel = {
  eventId: string
  x: number
  y: number
  order: number
}

type NewsPanelDragState = {
  eventId: string
  startX: number
  startY: number
  originX: number
  originY: number
}

type NewsTimelineGroup = {
  id: string
  lead: NewsRadarEvent
  items: NewsRadarEvent[]
  active: boolean
  priorityScore: number
}

type NewsDuplicateGroup = {
  id: string
  lead: NewsRadarEvent
  items: NewsRadarEvent[]
  priorityScore: number
}

const ANNOUNCEMENT_GROUP_TYPES = new Set(['公司公告', '业绩财报', '风险事件'])

function companyNameFromTitle(title: string) {
  const text = String(title || '').trim()
  const separatorIndex = text.search(/[:：]/)
  if (separatorIndex > 0 && separatorIndex <= 18) {
    return text.slice(0, separatorIndex).trim()
  }
  return ''
}

function displayNameForNewsEvent(event?: NewsRadarEvent | NewsEvent | null) {
  if (!event) return ''
  return companyNameFromTitle(event.title) || normalizeStringArray(event.related_sectors)[0] || normalizeStringArray(event.related_codes)[0] || ''
}

function displayTitleForTopic(topic: NewsTopicCluster, events: NewsRadarEvent[]) {
  const topicEvents = topic.event_ids
    .map((eventId) => events.find((event) => event.id === eventId))
    .filter((event): event is NewsRadarEvent => Boolean(event))
  const displayName = topicEvents.map(displayNameForNewsEvent).find(Boolean)
  if (!displayName) return topic.title
  return topic.title.replace(/^\d{6}(?=\s|$)/, displayName)
}

function displayTargetsForTopic(topic: NewsTopicCluster, events: NewsRadarEvent[]) {
  const topicEvents = topic.event_ids
    .map((eventId) => events.find((event) => event.id === eventId))
    .filter((event): event is NewsRadarEvent => Boolean(event))
  const names = topicEvents.map(displayNameForNewsEvent).filter(Boolean)
  return Array.from(new Set([...topic.related_sectors, ...names])).slice(0, 6)
}

function timelineEventsForTopic(topic: NewsTopicCluster, events: NewsRadarEvent[], currentEvent?: NewsRadarEvent | null) {
  const byId = new Map(events.map((event) => [event.id, event]))
  if (currentEvent) byId.set(currentEvent.id, currentEvent)

  return topic.event_ids
    .map((eventId) => byId.get(eventId))
    .filter((event): event is NewsRadarEvent => Boolean(event))
    .sort((left, right) => {
      const leftTime = left.publish_time || ''
      const rightTime = right.publish_time || ''
      if (leftTime === rightTime) return left.title.localeCompare(right.title)
      return leftTime.localeCompare(rightTime)
    })
}

function sortTimelineEvents(events: NewsRadarEvent[]) {
  return [...events].sort((left, right) => {
    const leftTime = left.publish_time || ''
    const rightTime = right.publish_time || ''
    if (leftTime === rightTime) return left.title.localeCompare(right.title)
    return leftTime.localeCompare(rightTime)
  })
}

function timelineEventsForRelatedEvent(currentEvent: NewsRadarEvent, events: NewsRadarEvent[]) {
  const currentCodes = new Set(normalizeStringArray(currentEvent.related_codes))
  const currentName = displayNameForNewsEvent(currentEvent)
  const matched = new Map<string, NewsRadarEvent>()
  events.forEach((event) => {
    const codes = normalizeStringArray(event.related_codes)
    const sameCode = codes.some((code) => currentCodes.has(code))
    const sameName = Boolean(currentName) && displayNameForNewsEvent(event) === currentName
    if (event.id === currentEvent.id || sameCode || sameName) matched.set(event.id, event)
  })

  if (!matched.has(currentEvent.id)) matched.set(currentEvent.id, currentEvent)
  return sortTimelineEvents(Array.from(matched.values()))
}

function normalizedNewsTitle(title: string) {
  return String(title || '').replace(/\s+/g, '').replace(/[【】\[\]（）()]/g, '').toLowerCase()
}

function timelineMergeKey(event: NewsRadarEvent) {
  const codes = normalizeStringArray(event.related_codes)
  const company = displayNameForNewsEvent(event)
  return [
    codes[0] || company || event.source || 'unknown',
    normalizedNewsTitle(event.title)
  ].join('|')
}

function mergeTimelineEvents(events: NewsRadarEvent[], currentEventId: string): NewsTimelineGroup[] {
  const groups = new Map<string, NewsRadarEvent[]>()
  sortTimelineEvents(events).forEach((event) => {
    const key = timelineMergeKey(event)
    const group = groups.get(key) || []
    group.push(event)
    groups.set(key, group)
  })

  return Array.from(groups.entries()).map(([key, group]) => {
    const sortedGroup = sortTimelineEvents(group)
    const activeEvent = sortedGroup.find((event) => event.id === currentEventId)
    const lead = activeEvent || sortedGroup.reduce((best, event) => {
      const bestScore = best.insight?.priority_score ?? 0
      const eventScore = event.insight?.priority_score ?? 0
      return eventScore > bestScore ? event : best
    }, sortedGroup[0])
    const priorityScore = sortedGroup.reduce((score, event) => Math.max(score, event.insight?.priority_score ?? 0), 0)
    return {
      id: key,
      lead,
      items: sortedGroup,
      active: sortedGroup.some((event) => event.id === currentEventId),
      priorityScore,
    }
  }).sort((left, right) => {
    const leftTime = left.items[0]?.publish_time || ''
    const rightTime = right.items[0]?.publish_time || ''
    if (leftTime === rightTime) return left.lead.title.localeCompare(right.lead.title)
    return leftTime.localeCompare(rightTime)
  })
}

function mergeDuplicateNewsEvents(events: NewsRadarEvent[]): NewsDuplicateGroup[] {
  const groups = new Map<string, NewsRadarEvent[]>()
  sortTimelineEvents(events).forEach((event) => {
    const key = timelineMergeKey(event)
    const group = groups.get(key) || []
    group.push(event)
    groups.set(key, group)
  })

  return Array.from(groups.entries()).map(([key, group]) => {
    const sortedGroup = sortTimelineEvents(group)
    const lead = sortedGroup.reduce((best, event) => {
      const bestScore = best.insight?.priority_score ?? 0
      const eventScore = event.insight?.priority_score ?? 0
      if (eventScore !== bestScore) return eventScore > bestScore ? event : best
      return String(event.source_tier || 'C').localeCompare(String(best.source_tier || 'C')) < 0 ? event : best
    }, sortedGroup[0])
    return {
      id: key,
      lead,
      items: sortedGroup,
      priorityScore: sortedGroup.reduce((score, event) => Math.max(score, event.insight?.priority_score ?? 0), 0),
    }
  }).sort((left, right) => {
    const leftTime = left.items[left.items.length - 1]?.publish_time || ''
    const rightTime = right.items[right.items.length - 1]?.publish_time || ''
    if (leftTime === rightTime) return left.lead.title.localeCompare(right.lead.title)
    return rightTime.localeCompare(leftTime)
  })
}

function topicForEvent(eventId: string, topics: NewsTopicCluster[]) {
  return topics.find((topic) => topic.event_ids.includes(eventId)) || null
}

function announcementGroupKey(event: NewsRadarEvent) {
  if (!ANNOUNCEMENT_GROUP_TYPES.has(event.type)) return ''
  const codes = normalizeStringArray(event.related_codes)
  if (codes.length > 0) return `code:${codes[0]}`
  const company = companyNameFromTitle(event.title)
  if (company) return `company:${company}`
  return ''
}

function announcementGroupLabel(events: NewsRadarEvent[]) {
  const first = events[0]
  return companyNameFromTitle(first.title) || normalizeStringArray(first.related_sectors)[0] || normalizeStringArray(first.related_codes)[0] || first.source || '公告集合'
}

function buildNewsListEntries(events: NewsRadarEvent[]): NewsListEntry[] {
  const buckets = new Map<string, NewsRadarEvent[]>()
  const firstIndex = new Map<string, number>()

  events.forEach((event, index) => {
    const key = announcementGroupKey(event)
    if (!key) return
    const group = buckets.get(key) || []
    group.push(event)
    buckets.set(key, group)
    if (!firstIndex.has(key)) firstIndex.set(key, index)
  })

  const groupedKeys = new Set(
    [...buckets.entries()]
      .filter(([, group]) => group.length >= 2)
      .map(([key]) => key)
  )
  const entries: NewsListEntry[] = []
  const emittedGroups = new Set<string>()

  events.forEach((event) => {
    const key = announcementGroupKey(event)
    if (key && groupedKeys.has(key)) {
      if (emittedGroups.has(key)) return
      emittedGroups.add(key)
      const group = buckets.get(key) || [event]
      entries.push({
        id: `group:${key}`,
        kind: 'group',
        items: group,
        groupKey: key,
        groupLabel: announcementGroupLabel(group),
      })
      return
    }
    entries.push({ id: event.id, kind: 'single', items: [event] })
  })

  return entries.sort((left, right) => {
    const leftIndex = left.kind === 'group' && left.groupKey ? firstIndex.get(left.groupKey) ?? events.length : events.findIndex((item) => item.id === left.id)
    const rightIndex = right.kind === 'group' && right.groupKey ? firstIndex.get(right.groupKey) ?? events.length : events.findIndex((item) => item.id === right.id)
    return leftIndex - rightIndex
  })
}

function normalizeDataAuditItem(item: Partial<DataAuditItem>): DataAuditItem {
  return {
    data_id: item.data_id || item.data_name || 'unknown',
    category: item.category || '未分类',
    priority: item.priority || '中',
    data_name: item.data_name || '未命名数据',
    primary_source: item.primary_source || '未登记',
    fallback_sources: normalizeStringArray(item.fallback_sources),
    usage: item.usage || '未登记用途',
    downstream_modules: normalizeStringArray(item.downstream_modules),
    required_fields: normalizeStringArray(item.required_fields),
    refresh_policy: item.refresh_policy || '未登记刷新策略',
    rate_limit_policy: item.rate_limit_policy || '',
    probe_method: item.probe_method || '未登记探测方式',
    probe_status: item.probe_status || '未验证',
    last_checked_at: item.last_checked_at || null,
    evidence_summary: item.evidence_summary || '',
    owning_skill: item.owning_skill || 'xiaoxie-data-zhitu',
    stability: item.stability || '待验证',
    adapter_status: item.adapter_status || '待接入',
    gap_rule: item.gap_rule || '缺失时不生成结论'
  }
}

function CrowdingHistoryChart({ points }: { points: CrowdingItem[] }) {
  const chartRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const element = chartRef.current
    if (!element || points.length === 0) return undefined
    const chart = echarts.init(element)
    chart.setOption({
      animation: false,
      grid: { left: 34, right: 16, top: 16, bottom: 24, containLabel: false },
      tooltip: {
        trigger: 'axis',
        formatter: (params: unknown) => {
          const items = Array.isArray(params) ? params as Array<{ axisValue?: string; value?: number | null }> : []
          const item = items[0]
          return `${item?.axisValue || ''}<br/>拥挤度 ${item?.value === null || item?.value === undefined ? '数据不足' : Number(item.value).toFixed(1)}`
        }
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: points.map((item) => item.trade_date.slice(5)),
        axisLabel: { color: '#64748b', fontSize: 10, interval: Math.max(0, Math.floor(points.length / 6) - 1) },
        axisLine: { lineStyle: { color: '#cbd5e1' } },
        axisTick: { show: false }
      },
      yAxis: {
        type: 'value', min: 0, max: 100, interval: 25,
        axisLabel: { color: '#64748b', fontSize: 10 },
        splitLine: { lineStyle: { color: '#e2e8f0' } }
      },
      series: [{
        type: 'line',
        data: points.map((item) => item.score ?? null),
        connectNulls: false,
        symbol: 'none',
        lineStyle: { width: 2.5, color: '#d94f36' },
        areaStyle: { color: 'rgba(217, 79, 54, 0.10)' },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          lineStyle: { type: 'dashed', color: '#94a3b8', width: 1 },
          data: [{ yAxis: 70 }, { yAxis: 85 }, { yAxis: 95 }]
        }
      }]
    })
    const resizeObserver = new ResizeObserver(() => chart.resize())
    resizeObserver.observe(element)
    return () => {
      resizeObserver.disconnect()
      chart.dispose()
    }
  }, [points])

  if (points.length === 0) return <p className="market-crowding-chart-empty">暂无已结算历史曲线</p>
  return <div ref={chartRef} className="market-crowding-chart" role="img" aria-label="最近60日拥挤度曲线" />
}

function DataAudit() {
  const audit = useRefreshableApi<DataAuditItem[]>('/api/data-audit')
  const monitor = useApi<MarketMonitorOverview>(MARKET_MONITOR_FAST_PATH)
  const auditRefreshRef = useRef(audit.refresh)
  const [category, setCategory] = useState('全部')
  const [status, setStatus] = useState('全部')
  const [probing, setProbing] = useState(false)
  const [probeMessage, setProbeMessage] = useState('')
  const auditItems = useMemo(() => (audit.data || []).map(normalizeDataAuditItem), [audit.data])
  const categories = useMemo(() => ['全部', ...Array.from(new Set(auditItems.map((item) => item.category)))], [auditItems])
  const statuses = useMemo(() => ['全部', ...Array.from(new Set(auditItems.map((item) => item.probe_status)))], [auditItems])
  const visibleItems = useMemo(() => {
    return auditItems.filter((item) => {
      return (category === '全部' || item.category === category) && (status === '全部' || item.probe_status === status)
    })
  }, [auditItems, category, status])

  useEffect(() => {
    auditRefreshRef.current = audit.refresh
  }, [audit.refresh])

  async function runProbe(dataId?: string) {
    setProbing(true)
    setProbeMessage('')
    try {
      const results = await apiPost<DataAuditProbeResult[]>('/api/data-audit/probe', dataId ? { data_id: dataId } : undefined)
      const summary = results.reduce<Record<string, number>>((acc, result) => {
        acc[result.status] = (acc[result.status] || 0) + 1
        return acc
      }, {})
      const text = Object.entries(summary)
        .map(([key, value]) => `${key} ${value}`)
        .join('，')
      setProbeMessage(`探测完成：${text || '无结果'}`)
      await audit.refresh()
    } catch (error) {
      setProbeMessage(`探测失败：${error instanceof Error ? error.message : String(error)}`)
    } finally {
      setProbing(false)
    }
  }

  useEffect(() => {
    const refreshWhenVisible = () => {
      if (document.visibilityState === 'visible') {
        void auditRefreshRef.current()
      }
    }
    const timer = window.setInterval(refreshWhenVisible, 30000)
    window.addEventListener('focus', refreshWhenVisible)
    document.addEventListener('visibilitychange', refreshWhenVisible)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refreshWhenVisible)
      document.removeEventListener('visibilitychange', refreshWhenVisible)
    }
  }, [])

  if (!audit.data) return <LoadingBlock error={audit.error} />
  const missingCount = auditItems.filter((item) => item.probe_status.includes('缺失') || item.probe_status.includes('失败') || item.adapter_status.includes('缺失')).length
  const healthyCount = auditItems.filter((item) => {
    const hasFailure = item.probe_status.includes('缺失') || item.probe_status.includes('失败') || item.adapter_status.includes('缺失')
    return !hasFailure && (['可用', '正常', '成功', '已接入'].includes(item.probe_status) || ['可用', '正常', '成功', '已接入'].includes(item.adapter_status))
  }).length
  const attentionCount = Math.max(0, auditItems.length - healthyCount)
  return (
    <div className="audit-page-stack">
      <section className="audit-workspace" aria-label="数据可得性审计">
        <header className="audit-page-header">
          <div>
            <span className="eyebrow">数据审计</span>
            <h2>数据源可用性与缺口</h2>
            <p>集中查看数据来源、字段完整度、限频策略和当前探测结果。</p>
          </div>
          <div className="audit-header-actions">
            <span className="audit-last-state">{audit.loading ? '正在更新' : '已加载最新快照'}</span>
            <button type="button" className="toolbar-button ghost" onClick={() => void audit.refresh()} disabled={audit.loading}>刷新</button>
            <button type="button" className="toolbar-button" onClick={() => void runProbe()} disabled={probing}>{probing ? '探测中' : '运行探测'}</button>
          </div>
        </header>

        <div className="audit-overview" aria-label="审计摘要">
          <div><span>当前显示</span><strong>{visibleItems.length}<small> / {auditItems.length}</small></strong><em>项</em></div>
          <div className="is-positive"><span>可用或已接入</span><strong>{healthyCount}</strong><em>项</em></div>
          <div className={attentionCount ? 'is-warning' : ''}><span>需要关注</span><strong>{attentionCount}</strong><em>项</em></div>
          <div className={missingCount ? 'is-danger' : ''}><span>明确缺失/失败</span><strong>{missingCount}</strong><em>项</em></div>
        </div>

        <div className="audit-filter-bar">
          <div>
            <span className="audit-filter-title">审计清单</span>
            <span className="audit-filter-result">按分类和探测状态筛选，优先处理异常项</span>
          </div>
          <div className="audit-controls">
            <label>
              <span>分类</span>
              <select value={category} onChange={(event) => setCategory(event.target.value)}>
                {categories.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </label>
            <label>
              <span>探测状态</span>
              <select value={status} onChange={(event) => setStatus(event.target.value)}>
                {statuses.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </label>
          </div>
        </div>
        {probeMessage && <div className="warning-list">{probeMessage}</div>}

        <div className="audit-item-list">
          {visibleItems.length === 0 && <div className="empty">当前筛选条件下暂无审计项</div>}
          {visibleItems.map((item) => (
            <article className="audit-item-card" key={item.data_id}>
              <header className="audit-item-header">
                <div className="audit-item-title">
                  <div className="audit-item-labels">
                    <span className="audit-category">{item.category}</span>
                    <StatusPill value={item.priority} />
                  </div>
                  <h3>{item.data_name}</h3>
                  <small>{item.data_id} · 归属 {item.owning_skill}</small>
                </div>
                <div className="audit-item-state">
                  <StatusPill value={item.probe_status} />
                  <StatusPill value={item.adapter_status} />
                  <button type="button" className="mini-button" onClick={() => void runProbe(item.data_id)} disabled={probing}>探测</button>
                </div>
              </header>
              <div className="audit-item-grid">
                <div className="audit-item-block audit-item-usage"><span>用途与下游</span><p>{item.usage}</p><small>{joinStringList(item.downstream_modules, '、', '未登记下游模块')}</small></div>
                <div className="audit-item-block"><span>来源路径</span><b>首选：{item.primary_source}</b><p>兜底：{joinStringList(item.fallback_sources, '、', '未登记')}</p></div>
                <div className="audit-item-block"><span>字段与刷新</span><b>{joinStringList(item.required_fields, '、', '待补字段')}</b><p>{item.refresh_policy}</p><small>{item.rate_limit_policy || '未登记限频策略'}</small></div>
                <div className="audit-item-block"><span>缺口规则</span><p>{item.gap_rule}</p><small>{item.probe_method} · 稳定性 {item.stability}</small></div>
              </div>
              {(item.evidence_summary || item.last_checked_at) && (
                <footer className="audit-item-footer">
                  <span>{item.evidence_summary || '暂无证据摘要'}</span>
                  {item.last_checked_at && <time>最近探测 {new Date(item.last_checked_at).toLocaleString('zh-CN')}</time>}
                </footer>
              )}
            </article>
          ))}
        </div>
      </section>
      <DataStatusSection dataStatus={monitor.data?.data_status} error={monitor.error} loading={!monitor.data && !monitor.error} />
      <HealthPanel />
    </div>
  )
}

function NewsRadar({ active }: { active: boolean }) {
  const [newsType, setNewsType] = useState('全部')
  const [sentiment, setSentiment] = useState('全部')
  const [scope, setScope] = useState('全部')
  const [confidence, setConfidence] = useState('全部')
  const [priority, setPriority] = useState('全部')
  const [sortMode, setSortMode] = useState<'smart' | 'latest'>('smart')
  const [searchText, setSearchText] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [showIgnored, setShowIgnored] = useState(false)
  const [page, setPage] = useState(1)
  const [refreshKey, setRefreshKey] = useState(0)
  const [syncing, setSyncing] = useState(false)
  const [enrichingEventIds, setEnrichingEventIds] = useState<Set<string>>(() => new Set())
  const [actionError, setActionError] = useState('')
  const [loadedEvents, setLoadedEvents] = useState<NewsRadarEvent[]>([])
  const [openPanels, setOpenPanels] = useState<NewsFloatingPanel[]>([])
  const [panelDetails, setPanelDetails] = useState<Record<string, LoadState<NewsEventDetail>>>({})
  const panelOrderRef = useRef(0)
  const panelDragRef = useRef<NewsPanelDragState | null>(null)
  const loadMoreRef = useRef<HTMLDivElement | null>(null)
  const infiniteLoadInFlightRef = useRef(false)
  const newsSyncInFlightRef = useRef(false)
  const newsFiltersReadyRef = useRef(false)
  const pageSize = 40

  const buildPath = (key = refreshKey, pageOverride = page) => {
    const query = new URLSearchParams()
    query.set('limit', String(pageSize))
    query.set('offset', String((pageOverride - 1) * pageSize))
    query.set('refresh_key', String(key))
    query.set('sort', sortMode)
    if (searchQuery) query.set('q', searchQuery)
    if (newsType !== '全部') query.set('type', newsType)
    if (sentiment !== '全部') query.set('sentiment', sentiment)
    if (scope !== '全部') query.set('scope', scope)
    if (confidence !== '全部') query.set('confidence', confidence)
    if (priority !== '全部') query.set('priority', priority)
    if (showIgnored) query.set('include_ignored', 'true')
    return `/api/news/radar?${query.toString()}`
  }
  const radar = useRefreshableApi<NewsRadarResponse>(buildPath())

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(searchText.trim()), 320)
    return () => window.clearTimeout(timer)
  }, [searchText])

  useEffect(() => {
    if (!newsFiltersReadyRef.current) {
      newsFiltersReadyRef.current = true
      return
    }
    const nextKey = Date.now()
    setPage(1)
    setLoadedEvents([])
    infiniteLoadInFlightRef.current = false
    setRefreshKey(nextKey)
    void radar.refresh(buildPath(nextKey, 1))
  }, [newsType, sentiment, scope, confidence, priority, showIgnored, sortMode, searchQuery])

  useEffect(() => {
    if (!active || !radar.data) return
    infiniteLoadInFlightRef.current = false
    const offset = Number(radar.data.summary.offset || 0)
    const incoming = radar.data.events || []
    setLoadedEvents((current) => {
      if (offset === 0) return incoming
      const next = new Map(current.map((event) => [event.id, event]))
      incoming.forEach((event) => next.set(event.id, event))
      return Array.from(next.values())
    })
  }, [radar.data?.summary.offset, radar.data?.summary.latest_sync_time, radar.data?.events])

  useEffect(() => {
    if (!radar.data) return
    const intervalSeconds = Math.max(10, Number(radar.data.sync_interval_seconds || 60))
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return
      void runNewsSync()
    }, intervalSeconds * 1000)
    return () => window.clearInterval(timer)
  }, [active, radar.data?.sync_interval_seconds])

  useEffect(() => {
    let alive = true
    openPanels.forEach((panel) => {
      if (panelDetails[panel.eventId]) return
      setPanelDetails((current) => ({ ...current, [panel.eventId]: {} }))
      apiGet<NewsEventDetail>(`/api/news/events/${encodeURIComponent(panel.eventId)}`, { force: true })
        .then((data) => {
          if (alive) setPanelDetails((current) => ({ ...current, [panel.eventId]: { data } }))
        })
        .catch((error: Error) => {
          if (alive) setPanelDetails((current) => ({ ...current, [panel.eventId]: { error: error.message } }))
        })
    })
    return () => {
      alive = false
    }
  }, [openPanels, panelDetails, refreshKey])

  useEffect(() => {
    const movePanel = (event: MouseEvent) => {
      const drag = panelDragRef.current
      if (!drag) return
      const nextX = Math.max(0, Math.min(window.innerWidth - 320, drag.originX + event.clientX - drag.startX))
      const nextY = Math.max(0, Math.min(window.innerHeight - 120, drag.originY + event.clientY - drag.startY))
      setOpenPanels((panels) => panels.map((panel) => panel.eventId === drag.eventId ? { ...panel, x: nextX, y: nextY } : panel))
    }
    const stopDrag = () => {
      panelDragRef.current = null
    }
    window.addEventListener('mousemove', movePanel)
    window.addEventListener('mouseup', stopDrag)
    return () => {
      window.removeEventListener('mousemove', movePanel)
      window.removeEventListener('mouseup', stopDrag)
    }
  }, [])

  useEffect(() => {
    const target = loadMoreRef.current
    if (!active || !target || !radar.data) return
    const summary = radar.data.summary
    const matchedCount = summary.filtered_events ?? summary.total_events ?? summary.visible_events
    const loadedCount = Math.max(loadedEvents.length, radar.data.events.length)
    const maxPage = Math.max(1, Math.ceil(matchedCount / pageSize))
    if (loadedCount >= matchedCount || page >= maxPage) return

    const observer = new IntersectionObserver((entries) => {
      const entry = entries[0]
      if (!entry?.isIntersecting || radar.loading || infiniteLoadInFlightRef.current) return
      infiniteLoadInFlightRef.current = true
      setPage((value) => Math.min(maxPage, value + 1))
    }, { rootMargin: '700px 0px' })
    observer.observe(target)
    return () => observer.disconnect()
  }, [active, loadedEvents.length, page, radar.data?.summary.filtered_events, radar.data?.summary.total_events, radar.data?.summary.visible_events, radar.loading])

  function nextPanelOrder() {
    panelOrderRef.current += 1
    return panelOrderRef.current
  }

  function openNewsPanel(eventId: string) {
    const order = nextPanelOrder()
    setOpenPanels((panels) => {
      const existing = panels.find((panel) => panel.eventId === eventId)
      if (existing) {
        return panels.map((panel) => panel.eventId === eventId ? { ...panel, order } : panel)
      }
      const offset = Math.min(panels.length, 5) * 26
      return [...panels, { eventId, x: 24 + offset, y: 28 + offset, order }]
    })
  }

  function closeNewsPanel(eventId: string) {
    setOpenPanels((panels) => panels.filter((panel) => panel.eventId !== eventId))
  }

  function bringNewsPanelToFront(eventId: string) {
    const order = nextPanelOrder()
    setOpenPanels((panels) => panels.map((panel) => panel.eventId === eventId ? { ...panel, order } : panel))
  }

  function startNewsPanelDrag(event: React.MouseEvent, panel: NewsFloatingPanel) {
    event.preventDefault()
    bringNewsPanelToFront(panel.eventId)
    panelDragRef.current = {
      eventId: panel.eventId,
      startX: event.clientX,
      startY: event.clientY,
      originX: panel.x,
      originY: panel.y,
    }
  }

  async function refreshRadar() {
    const nextKey = Date.now()
    setPage(1)
    infiniteLoadInFlightRef.current = false
    setRefreshKey(nextKey)
    await radar.refresh(buildPath(nextKey, 1))
  }

  async function runNewsSync() {
    if (newsSyncInFlightRef.current) return
    newsSyncInFlightRef.current = true
    setSyncing(true)
    setActionError('')
    try {
      await apiPost<NewsRadarResponse>('/api/news/sync')
      await refreshRadar()
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error))
    } finally {
      newsSyncInFlightRef.current = false
      setSyncing(false)
    }
  }

  function hasAiInsight(event?: NewsRadarEvent | null) {
    return event?.insight?.generated_by === 'llm' && event.insight.llm_status === '可用'
  }

  function updateNewsEvent(updated: NewsRadarEvent) {
    setLoadedEvents((current) => current.map((event) => event.id === updated.id ? updated : event))
    setPanelDetails((current) => {
      const existing = current[updated.id]
      if (!existing?.data) return current
      return { ...current, [updated.id]: { ...existing, data: { ...existing.data, event: updated } } }
    })
  }

  async function runAiEnrichment(event: NewsRadarEvent) {
    if (hasAiInsight(event) || enrichingEventIds.has(event.id)) return
    setEnrichingEventIds((current) => new Set(current).add(event.id))
    setActionError('')
    try {
      const updated = await apiPost<NewsRadarEvent>(`/api/news/events/${encodeURIComponent(event.id)}/enrich`)
      updateNewsEvent(updated)
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error))
    } finally {
      setEnrichingEventIds((current) => {
        const next = new Set(current)
        next.delete(event.id)
        return next
      })
    }
  }

  async function markEvent(event: NewsRadarEvent, patch: { ignored?: boolean; starred?: boolean }) {
    setActionError('')
    try {
      const updated = await apiPatch<NewsRadarEvent>(`/api/news/events/${encodeURIComponent(event.id)}/mark`, patch)
      if (patch.ignored === true) closeNewsPanel(event.id)
      updateNewsEvent(updated)
      await refreshRadar()
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error))
    }
  }

  if (!radar.data) {
    return <LoadingBlock error={radar.error} />
  }

  const summary = radar.data.summary
  const items = loadedEvents.length > 0 ? loadedEvents : radar.data.events
  const topics = radar.data.topics
  const listEntries = buildNewsListEntries(items)
  const matchedEventCount = summary.filtered_events ?? summary.total_events ?? summary.visible_events
  const loadedEventCount = items.length
  const totalEventCount = summary.total_events || matchedEventCount
  const hasMoreNews = items.length < matchedEventCount
  const visibleEntries = listEntries
  const hasActiveFilters = newsType !== '全部' || sentiment !== '全部' || scope !== '全部' || confidence !== '全部' || priority !== '全部' || showIgnored || Boolean(searchQuery)
  const sourceState = radar.data.source_state || (summary.total_events > 0 ? 'live' : 'empty')
  const sourceMessage = radar.data.source_message || ''

  function clearNewsFilters() {
    setNewsType('全部')
    setSentiment('全部')
    setScope('全部')
    setConfidence('全部')
    setPriority('全部')
    setShowIgnored(false)
    setSearchText('')
    setSearchQuery('')
  }

  function emptyStateContent() {
    if (radar.loading || syncing) {
      return { tone: 'loading', title: '正在同步新闻情报', message: '当前请求完成后会自动更新事件列表。' }
    }
    if (sourceState === 'error') {
      return { tone: 'error', title: '新闻来源暂时不可用', message: sourceMessage || '系统会保留历史事件，并在下一次自动同步时重试。' }
    }
    if (sourceState === 'fallback') {
      return { tone: 'fallback', title: '缓存中暂无可展示事件', message: sourceMessage || '实时来源恢复后会自动更新。' }
    }
    if (summary.total_events === 0) {
      return { tone: 'empty', title: '等待首次新闻同步', message: sourceMessage || '系统会按当前配置自动拉取财联社电报和东方财富公告。' }
    }
    return { tone: 'filtered', title: '没有符合条件的新闻', message: '调整搜索词或筛选条件后再看。' }
  }
  const filterGroups = [
    { label: '类型', value: newsType, setValue: setNewsType, options: ['全部', '宏观政策', '产业政策', '公司公告', '业绩财报', '市场异动', '题材催化', '海外映射', '风险事件', '资金机构', '交易日历'] },
    { label: '方向', value: sentiment, setValue: setSentiment, options: ['全部', '利好', '利空', '中性'] },
    { label: '范围', value: scope, setValue: setScope, options: ['全部', '全市场', '指数', '行业', '个股', '海外', '未知'] },
    { label: '置信度', value: confidence, setValue: setConfidence, options: ['全部', '高', '中', '低'] },
    { label: '优先级', value: priority, setValue: setPriority, options: ['全部', '高优先级', '需要确认', '仅观察', '已标星'] }
  ]
  const summaryCards = [
    { label: '高优先级', value: summary.high_priority_events, tone: 'hot' },
    { label: '风险事件', value: summary.risk_events, tone: 'risk' },
    { label: '公告事件', value: summary.announcement_events, tone: 'notice' },
    { label: '主题聚合', value: summary.topic_count, tone: 'topic' },
    { label: 'LLM状态', value: radar.data.llm_status, tone: 'llm' },
    { label: '最近同步', value: compactDateTime(summary.latest_sync_time), tone: 'time' }
  ]
  const openTopic = (topic: NewsTopicCluster) => {
    const firstVisibleEvent = topic.event_ids.find((eventId) => items.some((item) => item.id === eventId)) || topic.event_ids[0]
    if (firstVisibleEvent) openNewsPanel(firstVisibleEvent)
  }
  const renderNewsAiButton = (event: NewsRadarEvent, className = 'news-card-ai-button') => {
    const done = hasAiInsight(event)
    const loading = enrichingEventIds.has(event.id)
    return (
      <button
        type="button"
        className={`${className}${done ? ' is-done' : ''}`}
        disabled={done || loading}
        title={done ? 'AI 已解读' : '只解读当前这一条新闻'}
        onClick={(clickEvent) => {
          clickEvent.stopPropagation()
          void runAiEnrichment(event)
        }}
      >
        {loading ? '解读中' : done ? '已解读' : 'AI解读'}
      </button>
    )
  }
  const emptyContent = emptyStateContent()

  return (
    <div className="news-page news-radar-page">
      <Section title="新闻情报雷达">
        <div className="news-radar-summary">
          {summaryCards.map((card) => (
            <div className={`news-radar-stat news-radar-stat-${card.tone}`} key={card.label}>
              <span>{card.label}</span>
              <strong>{card.value}</strong>
            </div>
          ))}
        </div>
        <div className="news-filter-bar news-radar-filter-bar">
          <div className="news-filter-summary">
            <strong>{totalEventCount}</strong>
            <span>条情报事件</span>
          </div>
          <label className="news-search-filter">
            <span>搜索</span>
            <input
              type="search"
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              placeholder="标题、代码、板块或关键词"
            />
          </label>
          <div className="news-sort-control" aria-label="新闻排序方式">
            <span>排序</span>
            <div>
              <button type="button" className={sortMode === 'smart' ? 'is-active' : ''} onClick={() => setSortMode('smart')}>智能</button>
              <button type="button" className={sortMode === 'latest' ? 'is-active' : ''} onClick={() => setSortMode('latest')}>最新</button>
            </div>
          </div>
          {filterGroups.map((group) => (
            <label key={group.label}>
              <span>{group.label}</span>
              <select value={group.value} onChange={(event) => group.setValue(event.target.value)}>
                {group.options.map((option) => (
                  <option value={option} key={option}>{option}</option>
                ))}
              </select>
            </label>
          ))}
          <label className="news-toggle-filter">
            <input type="checkbox" checked={showIgnored} onChange={(event) => setShowIgnored(event.target.checked)} />
            <span>显示已忽略</span>
          </label>
        </div>
        <div className="news-radar-status">
          <span className={`news-source-state news-source-state-${sourceState}`}>{radar.data.source_status}</span>
          <span>规则同步 {radar.data.sync_interval_seconds || 60} 秒</span>
          <span>标星 {summary.starred_events} 条</span>
          <span>已忽略 {summary.ignored_events} 条</span>
          {(radar.loading || syncing) && <span>同步中...</span>}
          {actionError && <span className="news-radar-error">{actionError}</span>}
        </div>
        {(sourceState === 'fallback' || sourceState === 'error') && items.length > 0 && (
          <div className={`news-source-banner news-source-banner-${sourceState}`}>
            <b>{sourceState === 'fallback' ? '正在展示缓存数据' : '新闻来源同步异常'}</b>
            <span>{radar.data.source_message}</span>
          </div>
        )}

        {topics.length > 0 && (
          <div className="news-topic-grid">
            {topics.map((topic) => (
              <button type="button" className={`news-topic-card news-sentiment-${topic.sentiment}`} key={topic.topic_id} onClick={() => openTopic(topic)}>
                <div>
                  <StatusPill value={topic.topic_type} />
                  <StatusPill value={topic.sentiment} />
                  <span className="news-priority-score">优先级 {topic.priority_score}</span>
                </div>
                <h3>{displayTitleForTopic(topic, items)}</h3>
                <p>{topic.investor_note}</p>
                <small>{displayTargetsForTopic(topic, items).join(' / ') || topic.actionability}</small>
              </button>
            ))}
          </div>
        )}

        {items.length === 0 && (
          <div className={`news-empty-state news-empty-state-${emptyContent.tone}`}>
            <b>{emptyContent.title}</b>
            <span>{emptyContent.message}</span>
            {hasActiveFilters && emptyContent.tone === 'filtered' && (
              <button type="button" onClick={clearNewsFilters}>清空筛选</button>
            )}
          </div>
        )}
        <div className="news-list news-radar-list">
          {visibleEntries.map((entry) => {
            if (entry.kind === 'group') {
              const groupItems = entry.items
              const compactAnnouncementGroups = mergeDuplicateNewsEvents(groupItems)
              const uniqueAnnouncementCount = compactAnnouncementGroups.length
              const lead = groupItems
                .slice()
                .sort((left, right) => (right.insight?.priority_score ?? 0) - (left.insight?.priority_score ?? 0))[0]
              const relatedNames = Array.from(new Set(groupItems.map(displayNameForNewsEvent).filter(Boolean)))
              const relatedSectors = normalizeStringArray(lead.related_sectors)
              const maxRisk = Math.max(...groupItems.map((event) => event.insight?.risk_score ?? 0))
              const maxCatalyst = Math.max(...groupItems.map((event) => event.insight?.catalyst_score ?? 0))
              const maxPriority = Math.max(...groupItems.map((event) => event.insight?.priority_score ?? 0))
              const latestTime = groupItems[0]?.publish_time || ''
              const groupedTypes = Array.from(new Set(groupItems.map((event) => event.type))).join(' / ')
              const groupedActions = Array.from(new Set(groupItems.map((event) => event.insight?.actionability || '仅观察'))).slice(0, 2).join(' / ')
              const groupStarred = groupItems.some((event) => event.starred)
              return (
                <article
                  className={`news-card news-radar-card news-announcement-group news-sentiment-${lead.sentiment} ${groupStarred ? 'is-starred' : ''}`}
                  key={entry.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => openNewsPanel(lead.id)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault()
                      openNewsPanel(lead.id)
                    }
                  }}
                >
                  <div className="news-card-head">
                    <div className="news-card-meta">
                      <StatusPill value="公告集合" />
                      <StatusPill value={lead.sentiment} />
                      <StatusPill value={groupedActions || '仅观察'} />
                      <time>{textValue(latestTime, '暂无时间')}</time>
                      <span>
                        {entry.groupLabel} · {uniqueAnnouncementCount} 条公告
                        {groupItems.length > uniqueAnnouncementCount ? ` · ${groupItems.length} 条来源` : ''}
                        {' '}· 来源等级 {lead.source_tier}
                      </span>
                    </div>
                    <div className="news-score-strip" aria-label="公告集合评分">
                      <span className="news-score-pill news-score-risk"><em>风险</em><strong>{maxRisk}</strong></span>
                      <span className="news-score-pill news-score-catalyst"><em>催化</em><strong>{maxCatalyst}</strong></span>
                      <span className="news-score-pill news-score-priority"><em>优先级</em><strong>{maxPriority}</strong></span>
                    </div>
                    {renderNewsAiButton(lead)}
                  </div>
                  <h3>{entry.groupLabel} 公告集合（{uniqueAnnouncementCount}条）</h3>
                  <p>{lead.insight?.investor_note || `${entry.groupLabel} 在同一批次出现多条公告，已合并展示，建议优先查看高优先级和风险提示类公告。`}</p>
                  <div className="news-group-list">
                    {compactAnnouncementGroups.slice(0, 6).map((group) => (
                      <button
                        type="button"
                        key={group.id}
                        onClick={(clickEvent) => {
                          clickEvent.stopPropagation()
                          openNewsPanel(group.lead.id)
                        }}
                      >
                        <span>{group.lead.type}</span>
                        <b>{group.lead.title}</b>
                        <em>{group.items.length > 1 ? `合并 ${group.items.length} 条来源` : `优先级 ${group.priorityScore}`}</em>
                      </button>
                    ))}
                  </div>
                  {uniqueAnnouncementCount > 6 && <small className="news-group-more">还有 {uniqueAnnouncementCount - 6} 条公告，可通过筛选或详情继续查看。</small>}
                  <div className="news-card-foot">
                    <small>{[...relatedSectors, ...relatedNames, groupedTypes].filter(Boolean).join(' / ') || '公告集合'}</small>
                    <div className="news-card-actions">
                      <button type="button" onClick={(event) => { event.stopPropagation(); openNewsPanel(lead.id) }}>
                        查看重点
                      </button>
                    </div>
                  </div>
                </article>
              )
            }
            const item = entry.items[0]
            if (!item) return null
            const insight = item.insight
            const relatedCodes = normalizeStringArray(item.related_codes)
            const relatedSectors = normalizeStringArray(item.related_sectors)
            const businessTags = newsBusinessTags(item)
            const headlineMeta = [item.scope, item.horizon, item.market_state, ...relatedSectors, ...relatedCodes].filter(Boolean)
            return (
              <article
                className={`news-card news-radar-card news-sentiment-${item.sentiment} ${item.starred ? 'is-starred' : ''} ${item.ignored ? 'is-ignored' : ''}`}
                key={item.id}
                role="button"
                tabIndex={0}
                onClick={() => openNewsPanel(item.id)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    openNewsPanel(item.id)
                  }
                }}
              >
                <div className="news-card-head">
                  <div className="news-card-meta">
                    <StatusPill value={item.type} />
                    <StatusPill value={item.sentiment} />
                    <StatusPill value={insight?.actionability || '仅观察'} />
                    <time>{textValue(item.publish_time, '暂无时间')}</time>
                    <span>{textValue(item.source, '未知来源')} · 来源等级 {item.source_tier}</span>
                  </div>
                  <div className="news-score-strip" aria-label="新闻评分">
                    <span className="news-score-pill news-score-risk"><em>风险</em><strong>{insight?.risk_score ?? 0}</strong></span>
                    <span className="news-score-pill news-score-catalyst"><em>催化</em><strong>{insight?.catalyst_score ?? 0}</strong></span>
                    <span className="news-score-pill news-score-priority"><em>优先级</em><strong>{insight?.priority_score ?? 0}</strong></span>
                  </div>
                  {renderNewsAiButton(item)}
                </div>
                <h3>{item.starred ? '★ ' : ''}{textValue(item.title, '未命名资讯')}</h3>
                {item.summary && item.summary !== item.title && <p>{item.summary}</p>}
                {businessTags.length > 0 && (
                  <div className="news-business-tags">
                    {businessTags.map((tag) => (
                      <span className={`news-business-tag news-business-tag-${tag.kind}`} key={`${tag.kind}-${tag.label}`}>{tag.label}</span>
                    ))}
                  </div>
                )}
                <div className="news-card-foot">
                  <small>{headlineMeta.join(' / ') || '暂无关联标签'}</small>
                  <div className="news-card-actions">
                    {item.url && (
                      <a href={item.url} target="_blank" rel="noreferrer" onClick={(event) => event.stopPropagation()}>
                        原文
                      </a>
                    )}
                    <button type="button" onClick={(event) => { event.stopPropagation(); void markEvent(item, { starred: !item.starred }) }}>
                      {item.starred ? '取消星标' : '标星'}
                    </button>
                    <button type="button" onClick={(event) => { event.stopPropagation(); void markEvent(item, { ignored: !item.ignored }) }}>
                      {item.ignored ? '恢复' : '忽略'}
                    </button>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
        {items.length > 0 && (
          <div className={`news-infinite-loader${radar.error ? ' is-error' : ''}`} ref={loadMoreRef} aria-live="polite">
            {radar.error
              ? `加载下一批失败：${radar.error}`
              : hasMoreNews
                ? (radar.loading ? '正在加载下一批情报...' : `继续向下滚动加载更多，已载入 ${loadedEventCount} / ${matchedEventCount}`)
                : `已载入全部 ${loadedEventCount} 条情报`}
          </div>
        )}
      </Section>

      {openPanels.length > 0 && (
        <div className="news-floating-layer" aria-label="新闻详情浮窗">
          {openPanels.map((panel) => {
            const panelDetail = panelDetails[panel.eventId] || {}
            const panelEvent = panelDetail.data?.event || items.find((item) => item.id === panel.eventId)
            const panelTopic = panelDetail.data?.topic || topicForEvent(panel.eventId, topics)
            const detailRelatedEvents = panelDetail.data?.related_events || []
            const timelinePool = [...detailRelatedEvents, ...items]
            const topicTimelineEvents = panelTopic ? timelineEventsForTopic(panelTopic, timelinePool, panelEvent) : []
            const relatedTimelineEvents = panelEvent ? timelineEventsForRelatedEvent(panelEvent, timelinePool) : []
            const timelineEvents = relatedTimelineEvents.length > 1 ? relatedTimelineEvents : topicTimelineEvents
            const timelineGroups = panelEvent ? mergeTimelineEvents(timelineEvents, panelEvent.id) : []
            const timelineDisplayGroups = [...timelineGroups].reverse()
            return (
              <aside
                className="news-detail-drawer news-floating-detail"
                key={panel.eventId}
                style={{ left: panel.x, top: panel.y, zIndex: 80 + panel.order }}
                onMouseDown={() => bringNewsPanelToFront(panel.eventId)}
                aria-label="新闻详情"
              >
                <div className="news-floating-handle" onMouseDown={(event) => startNewsPanelDrag(event, panel)}>
                  <span>{panelEvent ? displayNameForNewsEvent(panelEvent) || '新闻详情' : '读取详情'}</span>
                  <button type="button" className="news-drawer-close" onMouseDown={(event) => event.stopPropagation()} onClick={() => closeNewsPanel(panel.eventId)}>关闭</button>
                </div>
                {panelDetail.error && <div className="empty error">详情读取失败：{panelDetail.error}</div>}
                {!panelEvent && !panelDetail.error && <div className="empty">正在读取情报详情...</div>}
                {panelEvent && (
                  <>
                    <div className="news-detail-head">
                      <div>
                        <StatusPill value={panelEvent.type} />
                        <StatusPill value={panelEvent.sentiment} />
                        <StatusPill value={panelEvent.insight?.actionability || '仅观察'} />
                      </div>
                      <h2>{panelEvent.title}</h2>
                      <p>{panelEvent.summary}</p>
                      <small>{textValue(panelEvent.source, '未知来源')} · {textValue(panelEvent.publish_time, '暂无时间')}</small>
                    </div>
                    {panelTopic && (
                      <div className="news-detail-topic">
                        <b>{displayTitleForTopic(panelTopic, items)}</b>
                        <span>{panelTopic.investor_note}</span>
                      </div>
                    )}
                    {timelineGroups.length > 1 && (
                      <div className="news-detail-timeline">
                        <div className="news-detail-timeline-head">
                          <b>事件时间轴</b>
                          <span>{timelineGroups.length} 个节点 · {timelineEvents.length} 条原始信息</span>
                        </div>
                        <div className="news-timeline-list">
                          {timelineDisplayGroups.map((group, index) => (
                            <button
                              type="button"
                              className={`news-timeline-item${group.active ? ' is-active' : ''}`}
                              key={group.id}
                              onClick={() => openNewsPanel(group.lead.id)}
                            >
                              <time>
                                <span>#{timelineGroups.length - index}</span>
                                {compactDateTime(group.items[0]?.publish_time || group.lead.publish_time)}
                              </time>
                              <div>
                                <div className="news-timeline-tags">
                                  <StatusPill value={group.lead.type} />
                                  <StatusPill value={group.lead.sentiment} />
                                  <span>优先级 {group.priorityScore}</span>
                                  {group.items.length > 1 && <em>合并 {group.items.length} 条同公告</em>}
                                </div>
                                <b>{group.lead.title}</b>
                                <p>{group.lead.insight?.investor_note || group.lead.summary}</p>
                              </div>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                    <div className="news-detail-section">
                      <b>影响路径</b>
                      <p>{normalizeInsightText(panelEvent.insight?.impact_path) || '暂无影响路径'}</p>
                    </div>
                    <div className="news-detail-section">
                      <b>受影响对象</b>
                      <p>{normalizeInsightText(panelEvent.insight?.affected_targets) || [...panelEvent.related_sectors, ...panelEvent.related_codes].join(' / ') || '暂无映射'}</p>
                    </div>
                    <div className="news-detail-scoreboard">
                      <span>风险 {panelEvent.insight?.risk_score ?? 0}</span>
                      <span>催化 {panelEvent.insight?.catalyst_score ?? 0}</span>
                      <span>优先级 {panelEvent.insight?.priority_score ?? 0}</span>
                      <span>{panelEvent.insight?.llm_status || '规则兜底'}</span>
                    </div>
                    <div className="news-detail-actions">
                      {panelEvent.url && <a href={panelEvent.url} target="_blank" rel="noreferrer">打开原文</a>}
                      {renderNewsAiButton(panelEvent, 'news-detail-ai-button')}
                      <button type="button" onClick={() => void markEvent(panelEvent, { starred: !panelEvent.starred })}>
                        {panelEvent.starred ? '取消星标' : '标星'}
                      </button>
                      <button type="button" onClick={() => void markEvent(panelEvent, { ignored: !panelEvent.ignored })}>
                        {panelEvent.ignored ? '恢复显示' : '忽略'}
                      </button>
                    </div>
                  </>
                )}
              </aside>
            )
          })}
        </div>
      )}
    </div>
  )
}

function NewsTimes() {
  const [newsType, setNewsType] = useState('全部')
  const [sentiment, setSentiment] = useState('全部')
  const [scope, setScope] = useState('全部')
  const [confidence, setConfidence] = useState('全部')
  const [page, setPage] = useState(1)
  const pageSize = 12
  const query = new URLSearchParams()
  query.set('limit', '120')
  if (newsType !== '全部') query.set('type', newsType)
  if (sentiment !== '全部') query.set('sentiment', sentiment)
  if (scope !== '全部') query.set('scope', scope)
  if (confidence !== '全部') query.set('confidence', confidence)
  const timeline = useApi<NewsEvent[]>(`/api/news/timeline?${query.toString()}`)

  useEffect(() => {
    setPage(1)
  }, [newsType, sentiment, scope, confidence])

  if (!timeline.data) {
    return <LoadingBlock error={timeline.error} />
  }

  const items = timeline.data
  const totalPages = Math.max(1, Math.ceil(items.length / pageSize))
  const currentPage = Math.min(page, totalPages)
  const pageStart = (currentPage - 1) * pageSize
  const visibleItems = items.slice(pageStart, pageStart + pageSize)
  const pageText = items.length > 0 ? `${pageStart + 1}-${Math.min(pageStart + pageSize, items.length)} / ${items.length}` : '0 / 0'
  const filterGroups = [
    { label: '类型', value: newsType, setValue: setNewsType, options: ['全部', '宏观政策', '产业政策', '公司公告', '业绩财报', '市场异动', '题材催化', '海外映射', '风险事件', '资金机构', '交易日历'] },
    { label: '方向', value: sentiment, setValue: setSentiment, options: ['全部', '利好', '利空', '中性'] },
    { label: '范围', value: scope, setValue: setScope, options: ['全部', '全市场', '指数', '行业', '个股', '海外', '未知'] },
    { label: '置信度', value: confidence, setValue: setConfidence, options: ['全部', '高', '中', '低'] }
  ]

  return (
    <div className="news-page">
      <Section title="新闻时报">
        <div className="news-filter-bar">
          <div className="news-filter-summary">
            <strong>{items.length}</strong>
            <span>条结构化事件</span>
          </div>
          {filterGroups.map((group) => (
            <label key={group.label}>
              <span>{group.label}</span>
              <select value={group.value} onChange={(event) => group.setValue(event.target.value)}>
                {group.options.map((option) => (
                  <option value={option} key={option}>{option}</option>
                ))}
              </select>
            </label>
          ))}
          <div className="news-page-size">
            <span>分页</span>
            <strong>每页 {pageSize} 条</strong>
          </div>
        </div>
        {items.length === 0 && <div className="empty">当前筛选条件下暂无结构化新闻事件。</div>}
        <div className="news-list">
          {visibleItems.map((item) => {
            const relatedCodes = normalizeStringArray(item.related_codes)
            const relatedSectors = normalizeStringArray(item.related_sectors)
            const watchPoints = normalizeStringArray(item.ai_reading?.watch_points)
            const cardClassName = `news-card news-event-card news-type-${item.type} news-sentiment-${item.sentiment} news-confidence-${item.confidence}`
            const cardContent = (
              <>
                <div className="news-card-head">
                  <StatusPill value={item.type} />
                  <StatusPill value={item.sentiment} />
                  <StatusPill value={`置信度${item.confidence}`} />
                  <time>{textValue(item.publish_time, '暂无时间')}</time>
                  <span>{textValue(item.source, '未知来源')} · 来源等级 {item.source_tier}</span>
                </div>
                <h3>{textValue(item.title, '未命名资讯')}</h3>
                {item.summary && item.summary !== item.title && <p>{item.summary}</p>}
                <div className="news-ai-reading">
                  <div>
                    <b>影响解读</b>
                    <span>{item.ai_reading?.why_matters || '等待结构化解读'}</span>
                  </div>
                  <div>
                    <b>观察点</b>
                    <span>{watchPoints.length > 0 ? watchPoints.join('、') : '等待市场反应确认'}</span>
                  </div>
                  <div>
                    <b>风险</b>
                    <span>{item.ai_reading?.risk || '缺少量价确认前只作为线索'}</span>
                  </div>
                </div>
                <div className="news-card-foot">
                  <small>
                    {[item.scope, item.horizon, item.market_state, ...relatedSectors, ...relatedCodes].filter(Boolean).join(' / ') || '暂无关联标签'}
                  </small>
                  {item.confidence === '低' && <small className="news-source-warning">待验证</small>}
                </div>
              </>
            )
            if (item.url) {
              return (
                <a className={cardClassName} href={item.url} target="_blank" rel="noreferrer" key={item.id} title="查看详情">
                  {cardContent}
                </a>
              )
            }
            return (
              <article className={cardClassName} key={item.id}>
                {cardContent}
              </article>
            )
          })}
        </div>
        {items.length > pageSize && (
          <div className="news-pagination" role="navigation" aria-label="新闻分页">
            <button type="button" onClick={() => setPage(1)} disabled={currentPage === 1}>首页</button>
            <button type="button" onClick={() => setPage((value) => Math.max(1, value - 1))} disabled={currentPage === 1}>上一页</button>
            <span>第 {currentPage} / {totalPages} 页 · {pageText}</span>
            <button type="button" onClick={() => setPage((value) => Math.min(totalPages, value + 1))} disabled={currentPage === totalPages}>下一页</button>
            <button type="button" onClick={() => setPage(totalPages)} disabled={currentPage === totalPages}>末页</button>
          </div>
        )}
      </Section>
    </div>
  )
}

function MarketEventRow({ item }: { item: MarketEventItem }) {
  const isRumor = item.verification_status === 'rumor'
  const isCompleted = item.status === 'completed'
  return (
    <article className={`market-event-row ${isRumor ? 'is-rumor' : 'is-confirmed'} ${isCompleted ? 'is-completed' : ''}`}>
      <div className="market-event-date">
        <time>{item.display_date}</time>
        <span>{item.status_label}</span>
        <small>核验 {item.verified_at}</small>
      </div>
      <div className="market-event-core">
        <div className="market-event-title-line">
          <h2>{item.title}</h2>
          <div className="market-event-flags">
            {isRumor && item.importance === 'high' && <span className="market-event-high-attention">高度关注</span>}
            {item.related_event_id && <span className="market-event-related">关联已确认事项</span>}
            <span>{item.category} / {item.event_type}</span>
          </div>
        </div>
        <div className="market-event-sector-list">
          {item.affected_sectors.map((sector) => <span key={`${item.id}-${sector}`}>{sector}</span>)}
        </div>
        <p>{item.expected_impact}</p>
      </div>
      <div className="market-event-evidence">
        <strong>{isRumor ? '待核验线索' : isCompleted ? '核验结果' : '后续关注'}</strong>
        <ul>
          {item.watch_points.map((point, index) => <li key={`${item.id}-watch-${index}`}>{point}</li>)}
        </ul>
        <p>{item.risk_note}</p>
        {item.source_url ? (
          <a href={item.source_url} target="_blank" rel="noreferrer">{item.source_name} · {item.source_published_at}</a>
        ) : (
          <span className="market-event-source-missing">{item.source_name || '来源待补'}</span>
        )}
      </div>
    </article>
  )
}

function MarketEventCalendar() {
  const calendar = useRefreshableApi<MarketEventCalendarResponse>('/api/market-events')
  const initialView = new URLSearchParams(window.location.search).get('events')
  const [view, setView] = useState<'confirmed' | 'rumor' | 'completed'>(() => (
    initialView === 'rumor' || initialView === 'completed' ? initialView : 'confirmed'
  ))
  const [syncing, setSyncing] = useState(false)

  function selectView(nextView: 'confirmed' | 'rumor' | 'completed') {
    setView(nextView)
    const url = new URL(window.location.href)
    url.searchParams.set('events', nextView)
    window.history.replaceState({}, '', url)
  }

  async function refreshCalendar() {
    setSyncing(true)
    try {
      const response = await fetch('/api/market-events/refresh', { method: 'POST' })
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      await response.json()
      await calendar.refresh()
    } catch {
      await calendar.refresh()
    } finally {
      setSyncing(false)
    }
  }

  if (!calendar.data) return <LoadingBlock error={calendar.error} />

  const completedItems = calendar.data.completed ?? []
  const completedCount = calendar.data.completed_count ?? completedItems.length
  const items = view === 'confirmed'
    ? calendar.data.confirmed
    : view === 'rumor'
      ? calendar.data.rumors
      : completedItems
  return (
    <div className="market-event-calendar">
      <div className="market-event-toolbar">
        <div className="market-event-tabs" role="tablist" aria-label="消息核验状态">
          <button type="button" role="tab" aria-selected={view === 'confirmed'} className={view === 'confirmed' ? 'active' : ''} onClick={() => selectView('confirmed')}>
            已确认消息 <b>{calendar.data.confirmed_count}</b>
          </button>
          <button type="button" role="tab" aria-selected={view === 'rumor'} className={view === 'rumor' ? 'active rumor' : 'rumor'} onClick={() => selectView('rumor')}>
            市场流言（未确认） <b>{calendar.data.rumor_count}</b>
          </button>
          <button type="button" role="tab" aria-selected={view === 'completed'} className={view === 'completed' ? 'active completed' : 'completed'} onClick={() => selectView('completed')}>
            已结束 <b>{completedCount}</b>
          </button>
        </div>
        <div className="market-event-toolbar-meta">
          <span>更新 {compactDateTime(calendar.data.updated_at)}</span>
          <button type="button" onClick={() => void refreshCalendar()} disabled={calendar.loading || syncing}>{calendar.loading || syncing ? '同步中' : '同步并核验'}</button>
        </div>
      </div>

      {calendar.data.maintenance?.stale_event_count ? <div className="market-event-rumor-strip">有 {calendar.data.maintenance.stale_event_count} 条进行中事件超过 7 天未续核，等待下一次核验任务。</div> : null}
      {calendar.data.maintenance?.candidate_count ? <div className="market-event-rumor-strip">本轮自动归集 {calendar.data.maintenance.candidate_count} 条可追溯线索，均停留在“市场流言（未确认）”。</div> : null}
      {view === 'rumor' && <div className="market-event-rumor-strip">未确认消息不得进入正式报告；后续以官方公告或多源交叉核验结果升级。</div>}
      {calendar.error && <div className="empty error">刷新失败：{calendar.error}</div>}
      <section className={`market-event-list ${view === 'rumor' ? 'rumor-view' : ''}`}>
        <div className="market-event-list-head">
          <span>时间 / 状态</span><span>事件 / 潜在影响</span><span>核验 / 来源</span>
        </div>
        {items.length > 0 ? items.map((item) => <MarketEventRow key={item.id} item={item} />) : (
          <div className="market-event-empty">{view === 'confirmed' ? '当前没有处于展示周期内的已确认事件' : view === 'rumor' ? '当前没有可追溯来源的未确认市场流言' : '当前展示周期内没有已结束事件'}</div>
        )}
      </section>
    </div>
  )
}

function StrategyReports() {
  const reports = useApi<StrategyReportIndex>('/api/reports/strategy')

  if (!reports.data) {
    return <LoadingBlock error={reports.error} />
  }

  const categories = Object.entries(reports.data.categories)

  return (
    <div className="strategy-report-page">
      <Section title="报告索引" tone="orange">
        <div className="report-category-grid">
          {categories.map(([name, count]) => (
            <div key={name}>
              <span>{name}</span>
              <strong>{count}</strong>
            </div>
          ))}
        </div>
        <p className="monitor-footnote">当前展示本地报告索引和摘要，不生成买卖执行命令。更新时间：{compactDateTime(reports.data.updated_at)}</p>
      </Section>

      <Section title="策略报告">
        {reports.data.reports.length === 0 && <div className="empty">本地暂无早盘、午盘、收盘或晚间策略报告，可在自动任务中生成后回到这里查看。</div>}
        <div className="report-list">
          {reports.data.reports.map((item) => (
            <article className="report-card" key={item.id}>
              <div className="report-card-head">
                <StatusPill value={item.report_type} />
                <time>{item.date || compactDateTime(item.updated_at)}</time>
                <span>{item.format.toUpperCase()}</span>
              </div>
              <h3>{item.title}</h3>
              <p>{item.summary || '该报告暂无可预览摘要。'}</p>
              <small>{item.path}</small>
            </article>
          ))}
        </div>
      </Section>
    </div>
  )
}

function TaskCenter() {
  const [refreshKey, setRefreshKey] = useState(0)
  const tasks = useApi<TaskDefinition[]>(`/api/tasks?refresh=${refreshKey}`)
  const runs = useApi<TaskRun[]>(`/api/runs?refresh=${refreshKey}`)
  const [running, setRunning] = useState<string | null>(null)

  async function run(id: string) {
    setRunning(id)
    try {
      await apiPost(`/api/tasks/${id}/run`)
      setRefreshKey((value) => value + 1)
    } finally {
      setRunning(null)
    }
  }

  if (!tasks.data || !runs.data) return <LoadingBlock error={tasks.error || runs.error} />

  const stageGroups = tasks.data.reduce<Array<{ stage: string; tasks: TaskDefinition[] }>>((groups, task) => {
    const group = groups.find((item) => item.stage === task.stage)
    if (group) {
      group.tasks.push(task)
    } else {
      groups.push({ stage: task.stage, tasks: [task] })
    }
    return groups
  }, [])
  const enabledTasks = tasks.data.filter((task) => task.enabled).length
  const failedRuns = runs.data.filter((run) => run.status === '失败').length
  const lastRun = runs.data[0]
  const stageTone = (stage: string) => {
    if (stage.includes('早盘')) return 'premarket'
    if (stage.includes('盘中')) return 'intraday'
    if (stage.includes('休市') || stage.includes('盘后')) return 'postmarket'
    if (stage.includes('报告')) return 'report'
    return 'maintenance'
  }
  const shortDateTime = (value?: string | null) => {
    if (!value) return '--'
    return new Date(value).toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  }
  const latestRunByTask = new Map<string, TaskRun>()
  for (const runItem of runs.data) {
    if (!latestRunByTask.has(runItem.task_id)) latestRunByTask.set(runItem.task_id, runItem)
  }

  const manualTasks = tasks.data.filter((task) => task.allow_manual_run).length
  const runSuccessCount = runs.data.filter((runItem) => runItem.status === '成功').length

  return (
    <div className="task-console">
      <header className="task-page-header">
        <div>
          <span className="eyebrow">自动任务中心</span>
          <h2>日内任务排班与运行状态</h2>
          <p>统一查看数据刷新、报告生成和系统维护任务；手动运行只会触发当前允许的任务。</p>
        </div>
        <div className="task-header-status">
          <span className="task-status-dot" aria-hidden="true" />
          <div><b>调度概览</b><small>{lastRun ? `最近运行 ${shortDateTime(lastRun.started_at)}` : '暂无运行记录'}</small></div>
        </div>
      </header>

      <div className="task-summary-grid" aria-label="任务摘要">
        <div><span>任务总数</span><strong>{tasks.data.length}</strong><small>已登记任务</small></div>
        <div className="is-positive"><span>启用中</span><strong>{enabledTasks}</strong><small>等待排班执行</small></div>
        <div className={failedRuns ? 'is-danger' : ''}><span>运行失败</span><strong>{failedRuns}</strong><small>当前记录范围</small></div>
        <div><span>可手动运行</span><strong>{manualTasks}</strong><small>{runSuccessCount} 次成功记录</small></div>
      </div>

      <div className="task-console-layout">
        <section className="task-schedule-panel" aria-label="任务排班">
          <header className="task-panel-header">
            <div>
              <span>执行计划</span>
              <h3>今日任务线</h3>
            </div>
            <button type="button" onClick={() => setRefreshKey((value) => value + 1)}>刷新</button>
          </header>
          <div className="task-stage-list">
            {stageGroups.map((group) => (
              <article className={`task-stage-card tone-${stageTone(group.stage)}`} key={group.stage}>
                <div className="task-stage-title">
                  <b>{group.stage}</b>
                  <span>{group.tasks.length} 项</span>
                </div>
                <div className="task-stage-items">
                  {group.tasks.map((task) => {
                    const latest = latestRunByTask.get(task.id)
                    return (
                      <div className={`task-console-row ${task.enabled ? '' : 'disabled'}`} key={task.id}>
                        <time>{task.schedule_time}</time>
                        <div className="task-console-copy">
                          <div>
                            <b>{task.name}</b>
                            {latest && <StatusPill value={latest.status} />}
                            {!task.enabled && <span className="task-muted-pill">停用</span>}
                          </div>
                          <p>{task.description}</p>
                          <small>
                            {task.command_task || task.schedule_mode}
                            {task.dependencies.length > 0 ? ` · 依赖 ${task.dependencies.length} 项` : ''}
                            {task.allow_degraded_dependencies ? ' · 允许降级' : ''}
                          </small>
                        </div>
                        <button
                          type="button"
                          disabled={running === task.id || !task.allow_manual_run}
                          onClick={() => void run(task.id)}
                        >
                          {running === task.id ? '运行中' : '手动运行'}
                        </button>
                      </div>
                    )
                  })}
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="task-runs-panel" aria-label="运行记录">
          <header className="task-panel-header">
            <div>
              <span>执行反馈</span>
              <h3>运行记录</h3>
            </div>
          </header>
          <div className="task-run-feed">
            {runs.data.length === 0 && <div className="empty">暂无运行记录</div>}
            {runs.data.map((runItem) => (
              <article className={`task-run-card ${runItem.status === '失败' ? 'is-failed' : runItem.status === '成功' ? 'is-success' : ''}`} key={`${runItem.id}-${runItem.started_at}`}>
                <div className="task-run-head">
                  <StatusPill value={runItem.status} />
                  <time>{shortDateTime(runItem.started_at)}</time>
                </div>
                <b>{runItem.task_name}</b>
                <p>{runItem.message}</p>
                {runItem.output && <small>{runItem.output}</small>}
              </article>
            ))}
          </div>
        </section>
      </div>
    </div>
  )
}

function DataEntry() {
  const [refreshKey, setRefreshKey] = useState(0)
  const actions = useApi<TradeAction[]>(`/api/trade-actions?refresh=${refreshKey}`)
  const [form, setForm] = useState<TradeAction>({
    trade_date: new Date().toISOString().slice(0, 10),
    trade_time: '',
    code: '',
    name: '',
    direction: '买入',
    price: 0,
    shares: 0,
    account: '',
    source: '手动录入',
    note: ''
  })
  const [importText, setImportText] = useState('')
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [message, setMessage] = useState('')

  async function saveForm() {
    setMessage('')
    await apiPost<TradeAction>('/api/trade-actions', form)
    setMessage('交易动作已保存')
    setRefreshKey((value) => value + 1)
  }

  async function previewImport() {
    const result = await apiPost<ImportPreview>('/api/trade-actions/import-text', {
      text: importText,
      trade_date: form.trade_date
    })
    setPreview(result)
  }

  async function savePreview() {
    if (!preview) return
    for (const action of preview.actions) {
      await apiPost<TradeAction>('/api/trade-actions', action)
    }
    setMessage(`已保存 ${preview.actions.length} 条导入记录`)
    setPreview(null)
    setImportText('')
    setRefreshKey((value) => value + 1)
  }

  return (
    <div className="grid two">
      <Section title="交易动作录入" tone="yellow">
        <div className="form-grid">
          <label>日期<input value={form.trade_date} onChange={(event) => setForm({ ...form, trade_date: event.target.value })} /></label>
          <label>时间<input value={form.trade_time || ''} onChange={(event) => setForm({ ...form, trade_time: event.target.value })} placeholder="09:35:00" /></label>
          <label>代码<input value={form.code} onChange={(event) => setForm({ ...form, code: event.target.value })} /></label>
          <label>名称<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
          <label>方向
            <select value={form.direction} onChange={(event) => setForm({ ...form, direction: event.target.value as TradeAction['direction'] })}>
              <option>买入</option>
              <option>卖出</option>
              <option>持有</option>
              <option>观察</option>
            </select>
          </label>
          <label>价格<input type="number" value={form.price} onChange={(event) => setForm({ ...form, price: Number(event.target.value) })} /></label>
          <label>股数<input type="number" value={form.shares} onChange={(event) => setForm({ ...form, shares: Number(event.target.value) })} /></label>
          <label>账户<input value={form.account} onChange={(event) => setForm({ ...form, account: event.target.value })} /></label>
          <label className="wide">备注<input value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} /></label>
        </div>
        <button className="primary-action" onClick={() => void saveForm()}>保存交易动作</button>
        {message && <div className="warning-list">{message}</div>}
      </Section>

      <Section title="文本导入">
        <p className="muted">格式：代码 方向 价格 股数 名称 时间。示例：600160 买入 51.626 21200 巨化股份 09:34:49</p>
        <textarea value={importText} onChange={(event) => setImportText(event.target.value)} rows={8} />
        <div className="button-row">
          <button className="primary-action" onClick={() => void previewImport()}>解析预览</button>
          <button className="primary-action" disabled={!preview || preview.actions.length === 0} onClick={() => void savePreview()}>确认保存</button>
        </div>
        {preview && (
          <div className="import-preview">
            <b>可导入：{preview.actions.length} 条</b>
            {preview.errors.map((error) => <p key={error} className="error-text">{error}</p>)}
          </div>
        )}
      </Section>

      <Section title="已录入动作" tone="blue">
        {!actions.data && <LoadingBlock error={actions.error} />}
        {actions.data && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>日期</th>
                  <th>时间</th>
                  <th>代码</th>
                  <th>名称</th>
                  <th>方向</th>
                  <th>价格</th>
                  <th>股数</th>
                  <th>来源</th>
                </tr>
              </thead>
              <tbody>
                {actions.data.map((action, index) => (
                  <tr key={`${action.created_at}-${index}`}>
                    <td>{action.trade_date}</td>
                    <td>{action.trade_time || '-'}</td>
                    <td>{action.code}</td>
                    <td>{action.name}</td>
                    <td>{action.direction}</td>
                    <td>{action.price}</td>
                    <td>{action.shares}</td>
                    <td>{action.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  )
}

function IntradayT() {
  const intraday = useApi<IntradayTOverview>('/api/realtime/intraday-t')
  if (!intraday.data) return <LoadingBlock error={intraday.error} />
  return (
    <div className="grid two">
      <Section title="做 T 配置迁移状态" tone="orange">
        <p className="big-conclusion">{intraday.data.data_state.reason}</p>
        <div className="muted">{intraday.data.source_file}</div>
      </Section>
      <Section title="旧配置持仓预览">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>启用</th>
                <th>代码</th>
                <th>名称</th>
                <th>成本价</th>
                <th>股数</th>
                <th>操作记录</th>
              </tr>
            </thead>
            <tbody>
              {intraday.data.positions.map((position, index) => (
                <tr key={`${position['代码']}-${index}`}>
                  <td>{String(position['启用'])}</td>
                  <td>{String(position['代码'])}</td>
                  <td>{String(position['名称'])}</td>
                  <td>{String(position['成本价'] ?? '-')}</td>
                  <td>{String(position['持有股数'] ?? '-')}</td>
                  <td>{Array.isArray(position['操作记录']) ? position['操作记录'].length : 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
      {intraday.data.action_cards.map((card) => (
        <ActionCardView key={card.id} card={card} />
      ))}
    </div>
  )
}


function isTaskNode(id: string): boolean {
  return id.startsWith('task:')
}

function isSkillNode(id: string): boolean {
  return id.startsWith('skill:')
}

function isScriptNodeId(id: string): boolean {
  return id.startsWith('script:')
}

function readStoredDisplayMode(key: string): BlueprintDisplayMode {
  if (typeof window === 'undefined') return 'hidden'
  const value = window.localStorage.getItem(key)
  return value === 'expanded' || value === 'hidden' || value === 'grouped' ? value : 'hidden'
}

function stringFromUnknown(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function getNodeTypeAndPaths(node: SkillGraphNode | Node) {
  const data = 'data' in node ? (node.data as Record<string, unknown> | undefined) : undefined
  const explicitType = 'node_type' in node ? node.node_type : stringFromUnknown(data?.nodeType || data?.kind || data?.category || data?.type)
  const rawLabel = 'label' in node ? node.label : stringFromUnknown(data?.label)
  const path = 'path' in node ? node.path : stringFromUnknown(data?.filePath || data?.scriptPath || data?.modulePath)
  return {
    data,
    explicitType,
    rawLabel,
    normalizedType: explicitType.toLowerCase(),
    label: rawLabel.toLowerCase(),
    path,
    lowerPath: path.toLowerCase()
  }
}

function isScriptNode(node: SkillGraphNode | Node): boolean {
  const { data, explicitType, rawLabel, normalizedType, label, lowerPath } = getNodeTypeAndPaths(node)
  const role = stringFromUnknown(data?.role)
  if (isSkillNode(node.id) || explicitType === 'Skill' || normalizedType === 'skill') return false
  if (role === 'entry' || role === 'router' || role === 'category' || role === 'skill' || role === 'task') return false
  if (explicitType === '参考文档' || normalizedType === 'document' || normalizedType === '文档') return false

  return (
    isScriptNodeId(node.id) ||
    normalizedType === '脚本' ||
    normalizedType === 'script' ||
    normalizedType === 'module' ||
    rawLabel.startsWith('脚本:') ||
    label.includes('.py') ||
    lowerPath.endsWith('.py') ||
    Boolean(data?.scriptPath || data?.modulePath)
  )
}

function isDocumentNode(node: SkillGraphNode | Node): boolean {
  const { data, explicitType, rawLabel, normalizedType, label, lowerPath } = getNodeTypeAndPaths(node)
  const role = stringFromUnknown(data?.role)
  if (isSkillNode(node.id) || explicitType === 'Skill' || normalizedType === 'skill') return false
  if (role === 'entry' || role === 'router' || role === 'category' || role === 'skill' || role === 'task') return false
  if (explicitType === '脚本' || normalizedType === 'script' || normalizedType === '脚本') return false

  return (
    node.id.startsWith('ref:') ||
    normalizedType === '参考文档' ||
    normalizedType === 'document' ||
    normalizedType === '文档' ||
    normalizedType === 'step' ||
    normalizedType === '步骤文件' ||
    rawLabel.startsWith('文档:') ||
    rawLabel.startsWith('步骤文件:') ||
    label.includes('.md') ||
    lowerPath.endsWith('.md') ||
    Boolean(data?.documentPath)
  )
}

function isCallEdge(edge: BlueprintEdge): boolean {
  if (edge.collapsedVia?.length) return false
  return (isSkillNode(edge.source) && isScriptNodeId(edge.target)) || (isTaskNode(edge.source) && isScriptNodeId(edge.target))
}

function hashId(value: string): string {
  let hash = 0
  for (let index = 0; index < value.length; index += 1) {
    hash = (hash * 31 + value.charCodeAt(index)) | 0
  }
  return Math.abs(hash).toString(36)
}

function safeHandleId(prefix: string, value: string): string {
  return `${prefix}-${hashId(value || prefix)}`
}

function toGroupItem(item: SkillGraphNode, groupKind: BlueprintGroupKind): BlueprintGroupItem {
  const prefix = groupKind === 'scriptGroup' ? 'script-item' : 'document-item'
  const stableSource = item.id || item.path || item.source_path || item.label
  return {
    ...item,
    filePath: item.path || item.source_path || '',
    handleId: safeHandleId(prefix, stableSource)
  }
}

function getGroupMoreHandleId(groupKind: BlueprintGroupKind): string {
  return groupKind === 'scriptGroup' ? 'script-more' : 'document-more'
}

function getVisibleGroupRows(node: Pick<BlueprintNode, 'groupKind' | 'groupItems'>): BlueprintGroupItem[] {
  const items = node.groupItems || []
  if (!node.groupKind || items.length <= BLUEPRINT_GROUP_MAX_VISIBLE_ROWS) return items
  const visibleItems = items.slice(0, BLUEPRINT_GROUP_VISIBLE_ITEM_LIMIT)
  const moreCount = items.length - visibleItems.length
  const moreItem: BlueprintGroupItem = {
    id: `${node.groupKind}:more:${hashId(items.map((item) => item.id).join('|'))}`,
    label: `+ ${moreCount} more`,
    node_type: node.groupKind === 'scriptGroup' ? '脚本汇总' : '文档汇总',
    path: '',
    description: `还有 ${moreCount} 个${node.groupKind === 'scriptGroup' ? '脚本' : '文档'}已合并到此端口`,
    source_path: '',
    modified_at: null,
    scan_status: 'grouped',
    template_missing: [],
    issues: [],
    summary: '',
    inputs: [],
    outputs: [],
    dependencies: [],
    scenarios: [],
    scripts: [],
    references: [],
    full_text: '',
    filePath: '',
    handleId: getGroupMoreHandleId(node.groupKind)
  }
  return [...visibleItems, moreItem]
}

function getGroupHandleIdForItem(groupNode: BlueprintNode, originalNodeId: string): string | undefined {
  if (!groupNode.groupKind) return undefined
  const items = groupNode.groupItems || []
  const itemIndex = items.findIndex((item) => item.id === originalNodeId)
  if (itemIndex < 0) return undefined
  if (items.length > BLUEPRINT_GROUP_MAX_VISIBLE_ROWS && itemIndex >= BLUEPRINT_GROUP_VISIBLE_ITEM_LIMIT) {
    return getGroupMoreHandleId(groupNode.groupKind)
  }
  return items[itemIndex].handleId
}

function mergeCollapsedVia(current: string[] | undefined, next: string[] | undefined): string[] | undefined {
  const merged = [...(current || []), ...(next || [])]
  if (merged.length === 0) return undefined
  return Array.from(new Set(merged))
}

function createGroupNode(
  id: string,
  label: string,
  groupKind: BlueprintGroupKind,
  items: SkillGraphNode[],
  extra: Partial<BlueprintNode> = {}
): BlueprintNode {
  const title = groupKind === 'scriptGroup' ? '脚本包' : '文档包'
  const groupItems = items.map((item) => toGroupItem(item, groupKind))
  return {
    id,
    label,
    node_type: title,
    path: '',
    description: `${title}：${items.length} 个${groupKind === 'scriptGroup' ? '脚本' : '文档'}`,
    source_path: '',
    scan_status: 'grouped',
    template_missing: [],
    issues: [],
    summary: '',
    inputs: [],
    outputs: [],
    dependencies: [],
    scenarios: [],
    scripts: [],
    references: [],
    full_text: '',
    groupKind,
    groupItems,
    originalNodeIds: items.map((item) => item.id),
    ...extra
  }
}

function createVirtualBlueprintNode(
  id: string,
  label: string,
  nodeType: string,
  description: string,
  extra: Partial<BlueprintNode> = {}
): BlueprintNode {
  return {
    id,
    label,
    node_type: nodeType,
    path: '',
    description,
    source_path: '',
    modified_at: null,
    scan_status: '正常',
    template_missing: [],
    issues: [],
    summary: description,
    inputs: [],
    outputs: [],
    dependencies: [],
    scenarios: [],
    scripts: [],
    references: [],
    full_text: '',
    ...extra
  }
}

function getSkillNameFromNodeId(id: string): string {
  return id.startsWith('skill:') ? id.slice('skill:'.length) : id
}

function classifySkillNode(node: BlueprintNode): BlueprintRouteCategory {
  const skillName = getSkillNameFromNodeId(node.id)
  const explicitCategory = BLUEPRINT_ROUTE_CATEGORIES.find((category) => category.skills.includes(skillName))
  if (explicitCategory) return explicitCategory

  const haystack = [
    skillName,
    node.label,
    node.description,
    node.summary,
    ...(node.inputs || []),
    ...(node.outputs || []),
    ...(node.dependencies || []),
    ...(node.scenarios || [])
  ]
    .join(' ')
    .toLowerCase()

  const inferredCategory = BLUEPRINT_ROUTE_CATEGORIES.find((category) => {
    if (category.id === 'other') return false
    return category.keywords.some((keyword) => haystack.includes(keyword.toLowerCase()))
  })
  return inferredCategory || BLUEPRINT_ROUTE_CATEGORIES[BLUEPRINT_ROUTE_CATEGORIES.length - 1]
}

function sortBlueprintSkills(left: BlueprintNode, right: BlueprintNode): number {
  const leftCategory = BLUEPRINT_CATEGORY_ORDER.get(left.moduleId || 'other') ?? 999
  const rightCategory = BLUEPRINT_CATEGORY_ORDER.get(right.moduleId || 'other') ?? 999
  if (leftCategory !== rightCategory) return leftCategory - rightCategory
  const leftSkillOrder = BLUEPRINT_SKILL_ORDER.get(getSkillNameFromNodeId(left.id)) ?? 999
  const rightSkillOrder = BLUEPRINT_SKILL_ORDER.get(getSkillNameFromNodeId(right.id)) ?? 999
  if (leftSkillOrder !== rightSkillOrder) return leftSkillOrder - rightSkillOrder
  return left.label.localeCompare(right.label, 'zh-CN')
}

function createTaskSummaryNode(skill: BlueprintNode, tasks: BlueprintNode[]): BlueprintNode | undefined {
  if (tasks.length === 0) return undefined
  const visibleTasks = tasks.slice(0, 4)
  const moreCount = Math.max(tasks.length - visibleTasks.length, 0)
  const label = `任务样例：${tasks.length} 个`
  const description = [
    ...visibleTasks.map((task) => task.label),
    ...(moreCount > 0 ? [`+ ${moreCount} 个任务`] : [])
  ].join('\n')
  return createVirtualBlueprintNode(
    `summary:task:${getSkillNameFromNodeId(skill.id)}`,
    label,
    '任务入口',
    description,
    {
      role: 'task',
      moduleId: skill.moduleId,
      moduleLabel: skill.moduleLabel,
      taskCount: tasks.length,
      originalNodeIds: tasks.map((task) => task.id),
      full_text: tasks.map((task) => `${task.label}\n${task.description || ''}`).join('\n\n')
    }
  )
}

function buildMindmapDisplayGraph(
  nodes: BlueprintNode[],
  edges: BlueprintEdge[],
  scriptMode: BlueprintDisplayMode,
  documentMode: BlueprintDisplayMode
): { nodes: BlueprintNode[]; edges: BlueprintEdge[]; warnings: string[] } {
  const warnings: string[] = []
  const skillNodes = nodes
    .filter((node) => isSkillNode(node.id))
    .map((node) => {
      const category = classifySkillNode(node)
      return {
        ...node,
        role: 'skill' as const,
        moduleId: category.id,
        moduleLabel: category.label,
        routeHint: category.subtitle,
        assetCounts: {
          scripts: node.scripts?.length || 0,
          documents: node.references?.length || 0
        }
      }
    })
    .sort(sortBlueprintSkills)

  const skillIds = new Set(skillNodes.map((node) => node.id))
  const registryNode = skillNodes.find((node) => node.id === 'skill:skill-registry')
  const categoryById = new Map(BLUEPRINT_ROUTE_CATEGORIES.map((category) => [category.id, category]))
  const skillsByCategory = new Map<BlueprintModuleId, BlueprintNode[]>()
  skillNodes.forEach((node) => {
    const categoryId = node.moduleId || 'other'
    const list = skillsByCategory.get(categoryId) || []
    list.push(node)
    skillsByCategory.set(categoryId, list)
  })

  const activeCategories = BLUEPRINT_ROUTE_CATEGORIES.filter((category) => (skillsByCategory.get(category.id) || []).length > 0)
  const taskNodes = nodes.filter((node) => isTaskNode(node.id))
  const tasksBySkill = new Map<string, BlueprintNode[]>()
  edges.forEach((edge) => {
    if (!isTaskNode(edge.source) || !skillIds.has(edge.target)) return
    const taskNode = taskNodes.find((node) => node.id === edge.source)
    if (!taskNode) return
    const list = tasksBySkill.get(edge.target) || []
    list.push({ ...taskNode, role: 'task' })
    tasksBySkill.set(edge.target, list)
  })

  const displayNodes: BlueprintNode[] = [
    createVirtualBlueprintNode(
      'mindmap:entry',
      '用户下发任务',
      '任务入口',
      '所有 3.0 用户任务从这里进入 Skill 路由。',
      {
        role: 'entry',
        outputs: ['任务描述', '上下文', '用户目标']
      }
    )
  ]

  const displayEdges: BlueprintEdge[] = []
  const addDisplayEdge = (
    id: string,
    source: string,
    target: string,
    relation: string,
    edgeKind: BlueprintEdge['edgeKind'] = 'normal'
  ) => {
    if (source === target) return
    displayEdges.push({ id, source, target, relation, edgeKind })
  }

  const routerNode = registryNode
    ? {
        ...registryNode,
        role: 'router' as const,
        moduleId: 'governance' as const,
        moduleLabel: 'Skill 治理',
        routeHint: '所有任务第一跳，先判断类型再读取目标 Skill。'
      }
    : createVirtualBlueprintNode(
        'skill:skill-registry',
        'skill-registry',
        'Skill',
        '所有任务第一跳，先判断类型再读取目标 Skill。',
        {
          role: 'router',
          moduleId: 'governance',
          moduleLabel: 'Skill 治理',
          routeHint: '未在图中发现真实 skill-registry 节点。'
        }
      )
  displayNodes.push(routerNode)
  addDisplayEdge('mindmap:entry->registry', 'mindmap:entry', routerNode.id, '第一跳')

  activeCategories.forEach((category) => {
    const categorySkills = skillsByCategory.get(category.id) || []
    const scriptCount = categorySkills.reduce((count, skill) => count + (skill.assetCounts?.scripts || 0), 0)
    const documentCount = categorySkills.reduce((count, skill) => count + (skill.assetCounts?.documents || 0), 0)
    displayNodes.push(
      createVirtualBlueprintNode(
        `category:${category.id}`,
        category.label,
        '路由模块',
        category.subtitle,
        {
          role: 'category',
          moduleId: category.id,
          moduleLabel: category.label,
          routeHint: category.subtitle,
          taskCount: categorySkills.reduce((count, skill) => count + (tasksBySkill.get(skill.id)?.length || 0), 0),
          assetCounts: {
            scripts: scriptCount,
            documents: documentCount
          },
          originalNodeIds: categorySkills.map((skill) => skill.id),
          summary: `${category.label}：${categorySkills.length} 个 Skill，${scriptCount} 个脚本，${documentCount} 个文档。`
        }
      )
    )
    addDisplayEdge(`registry->category:${category.id}`, routerNode.id, `category:${category.id}`, '路由')
  })

  const showTaskSummaryNodes = scriptMode !== 'hidden' || documentMode !== 'hidden'
  skillNodes.forEach((skill) => {
    const skillTaskCount = tasksBySkill.get(skill.id)?.length || 0
    const enrichedSkill = {
      ...skill,
      taskCount: skillTaskCount
    }
    if (skill.id !== routerNode.id) {
      displayNodes.push(enrichedSkill)
      addDisplayEdge(`category:${skill.moduleId}->${skill.id}`, `category:${skill.moduleId}`, skill.id, '命中')
    }

    const taskSummary = showTaskSummaryNodes ? createTaskSummaryNode(enrichedSkill, tasksBySkill.get(skill.id) || []) : undefined
    if (taskSummary) {
      displayNodes.push(taskSummary)
      addDisplayEdge(`${skill.id}->${taskSummary.id}`, skill.id, taskSummary.id, '登记', 'documentGroup')
    }
  })

  const retainedAssetEdges = edges.filter((edge) => {
    if (!skillIds.has(edge.source)) return false
    if (scriptMode === 'hidden' && isScriptNodeId(edge.target)) return false
    if (documentMode === 'hidden' && edge.target.startsWith('ref:')) return false
    return isScriptNodeId(edge.target) || edge.target.startsWith('ref:')
  })
  const retainedAssetNodeIds = new Set(retainedAssetEdges.flatMap((edge) => [edge.source, edge.target]))
  const retainedAssets = nodes.filter((node) => retainedAssetNodeIds.has(node.id) && !skillIds.has(node.id))
  displayNodes.push(...retainedAssets.map((node) => ({ ...node, role: 'asset' as const })))
  displayEdges.push(...retainedAssetEdges)

  if (!activeCategories.some((category) => category.id === 'other') && (skillsByCategory.get('other') || []).length > 0) {
    warnings.push('发现未匹配分类的 Skill，已放入“待归类 Skill”。')
  }

  const withAssetPresentation =
    scriptMode === 'grouped'
      ? groupScriptNodes(displayNodes, displayEdges)
      : scriptMode === 'hidden'
        ? { nodes: displayNodes.filter((node) => !isScriptNode(node)), edges: displayEdges.filter((edge) => !isScriptNodeId(edge.source) && !isScriptNodeId(edge.target)), groupCount: 0, hiddenIds: new Set<string>() }
        : { nodes: displayNodes, edges: displayEdges, groupCount: 0, hiddenIds: new Set<string>() }

  const afterScriptNodes = withAssetPresentation.nodes
  const afterScriptEdges = withAssetPresentation.edges
  const withDocumentPresentation =
    documentMode === 'grouped'
      ? groupDocumentNodes(afterScriptNodes, afterScriptEdges)
      : documentMode === 'hidden'
        ? { nodes: afterScriptNodes.filter((node) => !isDocumentNode(node)), edges: afterScriptEdges.filter((edge) => !edge.source.startsWith('ref:') && !edge.target.startsWith('ref:')), groupCount: 0, hiddenIds: new Set<string>() }
        : { nodes: afterScriptNodes, edges: afterScriptEdges, groupCount: 0, hiddenIds: new Set<string>() }

  return {
    nodes: withDocumentPresentation.nodes,
    edges: withDocumentPresentation.edges,
    warnings
  }
}

function getVisibleEdgesWithHiddenBridges(
  nodes: BlueprintNode[],
  edges: BlueprintEdge[],
  hiddenNodeIds: Set<string>,
  bridgeKind: 'collapsedScript' | 'collapsedDocument',
  bridgeRelation: BlueprintEdge['relation'] = '依赖'
): BlueprintEdge[] {
  const visibleIds = new Set(nodes.filter((node) => !hiddenNodeIds.has(node.id)).map((node) => node.id))
  const outgoing = new Map<string, BlueprintEdge[]>()
  const visibleEdges: BlueprintEdge[] = []
  const directPairs = new Set<string>()
  const bridgeEdgesByPair = new Map<string, BlueprintEdge>()

  edges.forEach((edge) => {
    const list = outgoing.get(edge.source) || []
    list.push(edge)
    outgoing.set(edge.source, list)
  })

  function addBridgeEdge(edge: BlueprintEdge) {
    if (edge.source === edge.target) return
    if (!visibleIds.has(edge.source) || !visibleIds.has(edge.target)) return
    const pairKey = `${edge.source}->${edge.target}`
    if (directPairs.has(pairKey)) return
    const existing = bridgeEdgesByPair.get(pairKey)
    if (existing) {
      bridgeEdgesByPair.set(pairKey, {
        ...existing,
        collapsedVia: mergeCollapsedVia(existing.collapsedVia, edge.collapsedVia)
      })
      return
    }
    bridgeEdgesByPair.set(pairKey, edge)
  }

  edges.forEach((edge) => {
    if (visibleIds.has(edge.source) && visibleIds.has(edge.target)) {
      visibleEdges.push(edge)
      directPairs.add(`${edge.source}->${edge.target}`)
    }
  })

  function walkHiddenChain(sourceId: string, currentHiddenId: string, collapsedVia: string[], visitedHiddenIds: Set<string>) {
    const nextEdges = outgoing.get(currentHiddenId) || []
    nextEdges.forEach((edge) => {
      const nextId = edge.target
      if (nextId === sourceId) return
      if (hiddenNodeIds.has(nextId)) {
        if (visitedHiddenIds.has(nextId)) return
        const nextVisited = new Set(visitedHiddenIds)
        nextVisited.add(nextId)
        walkHiddenChain(sourceId, nextId, [...collapsedVia, nextId], nextVisited)
        return
      }
      if (visibleIds.has(nextId)) {
        const via = Array.from(new Set(collapsedVia))
        addBridgeEdge({
          id: `${bridgeKind}:${sourceId}:${nextId}:${hashId(via.join('|'))}`,
          source: sourceId,
          target: nextId,
          relation: bridgeRelation,
          collapsedVia: via,
          edgeKind: bridgeKind
        })
      }
    })
  }

  visibleIds.forEach((sourceId) => {
    const startEdges = outgoing.get(sourceId) || []
    startEdges.forEach((edge) => {
      if (!hiddenNodeIds.has(edge.target)) return
      walkHiddenChain(sourceId, edge.target, [edge.target], new Set([edge.target]))
    })
  })

  return [...visibleEdges, ...bridgeEdgesByPair.values()]
}

function applyHiddenNodesWithBridges(
  nodes: BlueprintNode[],
  edges: BlueprintEdge[],
  shouldHideNode: (node: BlueprintNode) => boolean,
  bridgeKind: 'collapsedScript' | 'collapsedDocument'
) {
  const hiddenIds = new Set(nodes.filter(shouldHideNode).map((node) => node.id))
  return {
    nodes: nodes.filter((node) => !hiddenIds.has(node.id)),
    edges: getVisibleEdgesWithHiddenBridges(nodes, edges, hiddenIds, bridgeKind),
    hiddenIds
  }
}

function groupScriptNodes(nodes: BlueprintNode[], edges: BlueprintEdge[]) {
  const scriptIds = new Set(nodes.filter(isScriptNode).map((node) => node.id))
  if (scriptIds.size === 0) return { nodes, edges, groupCount: 0 }

  const nodeById = new Map(nodes.map((node) => [node.id, node]))
  const parent = new Map<string, string>()
  scriptIds.forEach((id) => parent.set(id, id))

  function find(id: string): string {
    const current = parent.get(id) || id
    if (current === id) return current
    const root = find(current)
    parent.set(id, root)
    return root
  }

  function union(left: string, right: string) {
    const leftRoot = find(left)
    const rightRoot = find(right)
    if (leftRoot !== rightRoot) parent.set(rightRoot, leftRoot)
  }

  edges.forEach((edge) => {
    if (scriptIds.has(edge.source) && scriptIds.has(edge.target)) union(edge.source, edge.target)
  })

  const scriptsByVisibleParent = new Map<string, string[]>()
  edges.forEach((edge) => {
    if (!scriptIds.has(edge.source) && scriptIds.has(edge.target)) {
      const list = scriptsByVisibleParent.get(edge.source) || []
      list.push(edge.target)
      scriptsByVisibleParent.set(edge.source, list)
    }
  })
  scriptsByVisibleParent.forEach((ids) => {
    ids.slice(1).forEach((id) => union(ids[0], id))
  })

  const componentIds = new Map<string, string[]>()
  scriptIds.forEach((id) => {
    const root = find(id)
    const list = componentIds.get(root) || []
    list.push(id)
    componentIds.set(root, list)
  })

  const keptEdges: BlueprintEdge[] = []
  const groupByScriptId = new Map<string, BlueprintNode>()
  const groupNodes: BlueprintNode[] = []

  componentIds.forEach((ids, root) => {
    const scriptItems = ids.map((id) => nodeById.get(id)).filter(Boolean) as BlueprintNode[]
    const incomingSources = new Set<string>()
    const outgoingTargets = new Set<string>()
    edges.forEach((edge) => {
      const sourceInGroup = ids.includes(edge.source)
      const targetInGroup = ids.includes(edge.target)
      if (!sourceInGroup && targetInGroup) incomingSources.add(edge.source)
      if (sourceInGroup && !targetInGroup) outgoingTargets.add(edge.target)
    })
    const groupNode = createGroupNode(`group:script:${hashId(root)}`, `脚本包：${scriptItems.length} 个脚本`, 'scriptGroup', scriptItems, {
      incomingSources: Array.from(incomingSources),
      outgoingTargets: Array.from(outgoingTargets)
    })
    groupNodes.push(groupNode)
    ids.forEach((id) => groupByScriptId.set(id, groupNode))
  })

  const edgeMap = new Map<string, BlueprintEdge>()
  function addGroupedEdge(edge: BlueprintEdge) {
    if (edge.source === edge.target) return
    const key = `${edge.source}:${edge.sourceHandle || ''}->${edge.target}:${edge.targetHandle || ''}:${edge.relation}`
    if (edgeMap.has(key)) return
    edgeMap.set(key, edge)
  }

  edges.forEach((edge) => {
    const sourceGroup = groupByScriptId.get(edge.source)
    const targetGroup = groupByScriptId.get(edge.target)
    if (!sourceGroup && !targetGroup) {
      keptEdges.push(edge)
      return
    }
    const source = sourceGroup?.id || edge.source
    const target = targetGroup?.id || edge.target
    if (source === target) return
    addGroupedEdge({
      id: `scriptGroup:${source}:${target}:${hashId(edge.id)}`,
      source,
      target,
      relation: '调用',
      edgeKind: 'scriptGroup',
      sourceHandle: sourceGroup ? getGroupHandleIdForItem(sourceGroup, edge.source) : undefined,
      targetHandle: targetGroup ? getGroupHandleIdForItem(targetGroup, edge.target) : undefined
    })
  })

  return {
    nodes: [...nodes.filter((node) => !scriptIds.has(node.id)), ...groupNodes],
    edges: [...keptEdges, ...edgeMap.values()],
    groupCount: groupNodes.length
  }
}

function groupDocumentNodes(nodes: BlueprintNode[], edges: BlueprintEdge[]) {
  const documentIds = new Set(nodes.filter(isDocumentNode).map((node) => node.id))
  if (documentIds.size === 0) return { nodes, edges, groupCount: 0 }

  const nodeById = new Map(nodes.map((node) => [node.id, node]))
  const docsByParent = new Map<string, BlueprintNode[]>()
  const outgoingByParent = new Map<string, Map<string, Set<string>>>()
  const keptEdges: BlueprintEdge[] = []

  edges.forEach((edge) => {
    const sourceIsDocument = documentIds.has(edge.source)
    const targetIsDocument = documentIds.has(edge.target)
    if (!sourceIsDocument && !targetIsDocument) {
      keptEdges.push(edge)
      return
    }
    if (!sourceIsDocument && targetIsDocument) {
      const list = docsByParent.get(edge.source) || []
      const targetNode = nodeById.get(edge.target)
      if (targetNode) list.push(targetNode)
      docsByParent.set(edge.source, list)
    }
  })

  edges.forEach((edge) => {
    if (!documentIds.has(edge.source) || documentIds.has(edge.target)) return
    docsByParent.forEach((documents, parentNodeId) => {
      if (!documents.some((document) => document.id === edge.source)) return
      const targetsByDocument = outgoingByParent.get(parentNodeId) || new Map<string, Set<string>>()
      const targets = targetsByDocument.get(edge.source) || new Set<string>()
      targets.add(edge.target)
      targetsByDocument.set(edge.source, targets)
      outgoingByParent.set(parentNodeId, targetsByDocument)
    })
  })

  const groupNodes: BlueprintNode[] = []
  const groupEdges: BlueprintEdge[] = [...keptEdges]
  docsByParent.forEach((documents, parentNodeId) => {
    const uniqueDocuments = Array.from(new Map(documents.map((document) => [document.id, document])).values())
    if (uniqueDocuments.length === 0) return
    const groupNode = createGroupNode(
      `group:document:${hashId(parentNodeId)}`,
      `文档包：${uniqueDocuments.length} 个文档`,
      'documentGroup',
      uniqueDocuments,
      {
        parentNodeId,
        incomingSources: [parentNodeId],
        outgoingTargets: Array.from(new Set(Array.from(outgoingByParent.get(parentNodeId)?.values() || []).flatMap((targets) => Array.from(targets))))
      }
    )
    groupNodes.push(groupNode)
    const documentInputHandles = new Set<string>()
    uniqueDocuments.forEach((document) => {
      const targetHandle = getGroupHandleIdForItem(groupNode, document.id)
      if (!targetHandle || documentInputHandles.has(targetHandle)) return
      documentInputHandles.add(targetHandle)
      groupEdges.push({
        id: `documentGroup:${parentNodeId}:${groupNode.id}:${targetHandle}`,
        source: parentNodeId,
        target: groupNode.id,
        relation: '读取',
        edgeKind: 'documentGroup',
        targetHandle
      })
    })
    ;(outgoingByParent.get(parentNodeId) || new Map<string, Set<string>>()).forEach((targets, documentId) => {
      targets.forEach((target) => {
        groupEdges.push({
          id: `documentGroup-out:${groupNode.id}:${target}:${hashId(documentId)}`,
          source: groupNode.id,
          target,
          relation: '读取',
          edgeKind: 'documentGroup',
          sourceHandle: getGroupHandleIdForItem(groupNode, documentId)
        })
      })
    })
  })

  return {
    nodes: [...nodes.filter((node) => !documentIds.has(node.id)), ...groupNodes],
    edges: groupEdges,
    groupCount: groupNodes.length
  }
}

function buildDisplayGraph(graph: SkillGraph, scriptMode: BlueprintDisplayMode, documentMode: BlueprintDisplayMode): DisplayBlueprintGraph {
  const sourceNodes = getGraphNodes(graph).map((node) => ({ ...node })) as BlueprintNode[]
  const sourceEdges = getGraphEdges(graph).map((edge) => ({ ...edge, edgeKind: 'normal' as const })) as BlueprintEdge[]
  const routedGraph = buildMindmapDisplayGraph(sourceNodes, sourceEdges, scriptMode, documentMode)
  const nodes = routedGraph.nodes
  const edges = routedGraph.edges
  const hiddenScriptIds = scriptMode === 'hidden' ? new Set(sourceNodes.filter(isScriptNode).map((node) => node.id)) : new Set<string>()
  const hiddenDocumentIds = documentMode === 'hidden' ? new Set(sourceNodes.filter(isDocumentNode).map((node) => node.id)) : new Set<string>()
  const scriptGroupCount = nodes.filter((node) => node.groupKind === 'scriptGroup').length
  const documentGroupCount = nodes.filter((node) => node.groupKind === 'documentGroup').length

  return {
    nodes,
    edges,
    hiddenScriptIds,
    hiddenDocumentIds,
    scriptGroupCount,
    documentGroupCount,
    bridgeEdgeCount: edges.filter((edge) => edge.edgeKind === 'collapsedScript' || edge.edgeKind === 'collapsedDocument').length,
    warnings: routedGraph.warnings
  }
}

function nodeMatchesSearch(node: BlueprintNode, query: string) {
  const normalized = query.trim().toLowerCase()
  if (!normalized) return true
  const haystack = [
    node.id,
    node.label,
    node.node_type,
    node.path,
    node.source_path,
    node.description,
    node.summary,
    ...(node.inputs || []),
    ...(node.outputs || []),
    ...(node.dependencies || []),
    ...(node.scenarios || []),
    ...(node.template_missing || []),
    ...(node.issues || []),
    ...(node.scripts || []),
    ...(node.references || []),
    ...(node.groupItems?.map((item) => `${item.label} ${item.path} ${item.source_path} ${item.description} ${item.summary}`) || [])
  ]
    .join(" ")
    .toLowerCase()
  return haystack.includes(normalized)
}

function applyBlueprintSearch(graph: DisplayBlueprintGraph, query: string): DisplayBlueprintGraph {
  if (!query.trim()) return graph
  const matchedIds = new Set(graph.nodes.filter((node) => nodeMatchesSearch(node, query)).map((node) => node.id))
  graph.edges.forEach((edge) => {
    if (matchedIds.has(edge.source) || matchedIds.has(edge.target)) {
      matchedIds.add(edge.source)
      matchedIds.add(edge.target)
    }
  })
  const nodes = graph.nodes.filter((node) => matchedIds.has(node.id))
  const visibleIds = new Set(nodes.map((node) => node.id))
  return {
    ...graph,
    nodes,
    edges: graph.edges.filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target))
  }
}

function downloadTextFile(filename: string, content: string, mimeType = "text/plain;charset=utf-8") {
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function buildValidationReport(graph: SkillGraph): string {
  const nodes = getGraphNodes(graph)
  const edges = getGraphEdges(graph)
  const validationIssues = getValidationIssues(graph)
  const lines = [
    "# Skill 蓝图依赖校验报告",
    "",
    `生成时间：${new Date(graph.generated_at).toLocaleString("zh-CN")}`,
    `版本：${graph.graph_version}`,
    `节点：${nodes.length}`,
    `连线：${edges.length}`,
    `问题：${validationIssues.length}`,
    ""
  ]
  if (validationIssues.length === 0) {
    lines.push("未发现断链、重复引用、无效路径、孤儿 Skill 或缺少模板字段。")
    return lines.join("\n")
  }
  validationIssues.forEach((issue) => {
    lines.push(`- ${issue.severity} / ${issue.kind} / ${issue.node_id || "-"}：${issue.message}`)
    if (issue.path) lines.push(`  路径：${issue.path}`)
  })
  return lines.join("\n")
}

function serializeDisplayGraph(graph?: DisplayBlueprintGraph) {
  if (!graph) return undefined
  return {
    ...graph,
    hiddenScriptIds: Array.from(graph.hiddenScriptIds),
    hiddenDocumentIds: Array.from(graph.hiddenDocumentIds)
  }
}

function getReactFlowSnapshotSvg() {
  const viewport = document.querySelector(".flow-wrap .react-flow__viewport")
  const flow = document.querySelector(".flow-wrap .react-flow")
  if (!viewport || !flow) return undefined
  const bounds = flow.getBoundingClientRect()
  const width = Math.max(1600, Math.ceil(bounds.width))
  const height = Math.max(1000, Math.ceil(bounds.height))
  const content = new XMLSerializer().serializeToString(viewport)
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><foreignObject width="100%" height="100%">${content}</foreignObject></svg>`
}

function exportReactFlowSvg() {
  const svg = getReactFlowSnapshotSvg()
  if (!svg) return false
  downloadTextFile(`skill-blueprint-${Date.now()}.svg`, svg, "image/svg+xml;charset=utf-8")
  return true
}

async function exportReactFlowPng() {
  const svg = getReactFlowSnapshotSvg()
  if (!svg) return false
  const image = new Image()
  const svgBlob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" })
  const url = URL.createObjectURL(svgBlob)
  try {
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve()
      image.onerror = () => reject(new Error("蓝图快照渲染失败"))
      image.src = url
    })
    const canvas = document.createElement("canvas")
    canvas.width = image.naturalWidth || 1600
    canvas.height = image.naturalHeight || 1000
    const context = canvas.getContext("2d")
    if (!context) return false
    context.fillStyle = "#161a21"
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0)
    await new Promise<void>((resolve, reject) => {
      canvas.toBlob((blob) => {
        if (!blob) {
          reject(new Error("PNG 导出失败"))
          return
        }
        const pngUrl = URL.createObjectURL(blob)
        const link = document.createElement("a")
        link.href = pngUrl
        link.download = `skill-blueprint-${Date.now()}.png`
        document.body.appendChild(link)
        link.click()
        link.remove()
        URL.revokeObjectURL(pngUrl)
        resolve()
      }, "image/png")
    })
    return true
  } finally {
    URL.revokeObjectURL(url)
  }
}

function getLayoutOptions(scriptMode: BlueprintDisplayMode, documentMode: BlueprintDisplayMode) {
  if (scriptMode === 'expanded' || documentMode === 'expanded') return BLUEPRINT_LAYOUT_OPTIONS_EXPANDED
  if (scriptMode === 'hidden' && documentMode === 'hidden') return BLUEPRINT_LAYOUT_OPTIONS_HIDDEN
  return BLUEPRINT_LAYOUT_OPTIONS_GROUPED
}

function buildBlueprintEdges(edges: BlueprintEdge[]): Edge[] {
  return edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    sourceHandle: edge.sourceHandle,
    targetHandle: edge.targetHandle,
    label: edge.edgeKind === 'collapsedScript' ? '折叠脚本' : edge.edgeKind === 'collapsedDocument' ? '折叠文档' : undefined,
    animated: isCallEdge(edge),
    type: 'smoothstep',
    markerEnd: {
      type: MarkerType.ArrowClosed
    },
    className: `flow-edge-${getBlueprintEdgeClass(edge)}`,
    data: {
      relation: edge.relation,
      edgeKind: edge.edgeKind || 'normal',
      collapsedVia: edge.collapsedVia || []
    },
    labelBgPadding: edge.collapsedVia?.length ? [8, 4] : undefined,
    labelBgBorderRadius: edge.collapsedVia?.length ? 6 : undefined,
    style: {
      strokeWidth: edge.collapsedVia?.length ? 3 : isCallEdge(edge) ? 3.6 : 2.4
    }
  }))
}

function getBlueprintNodeSize(node: BlueprintNode) {
  if (!node.groupKind) {
    if (node.role === 'entry') return { width: BLUEPRINT_MINDMAP_ENTRY_WIDTH, height: BLUEPRINT_MINDMAP_ENTRY_HEIGHT }
    if (node.role === 'router') return { width: BLUEPRINT_MINDMAP_ROUTER_WIDTH, height: BLUEPRINT_MINDMAP_ROUTER_HEIGHT }
    if (node.role === 'category') return { width: BLUEPRINT_MINDMAP_CATEGORY_WIDTH, height: BLUEPRINT_MINDMAP_CATEGORY_HEIGHT }
    if (node.role === 'skill') return { width: BLUEPRINT_MINDMAP_SKILL_WIDTH, height: BLUEPRINT_MINDMAP_SKILL_HEIGHT }
    if (node.role === 'task') return { width: BLUEPRINT_MINDMAP_ASSET_WIDTH, height: 100 }
    if (node.role === 'asset') return { width: BLUEPRINT_NODE_WIDTH, height: BLUEPRINT_NODE_HEIGHT }
    return { width: BLUEPRINT_NODE_WIDTH, height: BLUEPRINT_NODE_HEIGHT }
  }
  const rowCount = Math.max(getVisibleGroupRows(node).length, 1)
  return {
    width: BLUEPRINT_GROUP_NODE_WIDTH,
    height: BLUEPRINT_GROUP_HEADER_HEIGHT + rowCount * BLUEPRINT_GROUP_ROW_HEIGHT + 18
  }
}

function formatBlueprintTime(value?: string | null) {
  if (!value) return "时间未知"
  return new Date(value).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false
  })
}

function compactBlueprintLine(value?: string | null, maxLength = 34) {
  const normalized = (value || '').replace(/\s+/g, ' ').trim()
  if (!normalized) return ''
  return normalized.length > maxLength ? `${normalized.slice(0, maxLength - 1)}…` : normalized
}

function getSkillCardTitle(node: BlueprintNode) {
  const heading = node.full_text?.match(/^#\s+(.+)$/m)?.[1]
  return compactBlueprintLine(heading || node.summary || node.description || node.moduleLabel || 'Skill')
}

function buildBlueprintNodeLabel(node: BlueprintNode) {
  if (node.groupKind) {
    const previewItems = getVisibleGroupRows(node).map((item) => item.label)
    const moreCount = Math.max((node.groupItems?.length || 0) - previewItems.length, 0)
    return `${node.groupKind === 'scriptGroup' ? '脚本包' : '文档包'}\n${node.groupItems?.length || 0} 个${node.groupKind === 'scriptGroup' ? '脚本' : '文档'}\n${previewItems.join('\n')}${moreCount > 0 ? `\n+ ${moreCount} more` : ''}`
  }
  if (node.role === 'entry') return `${node.label}\n任务描述 / 上下文 / 目标`
  if (node.role === 'router') return `${node.label}\n所有任务第一跳\n读取任务路由表`
  if (node.role === 'category') {
    return `${node.label}\n${node.routeHint || node.description}\n${node.originalNodeIds?.length || 0} 个 Skill · ${node.taskCount || 0} 个任务`
  }
  if (node.role === 'skill') {
    return `${node.label}\n${getSkillCardTitle(node)}\n${node.moduleLabel || 'Skill'} · 任务 ${node.taskCount || 0} · 脚本 ${node.assetCounts?.scripts || 0} · 文档 ${node.assetCounts?.documents || 0}`
  }
  if (node.role === 'task') {
    return `${node.label}\n${node.description || '暂无任务登记'}`
  }
  const title = `${node.node_type}: ${node.label}`
  const meta = `${formatBlueprintTime(node.modified_at)} · ${node.scan_status || '正常'}`
  return `${title}\n${meta}`
}

function compareByMindmapOrder(left: BlueprintNode, right: BlueprintNode): number {
  const leftCategory = BLUEPRINT_CATEGORY_ORDER.get(left.moduleId || 'other') ?? 999
  const rightCategory = BLUEPRINT_CATEGORY_ORDER.get(right.moduleId || 'other') ?? 999
  if (leftCategory !== rightCategory) return leftCategory - rightCategory
  const leftSkillOrder = BLUEPRINT_SKILL_ORDER.get(getSkillNameFromNodeId(left.id)) ?? 999
  const rightSkillOrder = BLUEPRINT_SKILL_ORDER.get(getSkillNameFromNodeId(right.id)) ?? 999
  if (leftSkillOrder !== rightSkillOrder) return leftSkillOrder - rightSkillOrder
  return left.label.localeCompare(right.label, 'zh-CN')
}

function sortAssetNodes(left: BlueprintNode, right: BlueprintNode): number {
  const rank = (node: BlueprintNode) => {
    if (node.role === 'task') return 0
    if (node.groupKind === 'documentGroup' || isDocumentNode(node)) return 1
    if (node.groupKind === 'scriptGroup' || isScriptNode(node)) return 2
    return 3
  }
  const leftRank = rank(left)
  const rightRank = rank(right)
  if (leftRank !== rightRank) return leftRank - rightRank
  return left.label.localeCompare(right.label, 'zh-CN')
}

function getAssetColumnOffset(node: BlueprintNode) {
  if (node.role === 'task') return 0
  if (node.groupKind === 'documentGroup' || isDocumentNode(node)) return 1
  if (node.groupKind === 'scriptGroup' || isScriptNode(node)) return 2
  return 0
}

function getMindmapCategoryId(node: BlueprintNode): BlueprintModuleId | undefined {
  if (node.role === 'category') {
    const categoryId = node.id.replace('category:', '') as BlueprintModuleId
    return categoryId
  }
  return node.moduleId
}

function getBlueprintEdgeClass(edge: BlueprintEdge): string {
  if (edge.edgeKind === 'collapsedScript') return 'collapsed-script'
  if (edge.edgeKind === 'collapsedDocument') return 'collapsed-document'
  if (edge.edgeKind === 'scriptGroup') return 'script-group'
  if (edge.edgeKind === 'documentGroup') return 'document-group'
  if (edge.relation === '第一跳') return 'entry'
  if (edge.relation === '路由') return 'route'
  if (edge.relation === '命中') return 'match'
  if (edge.relation === '登记') return 'register'
  if (edge.relation === '读取') return 'read'
  if (edge.relation === '调用') return 'call'
  if (edge.relation === '依赖') return 'depend'
  return 'normal'
}

async function layoutBlueprint(
  nodes: BlueprintNode[],
  edges: BlueprintEdge[],
  scriptMode: BlueprintDisplayMode,
  documentMode: BlueprintDisplayMode
): Promise<Node[]> {
  void scriptMode
  void documentMode
  const positions = new Map<string, { x: number; y: number }>()
  const nodeById = new Map(nodes.map((node) => [node.id, node]))
  const entryNode = nodes.find((node) => node.role === 'entry')
  const routerNode = nodes.find((node) => node.role === 'router')
  const categoryNodes = nodes
    .filter((node) => node.role === 'category')
    .sort((left, right) => {
      const leftOrder = BLUEPRINT_CATEGORY_ORDER.get(getMindmapCategoryId(left) || 'other') ?? 999
      const rightOrder = BLUEPRINT_CATEGORY_ORDER.get(getMindmapCategoryId(right) || 'other') ?? 999
      return leftOrder - rightOrder
    })
  const skillNodes = nodes.filter((node) => node.role === 'skill').sort(compareByMindmapOrder)
  const assetsBySkill = new Map<string, BlueprintNode[]>()
  edges.forEach((edge) => {
    const sourceNode = nodeById.get(edge.source)
    const targetNode = nodeById.get(edge.target)
    if (!sourceNode || !targetNode || sourceNode.role !== 'skill') return
    if (targetNode.role === 'task' || targetNode.role === 'asset' || targetNode.groupKind) {
      const list = assetsBySkill.get(sourceNode.id) || []
      list.push(targetNode)
      assetsBySkill.set(sourceNode.id, list)
    }
  })

  const skillsByCategory = new Map<BlueprintModuleId, BlueprintNode[]>()
  skillNodes.forEach((skill) => {
    const categoryId = skill.moduleId || 'other'
    const list = skillsByCategory.get(categoryId) || []
    list.push(skill)
    skillsByCategory.set(categoryId, list)
  })

  const categoryX = BLUEPRINT_MINDMAP_CATEGORY_X
  const skillX = BLUEPRINT_MINDMAP_SKILL_X
  const assetX = BLUEPRINT_MINDMAP_ASSET_X
  let cursorY = BLUEPRINT_MINDMAP_TOP
  categoryNodes.forEach((category) => {
    const categoryId = getMindmapCategoryId(category) || 'other'
    const categorySkills = (skillsByCategory.get(categoryId) || []).sort(compareByMindmapOrder)
    const rowLayouts = categorySkills.map((skill, index) => {
      const assets = Array.from(new Map((assetsBySkill.get(skill.id) || []).map((asset) => [asset.id, asset])).values()).sort(sortAssetNodes)
      const assetHeight = assets.reduce((height, asset, index) => height + getBlueprintNodeSize(asset).height + (index === 0 ? 0 : 18), 0)
      const rowHeight = Math.max(getBlueprintNodeSize(skill).height, assetHeight, 118)
      return { skill, assets, rowHeight, assetHeight, index }
    })
    const laneCount = categoryId !== 'strategy' && categorySkills.length >= 4 && scriptMode === 'hidden' && documentMode === 'hidden' ? 2 : 1
    const rowGap = laneCount > 1 ? 22 : BLUEPRINT_MINDMAP_ROW_GAP
    const laneGap = BLUEPRINT_MINDMAP_SKILL_LANE_GAP
    const rowsByLane = Array.from({ length: laneCount }, (_, lane) => rowLayouts.filter((row) => row.index % laneCount === lane))
    const laneHeights = rowsByLane.map((rows) => rows.reduce((height, row, index) => height + row.rowHeight + (index === 0 ? 0 : rowGap), 0))
    const blockHeight = Math.max(
      getBlueprintNodeSize(category).height,
      ...laneHeights,
      118
    )
    const categorySize = getBlueprintNodeSize(category)
    positions.set(category.id, {
      x: categoryX,
      y: cursorY + blockHeight / 2 - categorySize.height / 2
    })

    rowsByLane.forEach((rows, laneIndex) => {
      let rowY = cursorY + blockHeight / 2 - (laneHeights[laneIndex] || 0) / 2
      const laneSkillX = skillX + laneIndex * laneGap
      const laneAssetX = assetX + laneIndex * laneGap
      rows.forEach((row) => {
        const skillSize = getBlueprintNodeSize(row.skill)
        positions.set(row.skill.id, {
          x: laneSkillX,
          y: rowY + row.rowHeight / 2 - skillSize.height / 2
        })
        let assetY = rowY + row.rowHeight / 2 - row.assetHeight / 2
        row.assets.forEach((asset, index) => {
          const size = getBlueprintNodeSize(asset)
          if (index > 0) assetY += 18
          positions.set(asset.id, {
            x: laneAssetX + getAssetColumnOffset(asset) * BLUEPRINT_MINDMAP_ASSET_STEP_X,
            y: assetY
          })
          assetY += size.height
        })
        rowY += row.rowHeight + rowGap
      })
    })
    cursorY += blockHeight + BLUEPRINT_MINDMAP_ROW_GAP * 1.35
  })

  const totalHeight = Math.max(cursorY - BLUEPRINT_MINDMAP_TOP, 420)
  const centerY = BLUEPRINT_MINDMAP_TOP + totalHeight / 2
  if (entryNode) {
    const size = getBlueprintNodeSize(entryNode)
    positions.set(entryNode.id, { x: BLUEPRINT_MINDMAP_ENTRY_X, y: centerY - size.height / 2 })
  }
  if (routerNode) {
    const size = getBlueprintNodeSize(routerNode)
    positions.set(routerNode.id, { x: BLUEPRINT_MINDMAP_ROUTER_X, y: centerY - size.height / 2 })
  }

  let fallbackY = cursorY + BLUEPRINT_MINDMAP_ROW_GAP
  nodes.forEach((node) => {
    if (positions.has(node.id)) return
    const size = getBlueprintNodeSize(node)
    positions.set(node.id, {
      x: assetX + BLUEPRINT_MINDMAP_SKILL_LANE_GAP,
      y: fallbackY
    })
    fallbackY += size.height + 22
  })

  return nodes.map((node) => {
    const size = getBlueprintNodeSize(node)
    const position = positions.get(node.id) || { x: 0, y: 0 }
    return {
      id: node.id,
      type: node.groupKind,
      position: {
        x: position.x,
        y: position.y
      },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      data: {
        label: buildBlueprintNodeLabel(node),
        rawLabel: node.label,
        description: node.description,
        path: node.path,
        sourcePath: node.source_path,
        modifiedAt: node.modified_at,
        scanStatus: node.scan_status,
        templateMissing: node.template_missing,
        issues: node.issues,
        summary: node.summary,
        inputs: node.inputs,
        outputs: node.outputs,
        dependencies: node.dependencies,
        scenarios: node.scenarios,
        scripts: node.scripts,
        references: node.references,
        fullText: node.full_text,
        nodeType: node.node_type,
        groupKind: node.groupKind,
        groupItems: node.groupItems || [],
        originalNodeIds: node.originalNodeIds || [],
        incomingSources: node.incomingSources || [],
        outgoingTargets: node.outgoingTargets || [],
        parentNodeId: node.parentNodeId,
        role: node.role,
        moduleId: node.moduleId,
        moduleLabel: node.moduleLabel,
        routeHint: node.routeHint,
        taskCount: node.taskCount,
        assetCounts: node.assetCounts,
        width: size.width,
        height: size.height
      },
      className: `flow-${node.node_type} blueprint-role-${node.role || 'node'} blueprint-module-${node.moduleId || 'none'}`,
      style: {
        width: size.width,
        height: size.height
      }
    }
  })
}

function modeLabel(mode: BlueprintDisplayMode): string {
  if (mode === 'expanded') return '展开'
  if (mode === 'hidden') return '隐藏'
  return '合并'
}

function SegmentedModeControl({
  title,
  value,
  onChange
}: {
  title: string
  value: BlueprintDisplayMode
  onChange: (mode: BlueprintDisplayMode) => void
}) {
  return (
    <div className="segmented-control" role="group" aria-label={title}>
      <span>{title}</span>
      <div>
        {BLUEPRINT_DISPLAY_OPTIONS.map((option) => (
          <button
            key={option.mode}
            type="button"
            className={value === option.mode ? 'active' : ''}
            onClick={() => onChange(option.mode)}
          >
            {option.label}
          </button>
        ))}
      </div>
      </div>
  )
}

function BlueprintDetailPanel({
  detail,
  onClose,
  onOpenPath
}: {
  detail: BlueprintNodeDetail
  onClose: () => void
  onOpenPath: (path: string) => void
}) {
  return (
    <div className="blueprint-detail-panel">
      <div className="detail-header">
        <div>
          <strong>{detail.title}</strong>
          <span>{detail.items.length} 个{detail.kind === 'scriptGroup' ? '脚本' : '文档'}</span>
        </div>
        <div className="detail-actions">
          {detail.parentSkill?.path && <button type="button" onClick={() => onOpenPath(detail.parentSkill?.path || '')}>打开所属 Skill</button>}
          <button type="button" onClick={onClose}>关闭</button>
        </div>
      </div>
        <div className="detail-meta">
          {detail.parentSkill && <span>所属 Skill：{detail.parentSkill.label}</span>}
          {detail.parentNodeId && !detail.parentSkill && <span>上游：{detail.parentNodeId}</span>}
          {detail.incomingSources.length > 0 && <span>入口：{joinStringList(detail.incomingSources)}</span>}
          {detail.outgoingTargets.length > 0 && <span>出口：{joinStringList(detail.outgoingTargets)}</span>}
        </div>
      <div className="detail-list">
        {detail.items.map((item) => (
          <div key={item.id} className="detail-item">
            <div>
              <strong>{item.label}</strong>
              <span>{item.path || item.description || item.id}</span>
            </div>
            {item.path && <button type="button" onClick={() => onOpenPath(item.path)}>打开</button>}
          </div>
        ))}
      </div>
    </div>
  )
}

function DetailList({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <div className="node-detail-section">
      <strong>{title}</strong>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  )
}

function BlueprintSelectedNodePanel({
  detail,
  onClose,
  onOpenPath
}: {
  detail: BlueprintSelectedNodeDetail
  onClose: () => void
  onOpenPath: (path: string) => void
}) {
  const { node, issues } = detail
  return (
    <div className="blueprint-detail-panel">
      <div className="detail-header">
        <div>
          <strong>{detail.title}</strong>
          <span>{node.node_type} · {node.scan_status || '正常'} · {formatBlueprintTime(node.modified_at)}</span>
        </div>
        <div className="detail-actions">
          {node.path && <button type="button" onClick={() => onOpenPath(node.path)}>打开文件</button>}
          <button type="button" onClick={onClose}>关闭</button>
        </div>
      </div>
      <div className="detail-meta">
        <span>节点：{node.id}</span>
        <span>来源：{node.source_path || node.path || '未知'}</span>
      </div>
      <div className="node-detail-grid">
        <DetailList title="输入" items={node.inputs || []} />
        <DetailList title="输出" items={node.outputs || []} />
        <DetailList title="依赖" items={node.dependencies || []} />
        <DetailList title="适用场景" items={node.scenarios || []} />
        <DetailList title="引用文件" items={node.references || []} />
        <DetailList title="脚本" items={node.scripts || []} />
        <DetailList title="缺少模板字段" items={node.template_missing || []} />
        <DetailList title="节点问题" items={node.issues || []} />
        {issues.length > 0 && (
          <div className="node-detail-section">
            <strong>依赖校验问题</strong>
            <ul>
              {issues.map((issue) => (
                <li key={issue.id}>{issue.severity} / {issue.kind}：{issue.message}</li>
              ))}
            </ul>
          </div>
        )}
        {node.full_text && (
          <div className="node-detail-section wide">
            <strong>文件内容预览</strong>
            <pre className="detail-code">{node.full_text.slice(0, 2400)}</pre>
          </div>
        )}
      </div>
    </div>
  )
}

function BlueprintGroupFlowNode({ data }: NodeProps<Node<Record<string, unknown>>>) {
  const groupKind = data.groupKind as BlueprintGroupKind
  const items = (data.groupItems || []) as BlueprintGroupItem[]
  const visibleRows = getVisibleGroupRows({ groupKind, groupItems: items })
  const isScriptGroup = groupKind === 'scriptGroup'
  const itemName = isScriptGroup ? '脚本' : '文档'
  const title = isScriptGroup ? '脚本包' : '文档包'

  return (
    <div className={`blueprint-group-node ${isScriptGroup ? 'script-group-node' : 'document-group-node'}`}>
      {visibleRows.map((item, index) => {
        const top = BLUEPRINT_GROUP_HEADER_HEIGHT + index * BLUEPRINT_GROUP_ROW_HEIGHT + BLUEPRINT_GROUP_ROW_HEIGHT / 2
        return (
          <div key={`${item.handleId}:handles`}>
            <Handle
              type="target"
              position={Position.Left}
              id={item.handleId}
              className="blueprint-row-handle blueprint-row-handle-left"
              style={{ top }}
            />
            <Handle
              type="source"
              position={Position.Right}
              id={item.handleId}
              className="blueprint-row-handle blueprint-row-handle-right"
              style={{ top }}
            />
          </div>
        )
      })}
      <div className="blueprint-group-header">
        <strong>{title}</strong>
        <span>{items.length} 个{itemName}</span>
      </div>
      <div className="blueprint-group-list">
        {visibleRows.map((item, index) => {
          const isMore = item.handleId === getGroupMoreHandleId(groupKind)
          return (
            <div key={item.handleId} className={`blueprint-group-row ${isMore ? 'more-row' : ''}`} title={item.filePath || item.label}>
              <span>{item.label}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

const blueprintNodeTypes = {
  scriptGroup: BlueprintGroupFlowNode,
  documentGroup: BlueprintGroupFlowNode
}

function SkillBlueprint() {
  const graph = useRefreshableApi<SkillGraph>('/api/skills/graph')
  const [layoutNodes, setLayoutNodes] = useState<Node[]>([])
  const [layoutEdges, setLayoutEdges] = useState<Edge[]>([])
  const [layoutStatus, setLayoutStatus] = useState('等待数据')
  const [syncStatus, setSyncStatus] = useState('读取缓存')
  const [lastRefreshAt, setLastRefreshAt] = useState('')
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance | null>(null)
  const [scriptDisplayMode, setScriptDisplayMode] = useState<BlueprintDisplayMode>(() => readStoredDisplayMode(BLUEPRINT_SCRIPT_DISPLAY_KEY))
  const [documentDisplayMode, setDocumentDisplayMode] = useState<BlueprintDisplayMode>(() => readStoredDisplayMode(BLUEPRINT_DOCUMENT_DISPLAY_KEY))
  const [selectedDetail, setSelectedDetail] = useState<BlueprintNodeDetail | null>(null)
  const [selectedNodeDetail, setSelectedNodeDetail] = useState<BlueprintSelectedNodeDetail | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [operationMessage, setOperationMessage] = useState('')
  const [advancedToolsOpen, setAdvancedToolsOpen] = useState(false)
  const layoutRequestId = useRef(0)
  const fitViewRequestId = useRef(0)
  const graphRefreshRef = useRef(graph.refresh)

  const rawDisplayGraph = useMemo(() => {
    if (!graph.data) return undefined
    return buildDisplayGraph(graph.data, scriptDisplayMode, documentDisplayMode)
  }, [graph.data?.graph_version, scriptDisplayMode, documentDisplayMode])

  const displayGraph = useMemo(() => {
    if (!rawDisplayGraph) return undefined
    return applyBlueprintSearch(rawDisplayGraph, searchQuery)
  }, [rawDisplayGraph, searchQuery])

  const originalNodeById = useMemo(() => {
    return new Map(getGraphNodes(graph.data).map((node) => [node.id, node]))
  }, [graph.data?.graph_version])

  useEffect(() => {
    window.localStorage.setItem(BLUEPRINT_SCRIPT_DISPLAY_KEY, scriptDisplayMode)
  }, [scriptDisplayMode])

  useEffect(() => {
    window.localStorage.setItem(BLUEPRINT_DOCUMENT_DISPLAY_KEY, documentDisplayMode)
  }, [documentDisplayMode])

  useEffect(() => {
    graphRefreshRef.current = graph.refresh
  }, [graph.refresh])

  useEffect(() => {
    if (!graph.data) return
    setSyncStatus('缓存有效')
  }, [graph.data?.graph_version])

  useEffect(() => {
    let closed = false
    const timer = window.setInterval(() => {
      if (closed) return
      setSyncStatus('缓存到期，后台更新')
      graphRefreshRef.current()
        .then((nextGraph) => {
          if (closed) return
          setSyncStatus(nextGraph ? '缓存有效' : '刷新失败')
          if (nextGraph) setLastRefreshAt(new Date().toLocaleTimeString('zh-CN', { hour12: false }))
        })
        .catch(() => {
          if (!closed) setSyncStatus('刷新失败')
        })
    }, BLUEPRINT_CACHE_REFRESH_MS)
    return () => {
      closed = true
      window.clearInterval(timer)
    }
  }, [])

  useEffect(() => {
    if (!displayGraph) return
    const currentGraph = displayGraph
    const requestId = layoutRequestId.current + 1
    layoutRequestId.current = requestId
    let alive = true
    if (currentGraph.nodes.length === 0) {
      setLayoutNodes([])
      setLayoutEdges([])
      setLayoutStatus('没有匹配节点')
      return
    }
    setLayoutStatus(`正在排版：脚本${modeLabel(scriptDisplayMode)} / 文档${modeLabel(documentDisplayMode)}`)
    layoutBlueprint(currentGraph.nodes, currentGraph.edges, scriptDisplayMode, documentDisplayMode)
      .then((nextNodes) => {
        if (!alive || requestId !== layoutRequestId.current) return
        setLayoutNodes(nextNodes)
        setLayoutEdges(buildBlueprintEdges(currentGraph.edges))
        setLayoutStatus('排版完成')
      })
      .catch((error) => {
        if (!alive || requestId !== layoutRequestId.current) return
        setLayoutStatus(`排版失败：${error instanceof Error ? error.message : String(error)}`)
      })
    return () => {
      alive = false
    }
  }, [displayGraph, scriptDisplayMode, documentDisplayMode])

  useEffect(() => {
    if (!flowInstance || layoutNodes.length === 0) return
    const requestId = fitViewRequestId.current + 1
    fitViewRequestId.current = requestId
    const nodeIds = layoutNodes.map((node) => ({ id: node.id }))
    const fitView = () => {
      if (requestId !== fitViewRequestId.current) return
      flowInstance.fitView({ nodes: nodeIds, padding: 0.08, maxZoom: 1.08 })
    }

    // React Flow needs two paint frames to measure custom nodes before their bounds are reliable.
    const firstFrame = window.requestAnimationFrame(() => {
      window.requestAnimationFrame(fitView)
    })
    const settleTimer = window.setTimeout(fitView, 160)
    return () => {
      window.cancelAnimationFrame(firstFrame)
      window.clearTimeout(settleTimer)
    }
  }, [flowInstance, layoutNodes])

  if (!graph.data) return <LoadingBlock error={graph.error} />
  const skillGraph = graph.data
  const skillNodes = getGraphNodes(skillGraph)
  const validationIssues = getValidationIssues(skillGraph)
  const graphWarnings = getGraphWarnings(skillGraph)
  const hiddenScriptCount = displayGraph?.hiddenScriptIds.size || 0
  const hiddenDocumentCount = displayGraph?.hiddenDocumentIds.size || 0
  const originalScriptCount = skillNodes.filter(isScriptNode).length
  const originalDocumentCount = skillNodes.filter(isDocumentNode).length
  const issueSummary = validationIssues.reduce<Record<string, number>>((summary, issue) => {
    summary[issue.kind] = (summary[issue.kind] || 0) + 1
    return summary
  }, {})

  function showGroupDetail(node: Node) {
    const groupKind = node.data?.groupKind as BlueprintGroupKind | undefined
    if (!groupKind) return false
    const parentNodeId = node.data?.parentNodeId as string | undefined
    const firstIncomingSkill = ((node.data?.incomingSources || []) as string[]).find((id) => id.startsWith('skill:'))
    const parentSkill = parentNodeId ? originalNodeById.get(parentNodeId) : firstIncomingSkill ? originalNodeById.get(firstIncomingSkill) : undefined
    setSelectedDetail({
      title: groupKind === 'scriptGroup' ? '脚本包详情' : '文档包详情',
      kind: groupKind,
      items: (node.data?.groupItems || []) as BlueprintGroupItem[],
      incomingSources: (node.data?.incomingSources || []) as string[],
      outgoingTargets: (node.data?.outgoingTargets || []) as string[],
      parentNodeId,
      parentSkill: parentSkill?.node_type === 'Skill' ? parentSkill : undefined
    })
    setSelectedNodeDetail(null)
    return true
  }

  function showNodeDetail(node: Node) {
    const originalNode = originalNodeById.get(node.id)
    if (!originalNode) return
    setSelectedNodeDetail({
      title: originalNode.node_type === 'Skill' ? `Skill：${originalNode.label}` : `${originalNode.node_type}：${originalNode.label}`,
      node: originalNode,
      issues: validationIssues.filter((issue) => issue.node_id === originalNode.id || issue.path === originalNode.path)
    })
    setSelectedDetail(null)
  }

  async function openBlueprintPath(path: string) {
    if (!path) return
    setOperationMessage('')
    try {
      const result = await apiPost<{ ok: boolean; path: string }>('/api/skills/open-file', { path })
      setOperationMessage(`已请求打开：${result.path}`)
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      setOperationMessage(
        message.includes('状态码 404')
          ? '打开失败：后端还没加载打开文件接口，请重启 3.0 后端后再试。'
          : `打开失败：${message}`
      )
    }
  }

  const handleNodeClick: NodeMouseHandler = (_event, node) => {
    if (showGroupDetail(node)) return
    showNodeDetail(node)
  }

  const handleNodeDoubleClick: NodeMouseHandler = (_event, node) => {
    if (showGroupDetail(node)) return
    void openBlueprintPath(String(node.data?.path || ''))
  }

  async function exportPng() {
    setOperationMessage('')
    try {
      const ok = await exportReactFlowPng()
      setOperationMessage(ok ? '已导出 PNG 快照' : '未找到蓝图画布，无法导出 PNG')
    } catch (error) {
      setOperationMessage(`PNG 导出失败：${error instanceof Error ? error.message : String(error)}`)
    }
  }

  function exportSvg() {
    setOperationMessage(exportReactFlowSvg() ? '已导出 SVG 快照' : '未找到蓝图画布，无法导出 SVG')
  }

  function exportJson() {
    downloadTextFile(
      `skill-blueprint-${Date.now()}.json`,
      JSON.stringify({ graph: skillGraph, display_graph: serializeDisplayGraph(displayGraph), scriptDisplayMode, documentDisplayMode, searchQuery }, null, 2),
      'application/json;charset=utf-8'
    )
    setOperationMessage('已导出蓝图 JSON')
  }

  function exportReport() {
    downloadTextFile(`skill-blueprint-report-${Date.now()}.md`, buildValidationReport(skillGraph), 'text/markdown;charset=utf-8')
    setOperationMessage('已导出依赖校验报告')
  }

  async function refreshBlueprintNow() {
    setSyncStatus('手动刷新中')
    const nextGraph = await graph.refresh('/api/skills/graph?refresh=1')
    if (nextGraph) {
      setLastRefreshAt(new Date().toLocaleTimeString('zh-CN', { hour12: false }))
      setSyncStatus('已刷新')
    } else {
      setSyncStatus('刷新失败')
    }
  }

  return (
    <Section title="Skill 蓝图" tone="blue blueprint" showTitle={false}>
      <div className="blueprint-command-bar" aria-label="蓝图主控制区">
        <div className="blueprint-command-main">
          <div className="blueprint-command-title">
            <strong>{displayGraph?.nodes.length || 0} / {rawDisplayGraph?.nodes.length || 0} / {skillNodes.length} 节点</strong>
            <span>{displayGraph?.edges.length || 0} 条连线</span>
            <span>问题 {validationIssues.length}</span>
          </div>
          <div className="blueprint-command-status">
            <span className="pill">{syncStatus}</span>
            <span className="pill">{layoutStatus}</span>
            <span>版本 {skillGraph.graph_version.slice(0, 10) || '待生成'}</span>
            {lastRefreshAt && <span>刷新 {lastRefreshAt}</span>}
            {graph.error && <span className="error-text">{graph.error}</span>}
          </div>
        </div>
        <div className="blueprint-command-controls">
          <SegmentedModeControl title="脚本" value={scriptDisplayMode} onChange={setScriptDisplayMode} />
          <SegmentedModeControl title="文档" value={documentDisplayMode} onChange={setDocumentDisplayMode} />
          <label className="blueprint-search compact">
            <span>搜索</span>
            <input
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Skill / 任务 / 脚本 / 文档"
            />
          </label>
          <button type="button" className="toolbar-button ghost" onClick={() => void refreshBlueprintNow()}>刷新</button>
          <button
            type="button"
            className={`toolbar-button ghost ${advancedToolsOpen ? 'active' : ''}`}
            onClick={() => setAdvancedToolsOpen((value) => !value)}
          >
            {advancedToolsOpen ? '收起高级' : '高级工具'}
          </button>
        </div>
      </div>
      {operationMessage && <div className="warning-list">{operationMessage}</div>}
      {[...graphWarnings, ...(displayGraph?.warnings || [])].length > 0 && (
        <div className="warning-list">
          {[...graphWarnings, ...(displayGraph?.warnings || [])].map((warning) => (
            <div key={warning}>{warning}</div>
          ))}
        </div>
      )}
      <div className="flow-wrap flow-wrap-expanded">
        {advancedToolsOpen && (
          <div className="blueprint-advanced-popover">
            <div className="flow-toolbar compact" aria-label="蓝图导出工具">
              <button type="button" className="toolbar-button" onClick={exportSvg}>导出 SVG</button>
              <button type="button" className="toolbar-button" onClick={() => void exportPng()}>导出 PNG</button>
              <button type="button" className="toolbar-button" onClick={exportJson}>导出 JSON</button>
              <button type="button" className="toolbar-button" onClick={exportReport}>导出报告</button>
              <span>脚本：共 {originalScriptCount} / 隐藏 {hiddenScriptCount} / 包 {displayGraph?.scriptGroupCount || 0}</span>
              <span>文档：共 {originalDocumentCount} / 隐藏 {hiddenDocumentCount} / 包 {displayGraph?.documentGroupCount || 0}</span>
              <span>桥接：{displayGraph?.bridgeEdgeCount || 0}</span>
              <span>生成：{new Date(skillGraph.generated_at).toLocaleString('zh-CN')}</span>
            </div>
            <div className="validation-summary compact">
              <span>断链：{issueSummary['断链'] || 0}</span>
              <span>重复引用：{issueSummary['重复引用'] || 0}</span>
              <span>无效路径：{issueSummary['无效路径'] || 0}</span>
              <span>孤儿 Skill：{issueSummary['孤儿Skill'] || 0}</span>
              <span>缺少模板字段：{issueSummary['缺少模板字段'] || 0}</span>
            </div>
          </div>
        )}
        <div className="flow-legend flow-legend-floating compact" aria-label="蓝图连线图例">
          <span><i className="legend-line legend-entry" />第一跳</span>
          <span><i className="legend-line legend-route" />路由</span>
          <span><i className="legend-line legend-match" />命中 Skill</span>
          <span><i className="legend-line legend-register" />登记</span>
          <span><i className="legend-line legend-read" />读取</span>
          <span><i className="legend-line legend-call" />调用</span>
          <span><i className="legend-line legend-collapsed" />折叠脚本</span>
        </div>
        {layoutNodes.length === 0 ? (
          <div className="flow-loading">{layoutStatus === '没有匹配节点' ? '没有匹配节点' : '正在使用 ELK 自动排版...'}</div>
        ) : (
          <ReactFlow
            nodes={layoutNodes}
            edges={layoutEdges}
            nodeTypes={blueprintNodeTypes}
            nodesDraggable={false}
            nodeOrigin={[0, 0]}
            minZoom={0.12}
            maxZoom={1.35}
            panOnScroll
            elevateEdgesOnSelect
            edgesFocusable={false}
            onInit={setFlowInstance}
            onNodeClick={handleNodeClick}
            onNodeDoubleClick={handleNodeDoubleClick}
          >
            <Controls />
            <Background gap={32} size={1.4} />
          </ReactFlow>
        )}
      </div>
      {selectedDetail && (
        <BlueprintDetailPanel
          detail={selectedDetail}
          onClose={() => setSelectedDetail(null)}
          onOpenPath={(path) => void openBlueprintPath(path)}
        />
      )}
      {selectedNodeDetail && (
        <BlueprintSelectedNodePanel
          detail={selectedNodeDetail}
          onClose={() => setSelectedNodeDetail(null)}
          onOpenPath={(path) => void openBlueprintPath(path)}
        />
      )}
    </Section>
  )
}

function flattenHeatmapNodes(heatmap: MarketHeatmap): HeatmapNode[] {
  return heatmap.industries.flatMap((industry) => industry.children)
}

const HEATMAP_FILTER_STORAGE_KEY = 'xiaoxie3:marketHeatmapFilters:v6'
const DEFAULT_HEATMAP_INDUSTRY_LIMIT = 28
const MAX_HEATMAP_STOCKS_PER_INDUSTRY = 50
const HEATMAP_STOCK_COMPACT_LABEL_MIN_PARENT_AREA_RATIO = 0.015
const HEATMAP_STOCK_FULL_LABEL_MIN_PARENT_AREA_RATIO = 0.035
const HEATMAP_STOCK_COMPACT_LABEL_MIN_SIZE = { width: 64, height: 28 }
const HEATMAP_STOCK_FULL_LABEL_MIN_SIZE = { width: 112, height: 48 }
const DEFAULT_HEATMAP_IMAGE_INDUSTRIES = [
  '半导体',
  '元件',
  '光学光电子',
  '消费电子',
  '软件开发',
  '电子其他',
  '计算机传媒',
  '通信',
  '新能源电力',
  '汽车',
  '机械设备',
  '有色金属',
  '化工材料',
  '医药',
  '大金融',
  '消费食品',
  '家电家居',
  '军工',
  '建筑地产',
  '能源资源',
  '交运物流',
  '农业',
  '环保公用',
  '商贸社服',
  '轻工纺服美容',
  '钢铁',
  '综合'
] as const
const MARKET_CAP_BUCKETS = [
  { key: '1000+', label: '1000+亿', min: 1000, max: Number.POSITIVE_INFINITY },
  { key: '500-1000', label: '500~1000亿', min: 500, max: 1000 },
  { key: '100-500', label: '100~500亿', min: 100, max: 500 },
  { key: '0-100', label: '0~100亿', min: 0, max: 100 }
] as const
const HEATMAP_BOARDS = ['主板', '创业板', '科创板'] as const
const HIDDEN_HEATMAP_BOARDS = new Set(['深证', '深证板块', '沪深300', '沪深300板块', '北交所'])
const HEATMAP_INDUSTRY_GROUPS: Record<string, readonly string[]> = {
  电子其他: ['电子化学品Ⅱ', '其他电子Ⅱ', '军工电子Ⅱ'],
  计算机传媒: ['计算机设备', 'IT服务Ⅱ', '游戏Ⅱ', '数字媒体', '广告营销', '影视院线', '出版', '电视广播Ⅱ', '传媒'],
  通信: ['通信设备', '通信服务'],
  新能源电力: ['电池', '光伏设备', '风电设备', '电力设备', '电网设备', '其他电源设备Ⅱ', '电力', '公用事业'],
  汽车: ['汽车零部件', '乘用车', '商用车', '摩托车及其他', '汽车服务'],
  机械设备: ['通用设备', '自动化设备', '专用设备', '工程机械', '轨交设备Ⅱ', '电机Ⅱ', '机械设备'],
  有色金属: ['小金属', '工业金属', '贵金属', '金属新材料', '能源金属'],
  化工材料: ['化学制品', '化学原料', '塑料', '橡胶', '化学纤维', '非金属材料Ⅱ', '玻璃玻纤', '基础化工'],
  医药: ['医疗服务', '医疗器械', '化学制药', '生物制品', '中药Ⅱ', '医药商业', '动物保健Ⅱ'],
  大金融: ['银行Ⅱ', '证券Ⅱ', '保险Ⅱ', '多元金融'],
  消费食品: ['白酒Ⅱ', '非白酒', '食品加工', '饮料乳品', '调味发酵品Ⅱ', '休闲食品', '农产品加工', '食品饮料'],
  家电家居: ['白色家电', '黑色家电', '小家电', '厨卫电器', '家电零部件Ⅱ', '其他家电Ⅱ', '家居用品', '照明设备Ⅱ', '家用电器'],
  军工: ['航空装备Ⅱ', '航天装备Ⅱ', '航海装备Ⅱ', '地面兵装Ⅱ', '国防军工'],
  建筑地产: ['房地产开发', '房地产服务', '装修建材', '装修装饰Ⅱ', '建筑材料', '建筑装饰', '基础建设', '房屋建设Ⅱ', '专业工程', '工程咨询服务Ⅱ', '水泥'],
  能源资源: ['煤炭开采', '石油石化', '炼化及贸易', '油气开采Ⅱ', '油服工程', '燃气Ⅱ', '焦炭Ⅱ'],
  交运物流: ['航运港口', '航空机场', '铁路公路', '物流', '交通运输'],
  农业: ['农林牧渔', '养殖业', '种植业', '饲料', '农化制品', '林业Ⅱ', '渔业', '农业综合Ⅱ'],
  环保公用: ['环境治理', '环保设备Ⅱ'],
  商贸社服: ['一般零售', '商贸零售', '互联网电商', '旅游零售Ⅱ', '专业连锁Ⅱ', '贸易Ⅱ', '旅游及景区', '酒店餐饮', '教育', '社会服务', '专业服务', '体育Ⅱ'],
  轻工纺服美容: ['服装家纺', '纺织制造', '包装印刷', '造纸', '文娱用品', '美容护理', '化妆品', '个护用品', '饰品', '医疗美容'],
  钢铁: ['普钢', '特钢Ⅱ', '冶钢原料', '钢铁'],
  综合: ['综合Ⅱ', '综合']
}
const HEATMAP_INDUSTRY_GROUP_BY_NAME = new Map(
  Object.entries(HEATMAP_INDUSTRY_GROUPS).flatMap(([group, industries]) => industries.map((industry) => [industry, group]))
)

type MarketCapBucketKey = typeof MARKET_CAP_BUCKETS[number]['key']
type HeatmapBoard = typeof HEATMAP_BOARDS[number]
type HeatmapFilters = {
  version: 6
  preset: 'image' | 'all'
  industryIndexMode: boolean
  disabledIndustries: string[]
  disabledMarketCapBuckets: MarketCapBucketKey[]
  disabledBoards: HeatmapBoard[]
}

function defaultHeatmapFilters(): HeatmapFilters {
  return {
    version: 6,
    preset: 'image',
    industryIndexMode: false,
    disabledIndustries: [],
    disabledMarketCapBuckets: [],
    disabledBoards: []
  }
}

function readHeatmapFilters(): HeatmapFilters {
  if (typeof window === 'undefined') return defaultHeatmapFilters()
  try {
    const raw = window.localStorage.getItem(HEATMAP_FILTER_STORAGE_KEY)
    if (!raw) return defaultHeatmapFilters()
    const parsed = JSON.parse(raw) as Partial<HeatmapFilters>
    if (parsed.version !== 6) return defaultHeatmapFilters()
    return {
      version: 6,
      preset: parsed.preset === 'all' ? 'all' : 'image',
      industryIndexMode: parsed.industryIndexMode === true,
      disabledIndustries: Array.isArray(parsed.disabledIndustries) ? parsed.disabledIndustries.filter(Boolean) : [],
      disabledMarketCapBuckets: Array.isArray(parsed.disabledMarketCapBuckets)
        ? parsed.disabledMarketCapBuckets.filter((item): item is MarketCapBucketKey =>
            MARKET_CAP_BUCKETS.some((bucket) => bucket.key === item)
        )
        : [],
      disabledBoards: Array.isArray(parsed.disabledBoards)
        ? parsed.disabledBoards.filter((item): item is HeatmapBoard => HEATMAP_BOARDS.includes(item as HeatmapBoard))
        : []
    }
  } catch {
    return defaultHeatmapFilters()
  }
}

function buildDefaultHeatmapIndustryPreset(industries: HeatmapIndustry[]) {
  const available = new Set(industries.map((industry) => industry.name))
  const imagePreset = DEFAULT_HEATMAP_IMAGE_INDUSTRIES.filter((industry) => available.has(industry))
  if (imagePreset.length > 0) return new Set(imagePreset)
  return new Set(
    [...industries]
      .sort((left, right) => right.weight - left.weight)
      .slice(0, DEFAULT_HEATMAP_INDUSTRY_LIMIT)
      .map((industry) => industry.name)
  )
}

function marketCapBucketOf(value: number): MarketCapBucketKey {
  const marketCap = Number.isFinite(value) ? Math.max(value, 0) : 0
  return MARKET_CAP_BUCKETS.find((bucket) => marketCap >= bucket.min && marketCap < bucket.max)?.key || '0-100'
}

function boardFromCode(code: string): HeatmapBoard | undefined {
  const clean = String(code || '').replace(/\D/g, '').slice(-6)
  if (clean.startsWith('688') || clean.startsWith('689')) return '科创板'
  if (clean.startsWith('300') || clean.startsWith('301') || clean.startsWith('302')) return '创业板'
  if (clean.startsWith('4') || clean.startsWith('8') || clean.startsWith('920')) return undefined
  return '主板'
}

function safeNumber(value: unknown, fallback = 0) {
  const number = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(number) ? number : fallback
}

function formatPercent(value: unknown, digits = 2) {
  return safeNumber(value).toFixed(digits)
}

function supportedHeatmapBoard(node: HeatmapNode): HeatmapBoard | undefined {
  const rawBoard = String(node.board || '').trim()
  if (HIDDEN_HEATMAP_BOARDS.has(rawBoard)) return undefined
  const boardFromField = HEATMAP_BOARDS.includes(rawBoard as HeatmapBoard) ? (rawBoard as HeatmapBoard) : undefined
  const boardFromPrefix = boardFromCode(node.code)
  return boardFromPrefix || boardFromField
}

function normalizeHeatmapNode(node: HeatmapNode): HeatmapNode {
  const board = supportedHeatmapBoard(node) || '主板'
  const marketCapSource = ['zhitu', 'eastmoney', 'fallback'].includes(node.market_cap_source)
    ? node.market_cap_source
    : 'fallback'
  return {
    ...node,
    change_pct: safeNumber(node.change_pct),
    turnover_amount: safeNumber(node.turnover_amount),
    weight: Math.max(safeNumber(node.weight, 0.1), 0.1),
    market_cap_yi: safeNumber(node.market_cap_yi),
    market_cap_source: marketCapSource,
    board
  }
}

function weightedHeatmapChange(nodes: HeatmapNode[]) {
  const totalWeight = nodes.reduce((sum, node) => sum + Math.max(safeNumber(node.weight), 0.1), 0)
  if (totalWeight <= 0) return 0
  return Number((nodes.reduce((sum, node) => sum + safeNumber(node.change_pct) * Math.max(safeNumber(node.weight), 0.1), 0) / totalWeight).toFixed(2))
}

function normalizeHeatmapIndustryName(industry: string) {
  return String(industry || '未分类').trim().replace(/\s+/g, '')
}

function displayHeatmapIndustryName(industry: string) {
  const normalized = normalizeHeatmapIndustryName(industry)
  return HEATMAP_INDUSTRY_GROUP_BY_NAME.get(normalized) || normalized || '未分类'
}

function buildHeatmapIndustry(children: HeatmapNode[], name: string): HeatmapIndustry {
  const advance_count = children.filter((node) => node.change_pct > 0.05).length
  const decline_count = children.filter((node) => node.change_pct < -0.05).length
  const flat_count = children.length - advance_count - decline_count
  return {
    name,
    stock_count: children.length,
    advance_count,
    flat_count,
    decline_count,
    turnover_amount: Number(children.reduce((sum, node) => sum + safeNumber(node.turnover_amount), 0).toFixed(2)),
    weight: Number(children.reduce((sum, node) => sum + Math.max(safeNumber(node.weight), 0.1), 0).toFixed(2)),
    change_pct: weightedHeatmapChange(children),
    children: [...children].sort((left, right) => safeNumber(right.weight) - safeNumber(left.weight))
  }
}

function heatmapNodeDisplayRank(node: HeatmapNode) {
  return Math.max(safeNumber(node.market_cap_yi), safeNumber(node.weight), 0.1)
}

function compareHeatmapNodesForDisplay(left: HeatmapNode, right: HeatmapNode) {
  return heatmapNodeDisplayRank(right) - heatmapNodeDisplayRank(left)
    || safeNumber(right.turnover_amount) - safeNumber(left.turnover_amount)
    || left.code.localeCompare(right.code)
}

function capHeatmapIndustryStocks(heatmap: MarketHeatmap, limit = MAX_HEATMAP_STOCKS_PER_INDUSTRY): MarketHeatmap {
  const industries = heatmap.industries
    .map((industry) => buildHeatmapIndustry(
      [...industry.children].sort(compareHeatmapNodesForDisplay).slice(0, limit),
      industry.name
    ))
    .filter((industry) => industry.children.length > 0)
    .sort((left, right) => right.weight - left.weight)
  const nodes = industries.flatMap((industry) => industry.children)
  const advance_count = nodes.filter((node) => node.change_pct > 0.05).length
  const decline_count = nodes.filter((node) => node.change_pct < -0.05).length
  const flat_count = nodes.length - advance_count - decline_count
  return {
    ...heatmap,
    stock_count: nodes.length,
    industry_count: industries.length,
    industries,
    summary: {
      ...heatmap.summary,
      advance_count,
      flat_count,
      decline_count,
      limit_up_count: nodes.filter((node) => node.change_pct >= 9.8).length,
      limit_down_count: nodes.filter((node) => node.change_pct <= -9.8).length,
      turnover_amount: Number(nodes.reduce((sum, node) => sum + safeNumber(node.turnover_amount), 0).toFixed(2))
    }
  }
}

function groupHeatmapIndustriesForDisplay(heatmap: MarketHeatmap): MarketHeatmap {
  const grouped = new Map<string, HeatmapNode[]>()
  heatmap.industries.forEach((industry) => {
    const displayName = displayHeatmapIndustryName(industry.name)
    const bucket = grouped.get(displayName) || []
    bucket.push(...industry.children.filter((node) => supportedHeatmapBoard(node)).map(normalizeHeatmapNode))
    grouped.set(displayName, bucket)
  })
  const industries = [...grouped.entries()]
    .map(([name, children]) => buildHeatmapIndustry(children, name))
    .sort((left, right) => right.weight - left.weight)
  const nodes = industries.flatMap((industry) => industry.children)
  const advance_count = nodes.filter((node) => node.change_pct > 0.05).length
  const decline_count = nodes.filter((node) => node.change_pct < -0.05).length
  const flat_count = nodes.length - advance_count - decline_count
  return {
    ...heatmap,
    stock_count: nodes.length,
    industry_count: industries.length,
    industries,
    summary: {
      ...heatmap.summary,
      advance_count,
      flat_count,
      decline_count,
      limit_up_count: nodes.filter((node) => node.change_pct >= 9.8).length,
      limit_down_count: nodes.filter((node) => node.change_pct <= -9.8).length,
      turnover_amount: Number(nodes.reduce((sum, node) => sum + safeNumber(node.turnover_amount), 0).toFixed(2))
    }
  }
}

function applyHeatmapFilters(heatmap: MarketHeatmap, filters: HeatmapFilters, presetIndustries: Set<string>): MarketHeatmap {
  const disabledIndustries = new Set(filters.disabledIndustries)
  const disabledMarketCaps = new Set(filters.disabledMarketCapBuckets)
  const disabledBoards = new Set(filters.disabledBoards)
  const industries = heatmap.industries
    .filter((industry) => (filters.preset === 'all' || presetIndustries.has(industry.name)) && !disabledIndustries.has(industry.name))
    .map((industry) => {
      const children = industry.children.filter((node) => supportedHeatmapBoard(node)).map(normalizeHeatmapNode).filter((node) => {
        if (filters.industryIndexMode) return true
        const bucket = marketCapBucketOf(node.market_cap_yi)
        return !disabledMarketCaps.has(bucket) && !disabledBoards.has(node.board as HeatmapBoard)
      })
      if (children.length === 0) {
        return {
          ...industry,
          children: [],
          stock_count: 0,
          advance_count: 0,
          flat_count: 0,
          decline_count: 0,
          turnover_amount: 0,
          weight: 0,
          change_pct: 0
        }
      }
      const advance_count = children.filter((node) => node.change_pct > 0.05).length
      const decline_count = children.filter((node) => node.change_pct < -0.05).length
      const flat_count = children.length - advance_count - decline_count
      return {
        ...industry,
        children,
        stock_count: children.length,
        advance_count,
        flat_count,
        decline_count,
        turnover_amount: Number(children.reduce((sum, node) => sum + safeNumber(node.turnover_amount), 0).toFixed(2)),
        weight: Number(children.reduce((sum, node) => sum + Math.max(safeNumber(node.weight), 0.1), 0).toFixed(2)),
        change_pct: weightedHeatmapChange(children)
      }
    })
    .filter((industry) => industry.children.length > 0)
    .sort((left, right) => right.weight - left.weight)
  const nodes = industries.flatMap((industry) => industry.children)
  const advance_count = nodes.filter((node) => node.change_pct > 0.05).length
  const decline_count = nodes.filter((node) => node.change_pct < -0.05).length
  const flat_count = nodes.length - advance_count - decline_count
  return {
    ...heatmap,
    stock_count: nodes.length,
    industry_count: industries.length,
    industries,
    summary: {
      ...heatmap.summary,
      advance_count,
      flat_count,
      decline_count,
      limit_up_count: nodes.filter((node) => node.change_pct >= 9.8).length,
      limit_down_count: nodes.filter((node) => node.change_pct <= -9.8).length,
      turnover_amount: Number(nodes.reduce((sum, node) => sum + safeNumber(node.turnover_amount), 0).toFixed(2))
    }
  }
}

function buildHeatmapTiles(nodes: HeatmapNode[]): HeatmapTile[] {
  const items = nodes
    .map(normalizeHeatmapNode)
    .filter((node) => node.weight > 0)
    .sort((left, right) => safeNumber(right.weight) - safeNumber(left.weight))
    .map((node) => ({
      node,
      value: Math.max(node.weight, 0.1)
    }))
  const tiles: HeatmapTile[] = []

  const worstRatio = (row: typeof items, side: number) => {
    if (!row.length || side <= 0) return Number.POSITIVE_INFINITY
    const values = row.map((item) => item.value)
    const sum = values.reduce((total, value) => total + value, 0)
    const max = Math.max(...values)
    const min = Math.min(...values)
    const sideSquared = side * side
    return Math.max((sideSquared * max) / (sum * sum), (sum * sum) / (sideSquared * min))
  }

  const layoutRow = (row: typeof items, rect: { x: number; y: number; width: number; height: number }) => {
    const rowValue = row.reduce((sum, item) => sum + item.value, 0)
    if (rect.width >= rect.height) {
      const rowWidth = rowValue / rect.height
      let offsetY = rect.y
      row.forEach((item) => {
        const itemHeight = item.value / rowWidth
        tiles.push({ node: item.node, x: rect.x, y: offsetY, width: rowWidth, height: itemHeight })
        offsetY += itemHeight
      })
      return { x: rect.x + rowWidth, y: rect.y, width: Math.max(0, rect.width - rowWidth), height: rect.height }
    }
    const rowHeight = rowValue / rect.width
    let offsetX = rect.x
    row.forEach((item) => {
      const itemWidth = item.value / rowHeight
      tiles.push({ node: item.node, x: offsetX, y: rect.y, width: itemWidth, height: rowHeight })
      offsetX += itemWidth
    })
    return { x: rect.x, y: rect.y + rowHeight, width: rect.width, height: Math.max(0, rect.height - rowHeight) }
  }

  if (!items.length) return tiles
  const totalValue = items.reduce((sum, item) => sum + item.value, 0)
  const scale = totalValue > 0 ? 10000 / totalValue : 1
  const scaled = items.map((item) => ({ ...item, value: item.value * scale }))
  let remaining = [...scaled]
  let rect = { x: 0, y: 0, width: 100, height: 100 }
  let row: typeof scaled = []

  while (remaining.length > 0 && rect.width > 0 && rect.height > 0) {
    const item = remaining[0]
    const side = Math.min(rect.width, rect.height)
    if (!row.length || worstRatio([...row, item], side) <= worstRatio(row, side)) {
      row.push(item)
      remaining = remaining.slice(1)
    } else {
      rect = layoutRow(row, rect)
      row = []
    }
  }
  if (row.length) layoutRow(row, rect)
  return tiles
}

function heatmapIndustryLabelLevel(rect: HeatmapTile, canvasSize: HeatmapCanvasSize): IndustryTile['labelLevel'] {
  const widthPx = (rect.width / 100) * canvasSize.width
  const heightPx = (rect.height / 100) * canvasSize.height
  if (widthPx >= 118 && heightPx >= 38) return 'full'
  if (widthPx >= 62 && heightPx >= 24) return 'compact'
  return 'hidden'
}

function insetIndustryRect(rect: HeatmapTile, canvasSize: HeatmapCanvasSize) {
  const gutterX = canvasSize.width > 0 ? Math.min(0.22, 2 / canvasSize.width * 100) : 0.12
  const gutterY = canvasSize.height > 0 ? Math.min(0.3, 2 / canvasSize.height * 100) : 0.16
  return {
    ...rect,
    x: rect.x + gutterX,
    y: rect.y + gutterY,
    width: Math.max(0, rect.width - gutterX * 2),
    height: Math.max(0, rect.height - gutterY * 2)
  }
}

function buildIndustryHeatmapTiles(
  heatmap: MarketHeatmap,
  canvasSize: HeatmapCanvasSize,
  totalStockCounts: Map<string, number>
): IndustryTile[] {
  const industries = [...heatmap.industries].filter((industry) => industry.children.length > 0)
  const industryRawWeights = industries.map((industry) => Math.max(industry.weight, industry.stock_count, 1))
  const industryLayoutWeights = industryRawWeights.map((weight) => Math.sqrt(weight))
  const averageLayoutWeight = industryLayoutWeights.reduce((sum, value) => sum + value, 0) / Math.max(industryLayoutWeights.length, 1)
  const industryFloorWeight = averageLayoutWeight * 0.18
  const pseudoNodes: HeatmapNode[] = industries.map((industry) => ({
    code: industry.name,
    name: industry.name,
    industry: industry.name,
    sub_industry: industry.name,
    change_pct: industry.change_pct,
    turnover_amount: industry.turnover_amount,
    weight: Math.sqrt(Math.max(industry.weight, industry.stock_count, 1)) + industryFloorWeight,
    market_cap_yi: Math.max(industry.weight, industry.stock_count, 1),
    market_cap_source: 'fallback',
    board: '主板',
    source: heatmap.source
  }))
  const industryRects = canvasSize.width > 0 && canvasSize.width < 640
    ? pseudoNodes.map((node, index) => ({
        node,
        x: 0,
        y: index * 100 / pseudoNodes.length,
        width: 100,
        height: 100 / pseudoNodes.length
      }))
    : buildHeatmapTiles(pseudoNodes)
  return industryRects.map((rawRect) => {
    const rect = insetIndustryRect(rawRect, canvasSize)
    const industry = industries.find((item) => item.name === rect.node.industry) || industries[0]
    const labelLevel = heatmapIndustryLabelLevel(rect, canvasSize)
    const tileHeightPx = (rect.height / 100) * canvasSize.height
    const headerHeightPx = labelLevel === 'full' ? 26 : labelLevel === 'compact' ? 20 : 0
    const contentTop = tileHeightPx > 0 ? Math.min(32, headerHeightPx / tileHeightPx * 100) : 0
    const contentHeight = 100 - contentTop
    const children = buildHeatmapTiles(industry.children).map((tile) => ({
      ...tile,
      y: contentTop + tile.y * contentHeight / 100,
      height: tile.height * contentHeight / 100
    }))
    return {
      industry: industry.name,
      changePct: industry.change_pct,
      stockCount: industry.stock_count,
      totalStockCount: totalStockCounts.get(industry.name) || industry.stock_count,
      turnoverAmount: industry.turnover_amount,
      x: rect.x,
      y: rect.y,
      width: rect.width,
      height: rect.height,
      labelLevel,
      children
    }
  })
}

function buildIndustryIndexTiles(heatmap: MarketHeatmap, totalStockCounts: Map<string, number>): IndustryTile[] {
  const industries = [...heatmap.industries].filter((industry) => industry.children.length > 0)
  const columns = Math.max(1, Math.ceil(Math.sqrt(industries.length * 1.72)))
  const rows = Math.max(1, Math.ceil(industries.length / columns))
  const tileWidth = 100 / columns
  const tileHeight = 100 / rows
  return industries.map((industry, index) => {
    const column = index % columns
    const row = Math.floor(index / columns)
    return {
      industry: industry.name,
      changePct: industry.change_pct,
      stockCount: industry.stock_count,
      totalStockCount: totalStockCounts.get(industry.name) || industry.stock_count,
      turnoverAmount: industry.turnover_amount,
      x: column * tileWidth,
      y: row * tileHeight,
      width: tileWidth,
      height: tileHeight,
      labelLevel: 'full',
      children: []
    }
  })
}

function heatmapTileColor(changePct: number) {
  const alpha = Math.min(0.92, 0.34 + Math.abs(changePct) / 9)
  if (changePct > 0.05) return `rgba(220, 38, 38, ${alpha})`
  if (changePct < -0.05) return `rgba(22, 163, 74, ${alpha})`
  return 'rgba(100, 116, 139, 0.74)'
}

function formatAmount(value: number) {
  value = safeNumber(value)
  if (value >= 10000) return `${(value / 10000).toFixed(1)}万亿`
  return `${value.toFixed(1)}亿`
}

function heatmapTileLabelLevel(tile: HeatmapTile, industry: IndustryTile, canvasSize: HeatmapCanvasSize) {
  const widthPx = (tile.width / 100) * (industry.width / 100) * canvasSize.width
  const heightPx = (tile.height / 100) * (industry.height / 100) * canvasSize.height
  const areaPx = widthPx * heightPx
  const parentAreaRatio = (tile.width / 100) * (tile.height / 100)
  if (
    parentAreaRatio >= HEATMAP_STOCK_FULL_LABEL_MIN_PARENT_AREA_RATIO
    && widthPx >= HEATMAP_STOCK_FULL_LABEL_MIN_SIZE.width
    && heightPx >= HEATMAP_STOCK_FULL_LABEL_MIN_SIZE.height
    && areaPx >= HEATMAP_STOCK_FULL_LABEL_MIN_SIZE.width * HEATMAP_STOCK_FULL_LABEL_MIN_SIZE.height
  ) return 'full'
  if (
    parentAreaRatio >= HEATMAP_STOCK_COMPACT_LABEL_MIN_PARENT_AREA_RATIO
    && widthPx >= HEATMAP_STOCK_COMPACT_LABEL_MIN_SIZE.width
    && heightPx >= HEATMAP_STOCK_COMPACT_LABEL_MIN_SIZE.height
    && areaPx >= HEATMAP_STOCK_COMPACT_LABEL_MIN_SIZE.width * HEATMAP_STOCK_COMPACT_LABEL_MIN_SIZE.height
  ) return 'compact'
  return 'hidden'
}

function MarketHeatmapView({ heatmap, controlsSlot }: { heatmap: MarketHeatmap; controlsSlot?: ReactNode }) {
  const [filters, setFilters] = useState<HeatmapFilters>(() => readHeatmapFilters())
  const [industryExpanded, setIndustryExpanded] = useState(false)
  const [controlsOpen, setControlsOpen] = useState(false)
  const [showIndustryTitles, setShowIndustryTitles] = useState(true)
  const canvasRef = useRef<HTMLDivElement | null>(null)
  const [canvasSize, setCanvasSize] = useState<HeatmapCanvasSize>({ width: 0, height: 0 })
  const [canvasHeight, setCanvasHeight] = useState(820)
  const displayHeatmap = useMemo(() => groupHeatmapIndustriesForDisplay(heatmap), [heatmap])
  const defaultIndustryPreset = useMemo(() => buildDefaultHeatmapIndustryPreset(displayHeatmap.industries), [displayHeatmap])
  const uncappedFilteredHeatmap = useMemo(
    () => applyHeatmapFilters(displayHeatmap, filters, defaultIndustryPreset),
    [displayHeatmap, filters, defaultIndustryPreset]
  )
  const filteredHeatmap = useMemo(() => capHeatmapIndustryStocks(uncappedFilteredHeatmap), [uncappedFilteredHeatmap])
  const totalStockCounts = useMemo(
    () => new Map(uncappedFilteredHeatmap.industries.map((industry) => [industry.name, industry.stock_count])),
    [uncappedFilteredHeatmap]
  )
  const nodes = useMemo(() => flattenHeatmapNodes(filteredHeatmap), [filteredHeatmap])
  const industryTiles = useMemo(
    () => filters.industryIndexMode
      ? buildIndustryIndexTiles(filteredHeatmap, totalStockCounts)
      : buildIndustryHeatmapTiles(filteredHeatmap, canvasSize, totalStockCounts),
    [filteredHeatmap, filters.industryIndexMode, canvasSize, totalStockCounts]
  )
  const industryOptions = useMemo(
    () => [...displayHeatmap.industries].sort((left, right) => right.weight - left.weight).map((industry) => industry.name),
    [displayHeatmap]
  )
  const presetIndustryOptions = useMemo(
    () => industryOptions.filter((industry) => defaultIndustryPreset.has(industry)),
    [industryOptions, defaultIndustryPreset]
  )
  const visibleIndustryUniverse = filters.preset === 'image' ? presetIndustryOptions : industryOptions
  const visibleIndustryOptions = filters.preset === 'image' ? visibleIndustryUniverse : (industryExpanded ? industryOptions : industryOptions.slice(0, 18))
  const activeIndustryCount = visibleIndustryUniverse.length - filters.disabledIndustries.filter((name) => visibleIndustryUniverse.includes(name)).length
  const marketFiltersDisabled = filters.industryIndexMode

  useEffect(() => {
    window.localStorage.setItem(HEATMAP_FILTER_STORAGE_KEY, JSON.stringify(filters))
  }, [filters])

  useEffect(() => {
    const element = canvasRef.current
    if (!element) return
    const updateSize = () => {
      const rect = element.getBoundingClientRect()
      const viewportHeight = window.visualViewport?.height || window.innerHeight || 0
      const contentHeight = Math.max(0, viewportHeight - rect.top - 18)
      const minHeight = filters.industryIndexMode ? 700 : 620
      const maxHeight = filters.industryIndexMode ? 2400 : 2600
      const targetHeight = Math.round(contentHeight || 820)
      const nextHeight = Math.max(minHeight, Math.min(maxHeight, targetHeight))
      const nextSize = { width: Math.round(rect.width), height: nextHeight }
      setCanvasHeight((current) => current === nextHeight ? current : nextHeight)
      setCanvasSize((current) => current.width === nextSize.width && current.height === nextSize.height ? current : nextSize)
    }
    updateSize()
    const observer = new ResizeObserver(updateSize)
    observer.observe(element)
    window.addEventListener('resize', updateSize)
    window.visualViewport?.addEventListener('resize', updateSize)
    window.visualViewport?.addEventListener('scroll', updateSize)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', updateSize)
      window.visualViewport?.removeEventListener('resize', updateSize)
      window.visualViewport?.removeEventListener('scroll', updateSize)
    }
  }, [nodes.length, controlsOpen, filters.industryIndexMode])

  const toggleIndustry = (industry: string) => {
    setFilters((current) => {
      const disabled = new Set(current.disabledIndustries)
      if (disabled.has(industry)) disabled.delete(industry)
      else disabled.add(industry)
      return { ...current, disabledIndustries: [...disabled] }
    })
  }
  const toggleMarketCap = (bucket: MarketCapBucketKey) => {
    setFilters((current) => {
      const disabled = new Set(current.disabledMarketCapBuckets)
      if (disabled.has(bucket)) disabled.delete(bucket)
      else disabled.add(bucket)
      return { ...current, disabledMarketCapBuckets: [...disabled] }
    })
  }
  const toggleBoard = (board: HeatmapBoard) => {
    setFilters((current) => {
      const disabled = new Set(current.disabledBoards)
      if (disabled.has(board)) disabled.delete(board)
      else disabled.add(board)
      return { ...current, disabledBoards: [...disabled] }
    })
  }
  const restorePresetIndustries = () => {
    setFilters((current) => ({ ...current, preset: 'image', disabledIndustries: [], disabledMarketCapBuckets: [], disabledBoards: [] }))
    setIndustryExpanded(false)
  }
  const setAllIndustries = (checked: boolean) => {
    setFilters((current) => ({ ...current, preset: 'all', disabledIndustries: checked ? [] : industryOptions }))
    if (checked) setIndustryExpanded(true)
  }
  const invertIndustries = () => {
    setFilters((current) => {
      const disabled = new Set(current.disabledIndustries)
      return { ...current, preset: 'all', disabledIndustries: visibleIndustryUniverse.filter((industry) => !disabled.has(industry)) }
    })
  }

  return (
    <div className="market-heatmap">
      <div className="heatmap-summary-grid">
        <div><b>{filteredHeatmap.summary.advance_count}</b><span>上涨</span></div>
        <div><b>{filteredHeatmap.summary.flat_count}</b><span>平盘</span></div>
        <div><b>{filteredHeatmap.summary.decline_count}</b><span>下跌</span></div>
        <div><b>{filteredHeatmap.stock_count}</b><span>当前样本</span></div>
      </div>
      {nodes.length ? (
        <div className="heatmap-layout">
          <div
            className={`heatmap-canvas ${filters.industryIndexMode ? 'heatmap-canvas-industry-index' : ''} ${showIndustryTitles ? '' : 'heatmap-canvas-hide-industry-titles'}`}
            aria-label="市场热力图"
            ref={canvasRef}
            style={{
              height: `${canvasHeight}px`,
              minHeight: `${canvasHeight}px`,
              '--heatmap-mobile-height': `${canvasHeight}px`
            } as React.CSSProperties}
          >
            {industryTiles.map((industry) => (
              <div
                className={`heatmap-industry-tile heatmap-industry-tile-${industry.labelLevel}`}
                key={industry.industry}
                style={{
                  left: `${industry.x}%`,
                  top: `${industry.y}%`,
                  width: `${industry.width}%`,
                  height: `${industry.height}%`,
                  backgroundColor: filters.industryIndexMode ? heatmapTileColor(safeNumber(industry.changePct)) : undefined
                }}
                title={`${industry.industry} 展示 ${industry.stockCount} / 筛选 ${industry.totalStockCount} 只 ${formatPercent(industry.changePct)}% ${formatAmount(industry.turnoverAmount)}`}
              >
                <div className="heatmap-industry-label">
                  <strong>{industry.industry}</strong>
                  <span>{safeNumber(industry.changePct) > 0 ? '+' : ''}{formatPercent(industry.changePct)}%</span>
                  <small>{industry.stockCount}{industry.totalStockCount > industry.stockCount ? ` / ${industry.totalStockCount}` : ''} 只</small>
                </div>
                {!filters.industryIndexMode && industry.children.map((tile) => {
                  const labelLevel = heatmapTileLabelLevel(tile, industry, canvasSize)
                  return (
                    <div
                      className={`heatmap-stock-dot heatmap-stock-dot-${labelLevel}`}
                      data-label-level={labelLevel}
                      key={tile.node.code}
                      style={{
                        left: `${tile.x}%`,
                        top: `${tile.y}%`,
                        width: `${tile.width}%`,
                        height: `${tile.height}%`,
                        backgroundColor: heatmapTileColor(safeNumber(tile.node.change_pct))
                      }}
                      title={`${tile.node.name} ${tile.node.code} ${tile.node.industry}/${tile.node.sub_industry} ${tile.node.board} ${formatAmount(tile.node.market_cap_yi)} ${formatPercent(tile.node.change_pct)}% 成交额 ${formatAmount(tile.node.turnover_amount)}`}
                    >
                      {labelLevel !== 'hidden' && (
                        <span className="heatmap-stock-label">
                          <b>{tile.node.name}</b>
                          {labelLevel === 'full' && (
                            <small>{safeNumber(tile.node.change_pct) > 0 ? '+' : ''}{formatPercent(tile.node.change_pct)}%</small>
                          )}
                        </span>
                      )}
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="heatmap-empty-state">
          <b>当前筛选无结果</b>
          <span>请放宽行业、市值、板块条件，或点击默认行业图。</span>
        </div>
      )}
      <div className="heatmap-controls-bar">
        <div className="heatmap-controls-status">
          <strong>{filteredHeatmap.stock_count}</strong>
          <span>
            展示 / {uncappedFilteredHeatmap.stock_count} 筛选 · {filteredHeatmap.industry_count} / {displayHeatmap.industry_count} 大行业 · 单行业最多 {MAX_HEATMAP_STOCKS_PER_INDUSTRY} 只
          </span>
        </div>
        <button type="button" className="heatmap-controls-toggle" onClick={() => setControlsOpen((value) => !value)}>
          {controlsOpen ? '收起控制面板' : '展开控制面板'}
        </button>
      </div>
      <div className={`heatmap-controls-panel ${controlsOpen ? 'is-open' : 'is-hidden'}`}>
        {controlsSlot}
        <div className="heatmap-summary-grid heatmap-summary-grid-panel">
          <div><b>{filteredHeatmap.summary.advance_count}</b><span>上涨</span></div>
          <div><b>{filteredHeatmap.summary.flat_count}</b><span>平盘</span></div>
          <div><b>{filteredHeatmap.summary.decline_count}</b><span>下跌</span></div>
          <div><b>{filteredHeatmap.stock_count}</b><span>当前样本</span></div>
        </div>
        <div className="heatmap-filter-panel">
          <div className="heatmap-filter-head">
            <div>
              <b>热力图过滤</b>
              <span>当前 {filteredHeatmap.stock_count} / {displayHeatmap.stock_count} 只，{filteredHeatmap.industry_count} / {displayHeatmap.industry_count} 大行业</span>
            </div>
          </div>
          <div className="heatmap-filter-row">
            <strong>行业指数</strong>
            <label className="heatmap-check-chip">
              <input
                type="checkbox"
                checked={filters.industryIndexMode}
                onChange={() => setFilters((current) => ({ ...current, industryIndexMode: !current.industryIndexMode }))}
              />
              <span>{filters.industryIndexMode ? '开启' : '关闭'}</span>
            </label>
            <strong>市值</strong>
            {MARKET_CAP_BUCKETS.map((bucket) => (
              <label className={`heatmap-check-chip ${marketFiltersDisabled ? 'is-disabled' : ''}`} key={bucket.key}>
                <input
                  type="checkbox"
                  checked={!filters.disabledMarketCapBuckets.includes(bucket.key)}
                  disabled={marketFiltersDisabled}
                  onChange={() => toggleMarketCap(bucket.key)}
                />
                <span>{bucket.label}</span>
              </label>
            ))}
            <strong>板块</strong>
            {HEATMAP_BOARDS.map((board) => (
              <label className={`heatmap-check-chip ${marketFiltersDisabled ? 'is-disabled' : ''}`} key={board}>
                <input type="checkbox" checked={!filters.disabledBoards.includes(board)} disabled={marketFiltersDisabled} onChange={() => toggleBoard(board)} />
                <span>{board}</span>
              </label>
            ))}
            <strong>行业标题</strong>
            <label className="heatmap-check-chip">
              <input
                type="checkbox"
                checked={showIndustryTitles}
                onChange={() => setShowIndustryTitles((value) => !value)}
              />
              <span>{showIndustryTitles ? '显示' : '关闭'}</span>
            </label>
          </div>
          <div className="heatmap-filter-row heatmap-filter-row-industries">
            <strong>行业 {activeIndustryCount}/{industryOptions.length}</strong>
            <button type="button" onClick={() => setAllIndustries(true)}>全选</button>
            <button type="button" onClick={() => setAllIndustries(false)}>清空</button>
            <button type="button" onClick={invertIndustries}>反选</button>
            <button type="button" onClick={() => setIndustryExpanded((value) => !value)}>{industryExpanded ? '收起行业' : '展开行业'}</button>
            <button type="button" onClick={restorePresetIndustries}>默认行业图</button>
          </div>
        <div className={`heatmap-industry-filter-list ${industryExpanded ? 'is-expanded' : ''}`}>
          {visibleIndustryOptions.map((industry) => (
              <label className="heatmap-check-chip" key={industry}>
                <input
                  type="checkbox"
                  checked={!filters.disabledIndustries.includes(industry)}
                  onChange={() => toggleIndustry(industry)}
                />
                <span>{industry}</span>
              </label>
            ))}
        </div>
      </div>
      </div>
      <div className="heatmap-scale">
        <span>本日复盘：</span>
        {[-4, -3, -2, -1, 0, 1, 2, 3, 4].map((value) => (
          <b key={value} style={{ backgroundColor: heatmapTileColor(value) }}>{value > 0 ? `+${value}%` : `${value}%`}</b>
        ))}
      </div>
    </div>
  )
}

type EmotionWindow = '20' | '60' | '120' | 'halfYear' | 'oneYear'
type EmotionThresholds = {
  risk: number
  opportunity: number
}
const EMOTION_BOARD_ORDER = ['shanghai', 'chinext', 'star50']
const EMOTION_WINDOW_OPTIONS: { value: EmotionWindow; label: string; days: number }[] = [
  { value: '20', label: '近 20', days: 20 },
  { value: '60', label: '近 60', days: 60 },
  { value: '120', label: '近 120', days: 120 },
  { value: 'halfYear', label: '近半年', days: 126 },
  { value: 'oneYear', label: '近一年', days: 252 }
]

function emotionWindowDays(windowSize: EmotionWindow) {
  return EMOTION_WINDOW_OPTIONS.find((item) => item.value === windowSize)?.days || 120
}

function isLongEmotionWindow(windowSize: EmotionWindow) {
  return windowSize === 'halfYear' || windowSize === 'oneYear'
}

function formatMonthDay(dateText: string) {
  const [, month, day] = dateText.split('-')
  return `${Number(month || 0)}.${Number(day || 0)}`
}

function formatEmotionUpdatedAt(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}

function emotionBarColor(point: EmotionTimelinePoint) {
  return emotionScoreColor(point.score)
}

function emotionLineGradientStops(points: EmotionTimelinePoint[]) {
  if (points.length === 0) return []
  const stops: { offset: number; color: string }[] = [
    { offset: 0, color: emotionScoreColor(points[0].score) }
  ]
  for (let index = 1; index < points.length; index += 1) {
    const previousScore = Math.max(0, Math.min(100, points[index - 1].score))
    const score = Math.max(0, Math.min(100, points[index].score))
    const previousWarm = previousScore >= 50
    const warm = score >= 50
    if (previousWarm !== warm && score !== previousScore) {
      const crossingRatio = (50 - previousScore) / (score - previousScore)
      const crossingOffset = ((index - 1 + crossingRatio) / Math.max(points.length - 1, 1)) * 100
      const coolBoundary = emotionScoreColor(49.999)
      const warmBoundary = emotionScoreColor(50)
      stops.push(
        { offset: crossingOffset, color: previousWarm ? warmBoundary : coolBoundary },
        { offset: crossingOffset, color: previousWarm ? coolBoundary : warmBoundary }
      )
    }
    stops.push({
      offset: (index / Math.max(points.length - 1, 1)) * 100,
      color: emotionScoreColor(score)
    })
  }
  return stops
}

function emotionMoodText(score: number) {
  if (score >= 75) return '过热'
  if (score >= 60) return '强势'
  if (score >= 50) return '修复'
  if (score >= 30) return '分歧'
  return '冰点'
}

function emotionDirectionStage(direction?: string) {
  if (direction === '上涨') return '升温'
  if (direction === '下降') return '降温'
  if (direction === '不动') return '震荡'
  return '数据不足'
}

function emotionBarHeight(score: number) {
  return `${emotionVisualPosition(score)}%`
}

function averageScores(points: EmotionTimelinePoint[]) {
  if (points.length === 0) return 0
  return Math.round(points.reduce((sum, point) => sum + Math.max(0, Math.min(100, point.score)), 0) / points.length)
}

function emotionPercentile(values: number[], percentile: number) {
  if (values.length === 0) return 0
  const sorted = values.map((value) => Math.max(0, Math.min(100, value))).sort((left, right) => left - right)
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil(sorted.length * percentile) - 1))
  return Math.round(sorted[index])
}

function collectExtremeWindow(points: EmotionTimelinePoint[], targetScore: number) {
  const selected = new Map<string, EmotionTimelinePoint>()
  points.forEach((point, index) => {
    if (point.score !== targetScore) return
    const start = Math.max(index - 5, 0)
    const end = Math.min(index + 5, points.length - 1)
    for (let cursor = start; cursor <= end; cursor += 1) {
      selected.set(`${points[cursor].date}-${cursor}`, points[cursor])
    }
  })
  return [...selected.values()]
}

function emotionVisualPosition(value: number) {
  const score = Math.max(0, Math.min(100, value))
  if (score <= 30) return (score / 30) * 22
  if (score <= 70) return 22 + ((score - 30) / 40) * 56
  return 78 + ((score - 70) / 30) * 22
}

function buildEmotionThresholds(points: EmotionTimelinePoint[]): EmotionThresholds | undefined {
  const recent = points.slice(-365)
  if (recent.length === 0) return undefined
  const scores = recent.map((point) => point.score)
  const highest = Math.max(...scores)
  const lowest = Math.min(...scores)
  const coldTail = emotionPercentile(scores, 0.1)
  const opportunity = Math.round(lowest * 0.45 + coldTail * 0.55)
  return {
    risk: averageScores(collectExtremeWindow(recent, highest)),
    opportunity: Math.min(Math.max(opportunity, 20), 38)
  }
}

function EmotionTimelineChart({
  points,
  thresholdPoints,
  compact = false,
  mode = 'bar'
}: {
  points: EmotionTimelinePoint[]
  thresholdPoints?: EmotionTimelinePoint[]
  compact?: boolean
  mode?: 'bar' | 'line'
}) {
  const emotionGradientId = useId().replace(/:/g, '')
  const latest = points[points.length - 1]
  const strongest = points.reduce<EmotionTimelinePoint | undefined>((best, point) => (!best || point.score > best.score ? point : best), undefined)
  const weakest = points.reduce<EmotionTimelinePoint | undefined>((best, point) => (!best || point.score < best.score ? point : best), undefined)
  const useLine = mode === 'line'
  const isDense = points.length > 120
  const isUltraDense = points.length > 220
  const labelStep = Math.max(Math.ceil(points.length / (useLine ? (compact ? 5 : 7) : isDense ? (compact ? 6 : 8) : compact ? 8 : 10)), 1)
  const scoreLabelStep = Math.max(Math.ceil(points.length / (compact ? 5 : 7)), 1)
  const thresholds = buildEmotionThresholds(thresholdPoints || points)
  const minPointWidth = compact ? (isDense ? 5 : 6) : isUltraDense ? 7 : isDense ? 8 : 10
  const chartMinWidth = useLine ? 720 : Math.max(points.length * minPointWidth, 720)
  const linePoints = useLine
    ? points
        .map((point, index) => {
          const x = points.length === 1 ? 50 : (index / (points.length - 1)) * 100
          const y = 100 - emotionVisualPosition(point.score)
          return `${x.toFixed(2)},${y.toFixed(2)}`
        })
        .join(' ')
    : ''
  const areaPoints = linePoints ? `0,100 ${linePoints} 100,100` : ''
  const lineGradientStops = useMemo(() => emotionLineGradientStops(points), [points])

  return (
    <div className={`emotion-visual-shell ${compact ? 'emotion-visual-compact' : ''} ${useLine ? 'emotion-visual-line' : ''} ${isDense ? 'emotion-visual-dense' : ''} ${isUltraDense ? 'emotion-visual-ultra-dense' : ''}`}>
      <div className="emotion-scale-card">
        <b>极热</b>
        <b>中区放大</b>
        <b>极冷</b>
      </div>
      <div className="emotion-timeline-wrap">
        <div className="emotion-axis-label emotion-axis-label-top">100</div>
        <div className="emotion-axis-label emotion-axis-label-bottom">0</div>
        <div className="emotion-line emotion-line-hot" />
        <div className="emotion-line emotion-line-cold" />
        <div className="emotion-bars" style={{ gridTemplateColumns: useLine ? undefined : `repeat(${points.length}, minmax(${isDense ? 3 : 4}px, 1fr))`, minWidth: `${chartMinWidth}px` }}>
          {thresholds && (
            <div className="emotion-threshold-layer">
              <div className="emotion-threshold-line emotion-threshold-risk" style={{ bottom: `${emotionVisualPosition(thresholds.risk)}%` }}>
                <span>风险线 {thresholds.risk}</span>
              </div>
              <div className="emotion-threshold-line emotion-threshold-opportunity" style={{ bottom: `${emotionVisualPosition(thresholds.opportunity)}%` }}>
                <span>机遇线 {thresholds.opportunity}</span>
              </div>
            </div>
          )}
          {useLine ? (
            <>
              <svg className="emotion-line-chart" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                <defs>
                  <linearGradient id={emotionGradientId} x1="0%" y1="0%" x2="100%" y2="0%">
                    {lineGradientStops.map((stop, index) => (
                      <stop offset={`${stop.offset}%`} stopColor={stop.color} key={`${stop.offset}-${stop.color}-${index}`} />
                    ))}
                  </linearGradient>
                </defs>
                {areaPoints && <polygon className="emotion-line-area" points={areaPoints} style={{ fill: `url(#${emotionGradientId})` }} />}
                {linePoints && <polyline className="emotion-line-stroke" points={linePoints} style={{ stroke: `url(#${emotionGradientId})` }} />}
              </svg>
              <div className="emotion-line-markers">
                {points.map((point, index) => {
                  const score = Math.max(0, Math.min(100, point.score))
                  const x = points.length === 1 ? 50 : (index / (points.length - 1)) * 100
                  const isLatest = index === points.length - 1
                  const isExtreme = strongest?.date === point.date || weakest?.date === point.date
                  if (!isLatest && !isExtreme) return null
                  return (
                    <div
                      className={`emotion-line-marker ${isLatest ? 'is-latest' : ''} ${isExtreme ? 'is-extreme' : ''}`}
                      key={`${point.date}-${index}`}
                      style={{ left: `${x}%`, bottom: `${emotionVisualPosition(score)}%`, color: emotionBarColor(point) }}
                      title={`${point.date} 鎯呯华 ${score} ${point.level}锛汚R ${point.ar ?? '-'} / BR ${point.br ?? '-'} / N=${point.period ?? '-'}锛涙潵婧?${point.source || '-'}`}
                    >
                      <span>{score}</span>
                    </div>
                  )
                })}
              </div>
              <div className="emotion-line-date-labels">
                {points.map((point, index) => {
                  const x = points.length === 1 ? 50 : (index / (points.length - 1)) * 100
                  const showDateLabel = index === 0 || index === points.length - 1 || index % labelStep === 0
                  return showDateLabel ? (
                    <span style={{ left: `${x}%` }} key={`${point.date}-${index}`}>
                      {formatMonthDay(point.date)}
                    </span>
                  ) : null
                })}
              </div>
            </>
          ) : points.map((point, index) => {
            const score = Math.max(0, Math.min(100, point.score))
            const height = emotionBarHeight(score)
            const color = emotionBarColor(point)
            const isLatest = index === points.length - 1
            const isExtreme = strongest?.date === point.date || weakest?.date === point.date
            const showDateLabel = isLatest || index === 0 || index % labelStep === 0
            const showScoreLabel = isLatest || (!isDense && isExtreme) || (!isDense && index % scoreLabelStep === 0)
            return (
              <div
                className={`emotion-day ${index === 0 ? 'is-first' : ''} ${index === points.length - 1 ? 'is-last' : ''} ${isLatest ? 'is-latest' : ''} ${isExtreme ? 'is-extreme' : ''}`}
                key={point.date}
                title={`${point.date} 情绪 ${score} ${point.level}；AR ${point.ar ?? '-'} / BR ${point.br ?? '-'} / N=${point.period ?? '-'}；来源 ${point.source || '-'}`}
              >
                <div className={`emotion-bar-track ${score >= 50 ? 'is-warm' : 'is-cool'}`} style={{ color }}>
                  <div className="emotion-bar" style={{ height, backgroundColor: color }}>
                    {showScoreLabel && <b>{score}</b>}
                  </div>
                </div>
                <div className="emotion-date-label">{showDateLabel ? formatMonthDay(point.date) : ''}</div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

function EmotionBoardTimeline({ board, windowSize, trend }: { board: EmotionBoardSnapshot; windowSize: EmotionWindow; trend?: EmotionTrendStage }) {
  const boardPoints = board.timeline.slice(-emotionWindowDays(windowSize))
  const useLine = isLongEmotionWindow(windowSize)
  const latest = boardPoints[boardPoints.length - 1]
  const previous = boardPoints[boardPoints.length - 2]
  const delta = latest && previous ? latest.score - previous.score : undefined
  const componentTrend = trend?.components.find((component) => component.index_id === board.index_id)

  return (
    <div className="emotion-board-timeline">
      <div className="emotion-board-title-row">
        <div>
          <b>{board.index_label}</b>
          <span>{board.index_name} · {board.index_code}</span>
        </div>
        <div className="emotion-board-current">
          <strong>{latest ? latest.score : '-'}</strong>
          <span>{latest ? `${latest.level || emotionMoodText(latest.score)} · ${emotionDirectionStage(componentTrend?.direction)}` : '无数据'}</span>
          <small>{delta === undefined ? '变化 -' : `变化 ${delta >= 0 ? '+' : ''}${delta}`} · {latest?.date || '-'}</small>
        </div>
      </div>
      {boardPoints.length > 0 ? (
        <EmotionTimelineChart points={boardPoints} thresholdPoints={board.timeline} compact mode={useLine ? 'line' : 'bar'} />
      ) : (
        <div className="heatmap-empty-state">
          <b>{board.index_label} 暂无情绪快照</b>
          <span>等待该指数历史数据刷新。</span>
        </div>
      )}
    </div>
  )
}

function EmotionTimeline({ active }: { active: boolean }) {
  const [emotionRefreshKey, setEmotionRefreshKey] = useState(0)
  const refreshSettings = useApi<HomepageRefreshSettings>(HOMEPAGE_REFRESH_SETTINGS_PATH)
  const compositeEmotion = useApi<EmotionTimelinePoint[]>(`/api/emotion/composite-timeline?refresh_key=${emotionRefreshKey}`)
  const emotionBoards = useApi<EmotionBoardSnapshot[]>(`/api/emotion/boards?limit=365&refresh_key=${emotionRefreshKey}`)
  const emotionTrend = useApi<EmotionTrendStage>(`/api/emotion/trend-stage?refresh_key=${emotionRefreshKey}`)
  const [windowSize, setWindowSize] = useState<EmotionWindow>('120')
  const emotionPollSeconds = Math.max(5, Number(refreshSettings.data?.emotion_seconds || DEFAULT_HOMEPAGE_REFRESH.emotion_seconds))
  const compositePoints = useMemo(
    () => (compositeEmotion.data || []).filter((point) => point.index_id === 'composite-arbr'),
    [compositeEmotion.data]
  )
  const orderedEmotionBoards = useMemo(() => {
    const boards = emotionBoards.data || []
    return EMOTION_BOARD_ORDER
      .map((indexId) => boards.find((board) => board.index_id === indexId))
      .filter((board): board is EmotionBoardSnapshot => Boolean(board))
  }, [emotionBoards.data])
  const points = useMemo(() => {
    const data = compositePoints
    return data.slice(-emotionWindowDays(windowSize))
  }, [compositePoints, windowSize])
  const useLineChart = isLongEmotionWindow(windowSize)
  const latest = points[points.length - 1]
  const previous = points[points.length - 2]
  const hotCount = points.filter((point) => point.score >= 75).length
  const coldCount = points.filter((point) => point.score < 30).length
  const aboveCount = points.filter((point) => point.score >= 50).length
  const belowCount = Math.max(points.length - aboveCount, 0)
  const averageScore = points.length > 0 ? Math.round(points.reduce((sum, point) => sum + point.score, 0) / points.length) : 0
  const latestDelta = latest && previous ? latest.score - previous.score : 0

  useEffect(() => {
    if (!active) return undefined
    const timer = window.setInterval(() => setEmotionRefreshKey((current) => current + 1), emotionPollSeconds * 1000)
    const refreshOnFocus = () => {
      if (document.visibilityState === 'visible') setEmotionRefreshKey((current) => current + 1)
    }
    window.addEventListener('focus', refreshOnFocus)
    document.addEventListener('visibilitychange', refreshOnFocus)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refreshOnFocus)
      document.removeEventListener('visibilitychange', refreshOnFocus)
    }
  }, [active, emotionPollSeconds])

  if (!compositeEmotion.data) return <LoadingBlock error={compositeEmotion.error} />

  return (
    <Section title="情绪值时间轴" tone="white emotion-page" showTitle={false}>
      <div className="emotion-page-head">
        <div className="emotion-window-control" role="group" aria-label="情绪值时间范围">
          {EMOTION_WINDOW_OPTIONS.map((item) => (
            <button type="button" className={windowSize === item.value ? 'active' : ''} onClick={() => setWindowSize(item.value)} key={item.value}>
              {item.label}
            </button>
          ))}
        </div>
      </div>
      <div className="emotion-summary-row">
        <div className="emotion-metrics-row">
          <div><span>样本</span><b>{points.length}</b></div>
          <div><span>均值</span><b>{points.length ? averageScore : '-'}</b><small>{aboveCount} 天在 50 上方 / {belowCount} 天在 50 下方</small></div>
          <div><span>最新变化</span><b>{latest && previous ? `${latestDelta >= 0 ? '+' : ''}${latestDelta}` : '-'}</b><small>{latest ? `${latest.date} ${latest.level || emotionMoodText(latest.score)}` : '无数据'}</small></div>
          <div><span>极端区</span><b>{hotCount}/{coldCount}</b><small>热区 / 冰点</small></div>
        </div>
        {latest && (
          <div className="emotion-current-read">
            <strong>{latest.score}</strong>
            <span>{latest.level || emotionMoodText(latest.score)} · {emotionTrend.data?.stage || '数据不足'}</span>
            {latest.date < new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }) && <small>历史快照 · 已过期，等待最新行情</small>}
            <small>{latest.date}{latest.refresh_slot ? ` ${latest.refresh_slot}` : ''}{latest.updated_at ? ` 更新 ${formatEmotionUpdatedAt(latest.updated_at)}` : ''}</small>
          </div>
        )}
      </div>
      {points.length > 0 ? (
        <EmotionTimelineChart points={points} thresholdPoints={compositePoints} mode={useLineChart ? 'line' : 'bar'} />
      ) : (
        <div className="heatmap-empty-state">
          <b>暂无综合情绪快照</b>
          <span>需要上证、创业板和科创板三个 ARBR 时间轴存在同日数据。</span>
        </div>
      )}
      {orderedEmotionBoards.length > 0 && (
        <div className="emotion-board-stack">
          {orderedEmotionBoards.map((board) => (
            <EmotionBoardTimeline board={board} windowSize={windowSize} trend={emotionTrend.data} key={board.index_id} />
          ))}
        </div>
      )}
      {orderedEmotionBoards.length === 0 && emotionBoards.error && (
        <div className="heatmap-empty-state">
          <b>暂无板块情绪快照</b>
          <span>{emotionBoards.error}</span>
        </div>
      )}
    </Section>
  )
}

function MarketDesk({ active }: { active: boolean }) {
  const heatmapRequestInFlightRef = useRef(false)
  const lastHeatmapRefreshAtRef = useRef(0)
  const [heatmapState, setHeatmapState] = useState<LoadState<MarketHeatmap>>(() => {
    const cached = getCachedApiData<MarketHeatmap>('/api/realtime/heatmap')
    return cached ? { data: cached } : {}
  })
  const [replayDates, setReplayDates] = useState<string[]>([])
  const [replayTimeline, setReplayTimeline] = useState<HeatmapReplayPoint[]>([])
  const [selectedReplayDate, setSelectedReplayDate] = useState('')
  const [selectedReplayIndex, setSelectedReplayIndex] = useState(0)
  const [replayMode, setReplayMode] = useState(false)
  const [isPlayingReplay, setIsPlayingReplay] = useState(false)

  const loadRealtimeHeatmap = useCallback(async (force = false) => {
    const now = Date.now()
    if (heatmapRequestInFlightRef.current) return
    if (force && now - lastHeatmapRefreshAtRef.current < 15000) return
    heatmapRequestInFlightRef.current = true
    setIsPlayingReplay(false)
    setReplayMode(false)
    setSelectedReplayDate('')
    setSelectedReplayIndex(0)
    setReplayTimeline([])
    setHeatmapState((current) => current.data ? current : {})
    try {
      const data = await apiGet<MarketHeatmap>(force ? `/api/realtime/heatmap?refresh_key=${Date.now()}` : '/api/realtime/heatmap', {
        force,
        maxAgeMs: PAGE_CACHE_MAX_AGE_MS
      })
      setHeatmapState({ data })
      lastHeatmapRefreshAtRef.current = Date.now()
      apiGet<string[]>('/api/heatmap/replay/dates')
        .then(setReplayDates)
        .catch(() => setReplayDates([]))
    } catch (error) {
      setHeatmapState((current) => ({ ...current, error: error instanceof Error ? error.message : String(error) }))
    } finally {
      heatmapRequestInFlightRef.current = false
    }
  }, [])

  const loadReplayTimeline = async (date: string) => {
    setSelectedReplayDate(date)
    setSelectedReplayIndex(0)
    setIsPlayingReplay(false)
    if (!date) {
      setReplayTimeline([])
      return
    }
    try {
      const timeline = await apiGet<HeatmapReplayPoint[]>(`/api/heatmap/replay/timeline?date=${encodeURIComponent(date)}`)
      setReplayTimeline(timeline)
      if (timeline.length > 0) {
        const lastIndex = timeline.length - 1
        setSelectedReplayIndex(lastIndex)
        await loadReplaySnapshot(date, timeline[lastIndex].time)
      }
    } catch (error) {
      setHeatmapState((current) => ({ ...current, error: error instanceof Error ? error.message : String(error) }))
    }
  }

  const loadReplaySnapshot = async (date: string, time: string) => {
    if (!date || !time) return
    setReplayMode(true)
    setHeatmapState((current) => ({ data: current.data }))
    try {
      const data = await apiGet<MarketHeatmap>(`/api/heatmap/replay/snapshot?date=${encodeURIComponent(date)}&time=${encodeURIComponent(time)}`)
      setHeatmapState({ data })
    } catch (error) {
      setHeatmapState({ error: error instanceof Error ? error.message : String(error) })
    }
  }

  const selectReplayIndex = (index: number) => {
    if (!selectedReplayDate || replayTimeline.length === 0) return
    const safeIndex = Math.min(Math.max(index, 0), replayTimeline.length - 1)
    setSelectedReplayIndex(safeIndex)
    void loadReplaySnapshot(selectedReplayDate, replayTimeline[safeIndex].time)
  }

  useEffect(() => {
    if (!active) return
    void loadRealtimeHeatmap(false)
    apiGet<string[]>('/api/heatmap/replay/dates')
      .then(setReplayDates)
      .catch(() => setReplayDates([]))
  }, [active, loadRealtimeHeatmap])

  useEffect(() => {
    if (!active || replayMode) return
    const timer = window.setInterval(() => {
      void loadRealtimeHeatmap(true)
    }, 60000)
    const refreshOnFocus = () => {
      if (document.visibilityState === 'visible') void loadRealtimeHeatmap(true)
    }
    window.addEventListener('focus', refreshOnFocus)
    document.addEventListener('visibilitychange', refreshOnFocus)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refreshOnFocus)
      document.removeEventListener('visibilitychange', refreshOnFocus)
    }
  }, [active, loadRealtimeHeatmap, replayMode])

  useEffect(() => {
    if (!isPlayingReplay || replayTimeline.length === 0) return
    const timer = window.setInterval(() => {
      setSelectedReplayIndex((current) => {
        const next = current >= replayTimeline.length - 1 ? 0 : current + 1
        const point = replayTimeline[next]
        if (selectedReplayDate && point) {
          void loadReplaySnapshot(selectedReplayDate, point.time)
        }
        return next
      })
    }, 1000)
    return () => window.clearInterval(timer)
  }, [isPlayingReplay, replayTimeline, selectedReplayDate])

  const selectedReplayPoint = replayTimeline[selectedReplayIndex]
  return (
    <div className="market-desk-stack">
      <Section title="热力图" tone="orange" showTitle={false} className="heatmap-section">
        <div className="heatmap-replay-panel">
          <div className="heatmap-replay-controls">
            <label>
              <span>日期</span>
              <select value={selectedReplayDate} onChange={(event) => void loadReplayTimeline(event.target.value)}>
                <option value="">选择回放日期</option>
                {replayDates.map((date) => (
                  <option value={date} key={date}>{date}</option>
                ))}
              </select>
            </label>
            <button type="button" disabled={replayTimeline.length === 0} onClick={() => selectReplayIndex(selectedReplayIndex - 1)}>上一帧</button>
            <button type="button" disabled={replayTimeline.length === 0} onClick={() => setIsPlayingReplay((value) => !value)}>
              {isPlayingReplay ? '暂停' : '播放'}
            </button>
            <button type="button" disabled={replayTimeline.length === 0} onClick={() => selectReplayIndex(selectedReplayIndex + 1)}>下一帧</button>
            <input
              type="range"
              min="0"
              max={Math.max(replayTimeline.length - 1, 0)}
              value={selectedReplayIndex}
              disabled={replayTimeline.length === 0}
              onChange={(event) => selectReplayIndex(Number(event.target.value))}
            />
            <button type="button" onClick={() => void loadRealtimeHeatmap(true)}>刷新实时</button>
            <span>
              {replayMode && selectedReplayPoint
                ? `${selectedReplayPoint.label} · ${selectedReplayPoint.stock_count} 只 · ${selectedReplayPoint.advance_count}/${selectedReplayPoint.decline_count}`
                : heatmapState.data
                  ? `实时 · ${new Date(heatmapState.data.updated_at).toLocaleTimeString('zh-CN', { hour12: false })} · ${heatmapState.data.stock_count} 只`
                  : '等待实时快照'}
            </span>
          </div>
        </div>
        {heatmapState.data ? (
          <MarketHeatmapView
            heatmap={heatmapState.data}
            controlsSlot={(
              <div className="heatmap-replay-panel heatmap-replay-panel-inline">
                <div className="heatmap-replay-controls">
                  <label>
                    <span>日期</span>
                    <select value={selectedReplayDate} onChange={(event) => void loadReplayTimeline(event.target.value)}>
                      <option value="">选择回放日期</option>
                      {replayDates.map((date) => (
                        <option value={date} key={date}>{date}</option>
                      ))}
                    </select>
                  </label>
                  <button type="button" disabled={replayTimeline.length === 0} onClick={() => selectReplayIndex(selectedReplayIndex - 1)}>上一帧</button>
                  <button type="button" disabled={replayTimeline.length === 0} onClick={() => setIsPlayingReplay((value) => !value)}>
                    {isPlayingReplay ? '暂停' : '播放'}
                  </button>
                  <button type="button" disabled={replayTimeline.length === 0} onClick={() => selectReplayIndex(selectedReplayIndex + 1)}>下一帧</button>
                  <input
                    type="range"
                    min="0"
                    max={Math.max(replayTimeline.length - 1, 0)}
                    value={selectedReplayIndex}
                    disabled={replayTimeline.length === 0}
                    onChange={(event) => selectReplayIndex(Number(event.target.value))}
                  />
                  <button type="button" onClick={() => void loadRealtimeHeatmap(true)}>刷新实时</button>
                  <span>
                    {replayMode && selectedReplayPoint
                      ? `${selectedReplayPoint.label} · ${selectedReplayPoint.stock_count} 只 · ${selectedReplayPoint.advance_count}/${selectedReplayPoint.decline_count}`
                      : `实时 · ${new Date(heatmapState.data.updated_at).toLocaleTimeString('zh-CN', { hour12: false })} · ${heatmapState.data.stock_count} 只`}
                  </span>
                </div>
              </div>
            )}
          />
        ) : <LoadingBlock error={heatmapState.error} />}
      </Section>
    </div>
  )
}

type CapitalFlowCategory = 'industry' | 'subindustry'

const CAPITAL_FLOW_COLORS_IN = ['#dc2626', '#ef4444', '#f97316', '#ea580c', '#b91c1c', '#e11d48', '#be123c', '#c2410c', '#fb7185', '#f59e0b']
const CAPITAL_FLOW_COLORS_OUT = ['#059669', '#0d9488', '#16a34a', '#0891b2', '#047857', '#14b8a6', '#22c55e', '#0284c7', '#15803d', '#0f766e']
const CAPITAL_FLOW_STOCK_SORT_OPTIONS = [
  { key: 'stock_120d', label: '120日' },
  { key: 'stock_60d', label: '60日' },
  { key: 'stock_20d', label: '20日' },
  { key: 'stock_10d', label: '10日' },
  { key: 'stock_5d', label: '5日' },
] as const
type CapitalFlowStockSortKey = typeof CAPITAL_FLOW_STOCK_SORT_OPTIONS[number]['key']
type CapitalFlowStockSortDirection = 'asc' | 'desc'
const CAPITAL_FLOW_AXIS_LABELS: Record<number, string> = {
  0: '9:30',
  30: '10:00',
  60: '10:30',
  90: '11:00',
  120: '11:30',
  150: '13:30',
  180: '14:00',
  210: '14:30',
  240: '15:00'
}

function capitalFlowTradingMinute(value: string | Date) {
  const moment = value instanceof Date ? value : new Date(value)
  const minuteOfDay = moment.getHours() * 60 + moment.getMinutes() + moment.getSeconds() / 60 + moment.getMilliseconds() / 60000
  if (minuteOfDay <= 570) return 0
  if (minuteOfDay <= 690) return minuteOfDay - 570
  if (minuteOfDay < 780) return 120
  if (minuteOfDay <= 900) return minuteOfDay - 660
  return 240
}

function capitalFlowDefaultCodes(rows: CapitalFlowBoardPoint[]) {
  const ranked = [...rows].sort((left, right) => safeNumber(right.main_net_inflow, Number.NEGATIVE_INFINITY) - safeNumber(left.main_net_inflow, Number.NEGATIVE_INFINITY))
  return Array.from(new Set([...ranked.slice(0, 10), ...ranked.slice(-10).reverse()].map((item) => item.code))).slice(0, 20)
}

function normalizeCapitalFlowSelectedCodes(codes: string[]) {
  return Array.from(new Set(codes.filter(Boolean))).slice(0, 20)
}

function formatCapitalFlow(value: unknown, digits = 1) {
  if (value === null || value === undefined || value === '') return '--'
  const amount = safeNumber(value, Number.NaN)
  if (!Number.isFinite(amount)) return '--'
  const yi = amount / 100000000
  return `${yi > 0 ? '+' : ''}${yi.toFixed(digits)}亿`
}

function getCapitalFlowStockColumnCount() {
  if (typeof window === 'undefined') return 2
  if (window.innerWidth >= 1680) return 3
  if (window.innerWidth >= 1180) return 2
  return 1
}

function CapitalFlowDesk({ active }: { active: boolean }) {
  const initialLatest = getCachedApiData<CapitalFlowLatest>('/api/capital-flow/latest?category=industry')
  const initialCodes = capitalFlowDefaultCodes(initialLatest?.rows || [])
  const chartElementRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<EChartsType | null>(null)
  const selectedCodesRef = useRef<string[]>(initialCodes)
  const historyRequestIdRef = useRef(0)
  const historyInflightRef = useRef(new Map<string, Promise<CapitalFlowHistory | undefined>>())
  const stockInflightRef = useRef(new Map<string, Promise<CapitalFlowStock>>())
  const [category, setCategory] = useState<CapitalFlowCategory>('industry')
  const [settings, setSettings] = useState<CapitalFlowSettings | undefined>(() => getCachedApiData<CapitalFlowSettings>('/api/settings/capital-flow'))
  const [intervalDraft, setIntervalDraft] = useState(() => String(getCachedApiData<CapitalFlowSettings>('/api/settings/capital-flow')?.refresh_interval_seconds || 30))
  const [dates, setDates] = useState<string[]>(() => getCachedApiData<string[]>('/api/capital-flow/dates') || [])
  const [selectedDate, setSelectedDate] = useState(initialLatest?.trading_date || '')
  const [latest, setLatest] = useState<CapitalFlowLatest | undefined>(initialLatest)
  const [history, setHistory] = useState<CapitalFlowHistory>()
  const [stockState, setStockState] = useState<CapitalFlowStock>()
  const [selectedCodes, setSelectedCodes] = useState<string[]>(initialCodes)
  const [snapshotIndex, setSnapshotIndex] = useState(0)
  const [snapshot, setSnapshot] = useState<CapitalFlowLatest>()
  const [isLive, setIsLive] = useState(true)
  const [searchText, setSearchText] = useState('')
  const [hoveredBoardCode, setHoveredBoardCode] = useState('')
  const [stockSortKey, setStockSortKey] = useState<CapitalFlowStockSortKey>('stock_5d')
  const [stockSortDirection, setStockSortDirection] = useState<CapitalFlowStockSortDirection>('asc')
  const [stockColumnCount, setStockColumnCount] = useState(getCapitalFlowStockColumnCount)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const loadedCategoryRef = useRef<CapitalFlowCategory | null>(null)

  useEffect(() => {
    selectedCodesRef.current = selectedCodes
  }, [selectedCodes])

  useEffect(() => {
    const updateColumnCount = () => setStockColumnCount(getCapitalFlowStockColumnCount())
    updateColumnCount()
    window.addEventListener('resize', updateColumnCount)
    return () => window.removeEventListener('resize', updateColumnCount)
  }, [])

  const switchCategory = useCallback((nextCategory: CapitalFlowCategory) => {
    if (nextCategory === category) return
    setCategory(nextCategory)
    setIsLive(true)
    setLatest(undefined)
    setHistory(undefined)
    setStockState(undefined)
    setSnapshot(undefined)
    setSnapshotIndex(0)
    setSelectedCodes([])
    selectedCodesRef.current = []
    setHoveredBoardCode('')
    setError('')
  }, [category])

  const loadSettings = useCallback(async (force = false) => {
    const next = await apiGet<CapitalFlowSettings>('/api/settings/capital-flow', { force, maxAgeMs: PAGE_CACHE_MAX_AGE_MS })
    setSettings(next)
    setIntervalDraft(String(next.refresh_interval_seconds))
    return next
  }, [])

  const loadDates = useCallback(async (force = false) => {
    const next = await apiGet<string[]>('/api/capital-flow/dates', { force, maxAgeMs: PAGE_CACHE_MAX_AGE_MS })
    setDates(next)
    return next
  }, [])

  const loadLatest = useCallback(async (resetSelection = false, force = false) => {
    const next = await apiGet<CapitalFlowLatest>(`/api/capital-flow/latest?category=${category}`, { force, maxAgeMs: PAGE_CACHE_MAX_AGE_MS })
    setLatest(next)
    if (next.trading_date && isLive) setSelectedDate(next.trading_date)
    if (resetSelection || selectedCodesRef.current.length === 0) {
      const codes = capitalFlowDefaultCodes(next.rows)
      selectedCodesRef.current = codes
      setSelectedCodes(codes)
    }
    return next
  }, [category, isLive])

  const loadStock = useCallback(async (dateValue = '', force = false) => {
    const dateQuery = dateValue ? `&date=${encodeURIComponent(dateValue)}` : ''
    const requestKey = `${category}|${dateValue || 'latest'}`
    const existing = stockInflightRef.current.get(requestKey)
    if (existing) return existing
    const request = apiGet<CapitalFlowStock>(`/api/capital-flow/stock?category=${category}${dateQuery}&window_days=120&limit=200`, { force, maxAgeMs: PAGE_CACHE_MAX_AGE_MS })
      .then((next) => {
        setStockState(next)
        return next
      })
      .finally(() => stockInflightRef.current.delete(requestKey))
    stockInflightRef.current.set(requestKey, request)
    return request
  }, [category])

  const loadHistory = useCallback(async (dateValue: string, codes: string[], syncSelection = true, liveMode = isLive, force = false) => {
    if (!dateValue) return undefined
    const safeCodes = normalizeCapitalFlowSelectedCodes(codes)
    const requestKey = `${category}|${dateValue}|${safeCodes.join(',')}|${syncSelection ? 'sync' : 'keep'}|${liveMode ? 'live' : 'snapshot'}`
    const existing = historyInflightRef.current.get(requestKey)
    if (existing) return existing
    const requestId = historyRequestIdRef.current + 1
    historyRequestIdRef.current = requestId
    const codeQuery = safeCodes.length ? `&board_codes=${encodeURIComponent(safeCodes.join(','))}` : ''
    const request = apiGet<CapitalFlowHistory>(
      `/api/capital-flow/history?date=${encodeURIComponent(dateValue)}&category=${category}${codeQuery}`,
      { force, maxAgeMs: PAGE_CACHE_MAX_AGE_MS }
    )
    historyInflightRef.current.set(requestKey, request)
    const next = await request.finally(() => historyInflightRef.current.delete(requestKey))
    if (requestId !== historyRequestIdRef.current) return next
    setHistory(next)
    if (syncSelection && next.selected_codes.join(',') !== safeCodes.join(',')) {
      selectedCodesRef.current = next.selected_codes
      setSelectedCodes(next.selected_codes)
    }
    const lastIndex = Math.max(next.snapshot_times.length - 1, 0)
    setSnapshotIndex(lastIndex)
    if (liveMode) {
      setSnapshot(undefined)
    } else {
      const selectedTime = next.snapshot_times[lastIndex]
      if (selectedTime) {
        const timeText = new Date(selectedTime).toLocaleTimeString('en-GB', { hour12: false })
        const selectedSnapshot = await apiGet<CapitalFlowLatest>(
          `/api/capital-flow/snapshot?date=${encodeURIComponent(dateValue)}&category=${category}&time=${encodeURIComponent(timeText)}`,
          { force, maxAgeMs: PAGE_CACHE_MAX_AGE_MS }
        )
        if (requestId === historyRequestIdRef.current) setSnapshot(selectedSnapshot)
      } else {
        setSnapshot(undefined)
      }
    }
    return next
  }, [category, isLive])

  const refreshView = useCallback(async (resetSelection = false, force = false) => {
    setLoading(true)
    setError('')
    try {
      const [, nextDates, nextLatest] = await Promise.all([loadSettings(force), loadDates(force), loadLatest(resetSelection, force)])
      const dateValue = isLive ? nextLatest.trading_date : selectedDate || nextDates[0] || nextLatest.trading_date
      if (dateValue) {
        setSelectedDate(dateValue)
        const codes = resetSelection ? capitalFlowDefaultCodes(nextLatest.rows) : selectedCodesRef.current
        await Promise.all([
          loadHistory(dateValue, codes, true, isLive, force),
          loadStock(dateValue, force),
        ])
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setLoading(false)
    }
  }, [isLive, loadDates, loadHistory, loadLatest, loadSettings, loadStock, selectedDate])

  useEffect(() => {
    if (!active) return
    const firstLoadOrCategoryChange = loadedCategoryRef.current !== category
    if (firstLoadOrCategoryChange) {
      loadedCategoryRef.current = category
      setSelectedCodes([])
      selectedCodesRef.current = []
      setSnapshot(undefined)
      setIsLive(true)
    }
    // Paint cached/local snapshots first. A forced refresh follows in the
    // background without clearing the rendered workspace.
    void refreshView(firstLoadOrCategoryChange, false)
    const timer = window.setTimeout(() => {
      void refreshView(false, true)
    }, 2_500)
    return () => window.clearTimeout(timer)
  }, [active, category])

  useEffect(() => {
    if (!active || !isLive) return undefined
    const interval = Math.max(10, settings?.refresh_interval_seconds || 30)
    const timer = window.setInterval(() => void refreshView(false, true), interval * 1000)
    return () => window.clearInterval(timer)
  }, [active, isLive, refreshView, settings?.refresh_interval_seconds])

  useEffect(() => {
    if (!active || !selectedDate) return
    const historyCodes = hoveredBoardCode
      ? [hoveredBoardCode, ...selectedCodes.filter((code) => code !== hoveredBoardCode)]
      : selectedCodes
    const delay = hoveredBoardCode ? 180 : 0
    const timer = window.setTimeout(() => {
      void loadHistory(selectedDate, historyCodes, !hoveredBoardCode, isLive).catch((reason: Error) => setError(reason.message))
    }, delay)
    return () => window.clearTimeout(timer)
  }, [active, selectedDate, category, selectedCodes.join(','), hoveredBoardCode, isLive, loadHistory])

  useEffect(() => {
    if (!active || !selectedDate) return
    void loadStock(selectedDate).catch((reason: Error) => setError(reason.message))
  }, [active, selectedDate, category, loadStock])

  useEffect(() => {
    const element = chartElementRef.current
    if (!element || chartRef.current) return
    const chart = echarts.init(element)
    chartRef.current = chart
    const observer = new ResizeObserver(() => chart.resize())
    observer.observe(element)
    return () => {
      observer.disconnect()
      chart.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    if (active) window.setTimeout(() => chartRef.current?.resize(), 0)
  }, [active])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const isCompact = window.matchMedia('(max-width: 720px)').matches
    const now = new Date()
    const localDate = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
    const chartDate = history?.date || selectedDate
    const sessionClosed = Boolean(chartDate) && (chartDate < localDate || (chartDate === localDate && now.getHours() >= 15))
    const visibleHistorySeries = hoveredBoardCode
      ? (history?.series || []).filter((item) => item.code === hoveredBoardCode)
      : (history?.series || [])
    const series = visibleHistorySeries.map((item, index) => {
      const lastValue = [...item.points].reverse().find((point) => point.value !== null && point.value !== undefined)?.value || 0
      const palette = lastValue >= 0 ? CAPITAL_FLOW_COLORS_IN : CAPITAL_FLOW_COLORS_OUT
      const color = palette[index % palette.length]
      const points = item.points
        .filter((point) => {
          const moment = new Date(point.captured_at)
          return moment.getHours() !== 13 || moment.getMinutes() !== 0
        })
        .reduce((items, point) => {
          const x = capitalFlowTradingMinute(point.captured_at)
          const nextPoint: [number, number | null, string] = [
            x,
            point.value === null || point.value === undefined ? null : point.value / 100000000,
            point.captured_at
          ]
          if (items.length && items[items.length - 1][0] === x) items[items.length - 1] = nextPoint
          else items.push(nextPoint)
          return items
        }, [] as [number, number | null, string][])
      const lastPoint = [...points].reverse().find((point) => point[1] !== null)
      if (sessionClosed && chartDate && lastPoint && lastPoint[0] < 240) {
        points.push([240, lastPoint[1], `${chartDate}T15:00:00`])
      }
      return {
        name: item.name,
        type: 'line',
        showSymbol: points.length < 2,
        symbolSize: points.length < 2 ? 7 : 4,
        smooth: 0.18,
        smoothMonotone: 'x',
        connectNulls: false,
        lineStyle: { width: Math.abs(lastValue) >= 10000000000 ? 3 : 2, color },
        itemStyle: { color },
        emphasis: { focus: 'series', lineStyle: { width: 4 } },
        endLabel: {
          show: !isCompact,
          color,
          fontWeight: 800,
          align: 'left',
          verticalAlign: 'middle',
          distance: 8,
          formatter: (params: { value?: [number, number, string] }) => `${item.name} (${formatCapitalFlow((params.value?.[1] || 0) * 100000000)})`
        },
        labelLayout: { moveOverlap: 'shiftY' },
        data: points,
        markLine: index === 0 ? {
          silent: true,
          symbol: 'none',
          lineStyle: { color: '#161616', width: 2 },
          label: { show: false },
          data: [{ yAxis: 0 }]
        } : undefined,
      }
    })
    chart.setOption({
      animationDuration: 260,
      grid: { left: 72, right: isCompact ? 18 : 210, top: 28, bottom: 72, containLabel: false },
      tooltip: {
        trigger: 'axis',
        confine: true,
        order: 'valueDesc',
        valueFormatter: (value: unknown) => `${safeNumber(value).toFixed(1)}亿`
      },
      xAxis: {
        type: 'value',
        min: 0,
        max: 240,
        interval: 30,
        axisLabel: {
          hideOverlap: true,
          fontSize: isCompact ? 9 : 12,
          formatter: (value: number) => CAPITAL_FLOW_AXIS_LABELS[value] || ''
        },
        splitLine: { show: true, lineStyle: { color: '#e5e7eb' } }
      },
      yAxis: {
        type: 'value',
        axisLabel: { formatter: (value: number) => `${value > 0 ? '+' : ''}${value.toFixed(0)}亿` },
        splitLine: { lineStyle: { color: '#d9dde5' } },
        scale: true
      },
      series
    }, true)
  }, [history, selectedDate, hoveredBoardCode])

  const selectSnapshot = useCallback(async (index: number) => {
    const times = history?.snapshot_times || []
    if (!times.length) return
    const safeIndex = Math.max(0, Math.min(index, times.length - 1))
    setSnapshotIndex(safeIndex)
    const selectedTime = times[safeIndex]
    const isLatestPoint = safeIndex === times.length - 1 && selectedDate === latest?.trading_date
    if (isLatestPoint && isLive) {
      setSnapshot(undefined)
      return
    }
    setIsLive(false)
    try {
      const timeText = new Date(selectedTime).toLocaleTimeString('en-GB', { hour12: false })
      const next = await apiGet<CapitalFlowLatest>(
        `/api/capital-flow/snapshot?date=${encodeURIComponent(selectedDate)}&category=${category}&time=${encodeURIComponent(timeText)}`,
        { force: true }
      )
      setSnapshot(next)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }, [category, history?.snapshot_times, isLive, latest?.trading_date, selectedDate])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const handleClick = (params: unknown) => {
      const event = params as { seriesType?: string; data?: [number, number | null, string] }
      if (event.seriesType !== 'line' || !event.data?.[2]) return
      const clickedTime = new Date(event.data[2]).getTime()
      const index = (history?.snapshot_times || []).findIndex((item) => new Date(item).getTime() === clickedTime)
      if (index >= 0) void selectSnapshot(index)
    }
    chart.on('click', handleClick)
    return () => {
      chart.off('click', handleClick)
    }
  }, [history?.snapshot_times, selectSnapshot])

  async function saveInterval() {
    const value = Math.max(10, Math.min(300, Math.round(Number(intervalDraft) || 30)))
    setIntervalDraft(String(value))
    try {
      const next = await apiPatch<CapitalFlowSettings>('/api/settings/capital-flow', { refresh_interval_seconds: value })
      setSettings(next)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  async function manualRefresh() {
    setLoading(true)
    setError('')
    try {
      await apiPost('/api/capital-flow/refresh')
      await refreshView(false, true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setLoading(false)
    }
  }

  function chooseDate(value: string) {
    setSelectedDate(value)
    setIsLive(false)
    setSnapshot(undefined)
    setSelectedCodes([])
    selectedCodesRef.current = []
  }

  async function returnLive() {
    setIsLive(true)
    setSnapshot(undefined)
    setSelectedCodes([])
    selectedCodesRef.current = []
    setLoading(true)
    setError('')
    try {
      const next = await apiGet<CapitalFlowLatest>(`/api/capital-flow/latest?category=${category}&refresh_key=${Date.now()}`, { force: true })
      setLatest(next)
      if (next.trading_date) setSelectedDate(next.trading_date)
      const codes = normalizeCapitalFlowSelectedCodes(capitalFlowDefaultCodes(next.rows))
      setSelectedCodes(codes)
      selectedCodesRef.current = codes
      if (next.trading_date) await loadHistory(next.trading_date, codes, true, true)
      if (next.trading_date) await loadStock(next.trading_date)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setLoading(false)
    }
  }

  function toggleBoard(code: string) {
    setSelectedCodes((current) => {
      const next = current.includes(code) ? current.filter((item) => item !== code) : [...current, code]
      const normalized = normalizeCapitalFlowSelectedCodes(next)
      selectedCodesRef.current = normalized
      return normalized
    })
  }

  function toggleStockSort(key: CapitalFlowStockSortKey) {
    if (stockSortKey === key) {
      setStockSortDirection((current) => current === 'asc' ? 'desc' : 'asc')
      return
    }
    setStockSortKey(key)
    setStockSortDirection('asc')
  }

  const ranking = snapshot || latest
  const rankingRows = [...(ranking?.rows || [])].sort((left, right) => safeNumber(right.main_net_inflow, Number.NEGATIVE_INFINITY) - safeNumber(left.main_net_inflow, Number.NEGATIVE_INFINITY))
  const stockRows = [...(stockState?.rows || [])].sort((left, right) => {
    const leftValue = safeNumber(left[stockSortKey], Number.NaN)
    const rightValue = safeNumber(right[stockSortKey], Number.NaN)
    const leftRank = Number.isFinite(leftValue) ? leftValue : Number.POSITIVE_INFINITY
    const rightRank = Number.isFinite(rightValue) ? rightValue : Number.POSITIVE_INFINITY
    const result = rightRank - leftRank
    if (result !== 0) return stockSortDirection === 'asc' ? result : -result
    return left.name.localeCompare(right.name, 'zh-CN')
  })
  const stockColumnSize = Math.ceil(stockRows.length / stockColumnCount)
  const stockColumns = Array.from({ length: stockColumnCount }, (_, index) => stockRows.slice(index * stockColumnSize, (index + 1) * stockColumnSize)).filter((items) => items.length > 0)
  const availableBoards = history?.available_boards || latest?.rows || []
  const filteredBoards = availableBoards.filter((item) => `${item.name} ${item.code}`.toLowerCase().includes(searchText.trim().toLowerCase()))
  const snapshotTimes = history?.snapshot_times || []
  const selectedSnapshotTime = snapshotTimes[snapshotIndex]
  const displayDates = Array.from(new Set([selectedDate, ...dates].filter(Boolean))).sort((left, right) => right.localeCompare(left))
  const collectorWarning = settings?.collector_status === '警告' || settings?.collector_status === '异常'
  const isRoutineCapitalFlowMessage = (message: unknown) => {
    const text = String(message || '').trim()
    return !text
      || /：可用$/.test(text)
      || /: available$/i.test(text)
      || text.includes('全A个股资金流按SW2021成分聚合')
      || text.includes('今日实时增量来自兜底或缓存来源')
      || text.includes('不足窗口的数据保持为空')
  }
  const visibleRankingWarnings = (ranking?.warnings || []).filter((message) => {
    return !isRoutineCapitalFlowMessage(message)
  })
  const visibleCollectorMessage = collectorWarning && !isRoutineCapitalFlowMessage(settings?.last_message) ? settings?.last_message : ''
  const staleWarnings = [
    ...(visibleCollectorMessage ? [visibleCollectorMessage] : []),
    ...visibleRankingWarnings,
    ...((stockState?.warnings || []).filter((message) => !isRoutineCapitalFlowMessage(message)).slice(0, 1)),
  ].filter(Boolean)
  const rankingUnavailable = Boolean(ranking && ranking.status && ranking.status !== '可用')
  const showWarning = Boolean(error || staleWarnings.length || ranking?.status === '过期' || (ranking?.is_fallback && rankingUnavailable))

  return (
    <section className="capital-flow-workspace">
      <div className="capital-flow-toolbar">
        <div className="capital-flow-segments" role="tablist" aria-label="板块类型">
          <button className={category === 'industry' ? 'active' : ''} onClick={() => switchCategory('industry')}>一级板块</button>
          <button className={category === 'subindustry' ? 'active' : ''} onClick={() => switchCategory('subindustry')}>二级板块</button>
        </div>
        <label>
          <select aria-label="交易日" value={selectedDate} onChange={(event) => chooseDate(event.target.value)}>
            {!selectedDate && <option value="">暂无历史</option>}
            {displayDates.map((item) => (
              <option key={item} value={item} className={item === selectedDate ? 'selected' : ''}>
                {item}
              </option>
            ))}
          </select>
        </label>
        <label className="capital-flow-interval">
          <span>刷新秒数</span>
          <input type="number" min="10" max="300" value={intervalDraft} onChange={(event) => setIntervalDraft(event.target.value)} onBlur={saveInterval} />
        </label>
        <button type="button" onClick={() => void manualRefresh()} disabled={loading}>立即刷新</button>
        {!isLive && <button type="button" className="capital-flow-live-button" onClick={() => void returnLive()}>返回实时</button>}
      </div>
      {showWarning && (
        <div className={`capital-flow-status ${error || ranking?.status === '过期' || ranking?.is_fallback ? 'warning' : ''}`}>
          {error && <strong>刷新异常</strong>}
          <span>{error || staleWarnings[0] || `${ranking?.source || '数据源'}：${ranking?.status || '等待更新'}`}</span>
        </div>
      )}

      <div className="capital-flow-layout">
        <div className="capital-flow-main">
          <div className="capital-flow-chart-head">
            <div>
              <strong>{category === 'industry' ? '一级板块' : '二级板块'}主力资金日内轨迹</strong>
            </div>
            <b>{selectedSnapshotTime ? compactDateTime(selectedSnapshotTime) : ranking?.captured_at ? compactDateTime(ranking.captured_at) : '等待快照'}</b>
          </div>
          <div className="capital-flow-chart" ref={chartElementRef} aria-label="板块主力资金流折线图" />
          {(!history || history.series.every((item) => item.points.length === 0)) && <div className="capital-flow-empty">暂无可绘制的板块资金历史</div>}
        </div>

        <aside className="capital-flow-ranking">
          <div className="capital-flow-ranking-head">
            <strong>{category === 'industry' ? '一级板块排行' : '二级板块排行'}</strong>
            <span>{rankingRows.length} 个板块</span>
          </div>
          <div className="capital-flow-ranking-list">
            {rankingRows.map((item, index) => (
              <button
                type="button"
                key={item.code}
                className={`${safeNumber(item.main_net_inflow) >= 0 ? 'inflow' : 'outflow'}${hoveredBoardCode === item.code ? ' hovered' : ''}`}
                onMouseEnter={() => setHoveredBoardCode(item.code)}
                onMouseLeave={() => setHoveredBoardCode('')}
                onFocus={() => setHoveredBoardCode(item.code)}
                onBlur={() => setHoveredBoardCode('')}
                onClick={() => toggleBoard(item.code)}
              >
                <span>{index + 1}</span>
                <b>{item.name}</b>
                <em>{formatCapitalFlow(item.main_net_inflow)}</em>
                <small>{item.change_pct == null ? '--' : signedPercent(item.change_pct)}</small>
              </button>
            ))}
            {!rankingRows.length && <div className="capital-flow-empty-list">暂无快照排行</div>}
          </div>
        </aside>
      </div>

      <details className="capital-flow-stock-panel" aria-label="板块资金存量">
        <summary className="capital-flow-stock-summary">
          <span>
            <strong>{category === 'industry' ? '一级板块' : '二级板块'}资金存量（累计净流入）</strong>
            <small>{stockState ? `覆盖 ${Math.round(stockState.coverage * 100)}% · ${stockRows.length} 个板块 · ${stockState.baseline_days} 日` : '计算中'}</small>
          </span>
          <b>展开存量</b>
        </summary>
        <div className="capital-flow-stock-body">
          <div className="capital-flow-stock-grid" style={{ '--stock-columns': stockColumnCount } as React.CSSProperties}>
          {stockColumns.map((columnRows, columnIndex) => (
            <div className="capital-flow-stock-list" key={`stock-column-${columnIndex}`}>
              <div className="capital-flow-stock-columns">
                <span>排名</span>
                <b>板块</b>
                {CAPITAL_FLOW_STOCK_SORT_OPTIONS.map((option) => (
                  <button
                    type="button"
                    key={option.key}
                    className={stockSortKey === option.key ? `active ${stockSortDirection}` : ''}
                    onClick={() => toggleStockSort(option.key)}
                    aria-label={`${option.label}${stockSortKey === option.key && stockSortDirection === 'asc' ? '正序' : '倒序'}排序`}
                  >
                    <span>{option.label}</span>
                    <i aria-hidden="true"><em>▲</em><em>▼</em></i>
                  </button>
                ))}
              </div>
              {columnRows.map((item, index) => {
                const rank = columnIndex * stockColumnSize + index + 1
                return (
                  <button
                    type="button"
                    key={item.code}
                    className={`${safeNumber(item[stockSortKey]) >= 0 ? 'inflow' : 'outflow'}${hoveredBoardCode === item.code ? ' hovered' : ''}`}
                    onMouseEnter={() => setHoveredBoardCode(item.code)}
                    onMouseLeave={() => setHoveredBoardCode('')}
                    onFocus={() => setHoveredBoardCode(item.code)}
                    onBlur={() => setHoveredBoardCode('')}
                    onClick={() => toggleBoard(item.code)}
                  >
                    <span>{rank}</span>
                    <b>{item.name}</b>
                    <em>{formatCapitalFlow(item.stock_120d)}</em>
                    <em>{formatCapitalFlow(item.stock_60d)}</em>
                    <em>{formatCapitalFlow(item.stock_20d)}</em>
                    <em>{formatCapitalFlow(item.stock_10d)}</em>
                    <em>{formatCapitalFlow(item.stock_5d)}</em>
                  </button>
                )
              })}
            </div>
          ))}
            {!stockRows.length && <div className="capital-flow-empty-list">{stockState?.status || '暂无资金存量数据'}</div>}
          </div>
        </div>
      </details>

      <details className="capital-flow-selector">
        <summary className="capital-flow-selector-summary">
          <span><strong>曲线选择</strong><small>已选择 {selectedCodes.length} / 20</small></span>
          <b>展开选择</b>
        </summary>
        <div className="capital-flow-selector-body">
          <div className="capital-flow-selector-head">
            <input value={searchText} onChange={(event) => setSearchText(event.target.value)} placeholder="搜索板块名称或代码" />
            <button type="button" onClick={() => {
              const codes = normalizeCapitalFlowSelectedCodes(capitalFlowDefaultCodes(rankingRows))
              setSelectedCodes(codes)
              selectedCodesRef.current = codes
            }}>恢复流入10 + 流出10</button>
          </div>
          <div className="capital-flow-board-options">
            {filteredBoards.map((item) => (
              <label key={item.code} className={selectedCodes.includes(item.code) ? 'selected' : ''}>
                <input type="checkbox" checked={selectedCodes.includes(item.code)} onChange={() => toggleBoard(item.code)} />
                <span>{item.name}</span>
                <b>{formatCapitalFlow(item.main_net_inflow)}</b>
              </label>
            ))}
          </div>
        </div>
      </details>
    </section>
  )
}

function HealthPanel() {
  const health = useApi<HealthStatus>('/api/health')
  if (!health.data) return <LoadingBlock error={health.error} />
  return (
    <Section title="部署诊断" tone="yellow">
      <div className="diagnostics">
        <div><b>仓库</b><span>{health.data.repo_root}</span></div>
        <div><b>数据库模式</b><span>{health.data.database_mode}</span></div>
        <div><b>数据库地址</b><span>{health.data.database_url_masked}</span></div>
        <div><b>股票池</b><span>{health.data.stock_pool_exists ? '存在' : '缺失'}</span></div>
        <div><b>Token</b><span>{health.data.token_exists ? '存在' : '缺失'}</span></div>
        <div><b>Skill</b><span>{health.data.skill_count}</span></div>
        <div><b>任务</b><span>{health.data.task_count}</span></div>
      </div>
      {health.data.warnings.map((warning) => (
        <div className="warning-list" key={warning}>{warning}</div>
      ))}
    </Section>
  )
}

function TabPanel({ active, children }: { active: boolean; children: ReactNode }) {
  return (
    <div className="tab-panel" hidden={!active} aria-hidden={!active}>
      {children}
    </div>
  )
}

function initialTabFromUrl(): Tab {
  const requested = new URLSearchParams(window.location.search).get('tab')
  const tabs: readonly string[] = [...businessTabs, ...maintenanceTabs]
  return tabs.includes(requested || '') ? requested as Tab : '市场监控'
}

function App() {
  const [tab, setTab] = useState<Tab>(initialTabFromUrl)
  const [mountedTabs, setMountedTabs] = useState<Set<Tab>>(() => new Set<Tab>([initialTabFromUrl()]))
  const [tradingModelOpen, setTradingModelOpen] = useState(false)
  const backgroundPreloadedTabsRef = useRef<Set<Tab>>(new Set())

  const ensureMounted = useCallback((nextTab: Tab) => {
    setMountedTabs((current) => {
      if (current.has(nextTab)) return current
      const next = new Set(current)
      next.add(nextTab)
      return next
    })
  }, [])

  const activateTab = useCallback((nextTab: Tab) => {
    ensureMounted(nextTab)
    warmTabData(nextTab)
    setTab(nextTab)
    const url = new URL(window.location.href)
    url.searchParams.set('tab', nextTab)
    window.history.replaceState(null, '', url)
  }, [ensureMounted])

  const prewarmTab = useCallback((nextTab: Tab) => {
    warmTabData(nextTab)
  }, [])

  useEffect(() => {
    let cancelled = false
    const timers: number[] = []
    const tabsToPreload = businessTabs.filter((item) => item !== tab && !backgroundPreloadedTabsRef.current.has(item))
    const startTimer = window.setTimeout(() => {
      tabsToPreload.forEach((item, index) => {
        const timer = window.setTimeout(() => {
          if (cancelled) return
          backgroundPreloadedTabsRef.current.add(item)
          warmTabData(item)
        }, index * 500)
        timers.push(timer)
      })
    }, 1_500)
    timers.push(startTimer)
    return () => {
      cancelled = true
      timers.forEach((timer) => window.clearTimeout(timer))
    }
  }, [tab])

  return (
    <AppErrorBoundary>
      <div className="app-shell">
        <aside>
          <button type="button" className="brand brand-button" onClick={() => setTradingModelOpen(true)} aria-label="打开交易模型" title="交易模式">
            <img className="brand-image" src={xiaoxieStrategyBrand} alt="小蟹策略 3.0" />
          </button>
          <nav>
            {navigationGroups.map((group) => (
              <div className="nav-group" key={group.title}>
                <span>{group.title}</span>
                {group.items.map((item) => (
                  <button
                    key={item}
                    className={tab === item ? 'active' : ''}
                    onClick={() => activateTab(item)}
                    onFocus={() => prewarmTab(item)}
                    onMouseEnter={() => prewarmTab(item)}
                  >
                    {item}
                  </button>
                ))}
              </div>
            ))}
          </nav>
        </aside>
        <main className={tab === '市场监控' ? 'market-monitor-main' : tab === '个股监控' ? 'stock-monitor-main' : tab === '资金流动' ? 'capital-flow-main-shell' : undefined}>
          {mountedTabs.has('市场监控') && <TabPanel active={tab === '市场监控'}><MarketMonitor active={tab === '市场监控'} /></TabPanel>}
          {mountedTabs.has('个股监控') && <TabPanel active={tab === '个股监控'}><StockMonitorPage active={tab === '个股监控'} /></TabPanel>}
          {mountedTabs.has('资金流动') && <TabPanel active={tab === '资金流动'}><CapitalFlowDesk active={tab === '资金流动'} /></TabPanel>}
          {mountedTabs.has('新闻时报') && <TabPanel active={tab === '新闻时报'}><NewsRadar active={tab === '新闻时报'} /></TabPanel>}
          {mountedTabs.has('情绪大盘') && <TabPanel active={tab === '情绪大盘'}><EmotionTimeline active={tab === '情绪大盘'} /></TabPanel>}
          {mountedTabs.has('宝妈指数') && <TabPanel active={tab === '宝妈指数'}><MomIndexPage /></TabPanel>}
          {mountedTabs.has('热力大图') && <TabPanel active={tab === '热力大图'}><MarketDesk active={tab === '热力大图'} /></TabPanel>}
          {mountedTabs.has('自动任务') && <TabPanel active={tab === '自动任务'}><TaskCenter /></TabPanel>}
          {mountedTabs.has('Skill蓝图') && <TabPanel active={tab === 'Skill蓝图'}><SkillBlueprint /></TabPanel>}
          {mountedTabs.has('数据审计') && <TabPanel active={tab === '数据审计'}><DataAudit /></TabPanel>}
        </main>
        <TradingModelDialog visible={tradingModelOpen} onClose={() => setTradingModelOpen(false)} />
      </div>
    </AppErrorBoundary>
  )
}

export default App
