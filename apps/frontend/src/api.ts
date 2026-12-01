export type HealthStatus = {
  status: string
  repo_root: string
  database_mode: string
  database_url_masked: string
  stock_pool_exists: boolean
  token_exists: boolean
  skill_count: number
  task_count: number
  warnings: string[]
}

export type HomepageRefreshSettings = {
  index_seconds: number
  breadth_seconds: number
  emotion_seconds: number
  market_monitor_poll_seconds: number
}

export type BoardIndexDefinition = {
  code: string
  name: string
  category: 'industry' | 'concept'
  latest?: number | null
  change_pct?: number | null
  volume?: number | null
  amount?: number | null
  advance_count?: number | null
  decline_count?: number | null
  breadth_ratio?: number | null
  heat_score: number
  heat_rank?: number | null
  heat_updated_at?: string | null
  source: string
  data_status: '正常' | '缓存' | '过期' | '不可用'
  data_updated_at?: string | null
  cache_age_seconds?: number | null
  data_message?: string
}

export type CapitalFlowSettings = {
  refresh_interval_seconds: number
  min_refresh_interval_seconds: number
  max_refresh_interval_seconds: number
  retention_trading_days: number
  collector_status: string
  last_attempt_at?: string | null
  last_success_at?: string | null
  last_message: string
}

export type CapitalFlowBoardPoint = {
  category: 'industry' | 'subindustry'
  code: string
  name: string
  change_pct?: number | null
  main_net_inflow?: number | null
  main_net_inflow_pct?: number | null
  super_large_net_inflow?: number | null
  super_large_net_inflow_pct?: number | null
  large_net_inflow?: number | null
  large_net_inflow_pct?: number | null
  medium_net_inflow?: number | null
  medium_net_inflow_pct?: number | null
  small_net_inflow?: number | null
  small_net_inflow_pct?: number | null
  leading_stock: string
  leading_stock_code: string
  classification_level?: 'level1' | 'level2' | 'concept' | null
  aggregation_method?: 'source_parent' | 'child_sum' | 'source_direct'
  component_names?: string[]
}

export type CapitalFlowLatest = {
  category: 'industry' | 'subindustry'
  trading_date: string
  captured_at?: string | null
  source_updated_at?: string | null
  source: string
  status: string
  is_fallback: boolean
  warnings: string[]
  rows: CapitalFlowBoardPoint[]
}

export type CapitalFlowSeries = {
  code: string
  name: string
  points: { captured_at: string; value?: number | null }[]
}

export type CapitalFlowHistory = {
  date: string
  category: 'industry' | 'subindustry'
  selected_codes: string[]
  available_boards: CapitalFlowBoardPoint[]
  snapshot_times: string[]
  series: CapitalFlowSeries[]
}

export type CapitalFlowStockPoint = {
  trade_date: string
  main_net_inflow?: number | null
  super_large_net_inflow?: number | null
  large_net_inflow?: number | null
  medium_net_inflow?: number | null
  small_net_inflow?: number | null
}

export type CapitalFlowStockBoard = {
  category: 'industry' | 'subindustry'
  code: string
  name: string
  trade_date: string
  source: string
  history_days: number
  current_main_net_inflow?: number | null
  stock_5d?: number | null
  stock_10d?: number | null
  stock_20d?: number | null
  stock_60d?: number | null
  stock_120d?: number | null
  stock_all?: number | null
  super_large_stock_20d?: number | null
  large_stock_20d?: number | null
  medium_stock_20d?: number | null
  small_stock_20d?: number | null
  window_coverage: Record<string, number>
  latest_points: CapitalFlowStockPoint[]
  warnings: string[]
}

export type CapitalFlowStock = {
  category: 'industry' | 'subindustry'
  trading_date: string
  as_of?: string | null
  source: string
  status: string
  coverage: number
  history_window_days: number
  baseline_days: number
  warnings: string[]
  rows: CapitalFlowStockBoard[]
}

export type CapitalFlowConstituentPoint = {
  code: string
  name: string
  price?: number | null
  change_pct?: number | null
  amount?: number | null
  turnover_rate?: number | null
  pe_ttm?: number | null
  main_net_inflow?: number | null
  main_net_inflow_pct?: number | null
  super_large_net_inflow?: number | null
  super_large_net_inflow_pct?: number | null
  large_net_inflow?: number | null
  large_net_inflow_pct?: number | null
  medium_net_inflow?: number | null
  medium_net_inflow_pct?: number | null
  small_net_inflow?: number | null
  small_net_inflow_pct?: number | null
  industry: string
  source_updated_at?: string | null
}

export type CapitalFlowConstituents = {
  category: 'industry' | 'subindustry'
  board_code: string
  board_name: string
  captured_at: string
  source: string
  status: string
  is_fallback: boolean
  warnings: string[]
  rows: CapitalFlowConstituentPoint[]
}

export type HomepageBoardIndexSettings = {
  updated_at: string
  source: string
  heat_refresh_seconds: number
  display_limit: number
  selected_codes: string[]
  available_indices: BoardIndexDefinition[]
}

export type HomepageMarketStatusSummary = {
  trading_phase: string
  market_pulse: string
  index_up_count: number
  index_down_count: number
  index_flat_count: number
  emotion_score?: number | null
  emotion_delta?: number | null
  turnover_amount?: number | null
  updated_at: string
}

export type HomepageAlertSummary = {
  id: string
  type: string
  priority: string
  title: string
  target: string
  trigger_time: string
  reason: string
  status: string
  tick_signal?: string | null
  order_book_signal?: string | null
  seal_signal?: string | null
}

export type HomepageWatchlistItem = {
  code: string
  name: string
  pool: string
  latest?: number | null
  change_pct?: number | null
  intraday_bias: string
  trigger_status: string
  note: string
  has_abnormal_tick: boolean
  has_orderbook_shift: boolean
  has_big_order: boolean
}

export type HomepageWatchlistSummary = {
  position_count: number
  watch_count: number
  triggered_count: number
  pending_l2_count: number
  items: HomepageWatchlistItem[]
}

export type HomepageDailyPlanSummary = {
  focus_label: string
  latest_report_title: string
  latest_report_type: string
  latest_report_date: string
  latest_report_path: string
  highlights: string[]
  pending_items: string[]
}

export type HomepageDashboardSummary = {
  market_status_summary: HomepageMarketStatusSummary
  top_alerts_summary: HomepageAlertSummary[]
  watchlist_summary: HomepageWatchlistSummary
  daily_plan_summary: HomepageDailyPlanSummary
}

export type DataAuditItem = {
  data_id: string
  category: string
  priority: string
  data_name: string
  primary_source: string
  fallback_sources: string[]
  usage: string
  downstream_modules: string[]
  required_fields: string[]
  refresh_policy: string
  rate_limit_policy: string
  probe_method: string
  probe_status: string
  last_checked_at?: string | null
  evidence_summary: string
  owning_skill: string
  stability: string
  adapter_status: string
  gap_rule: string
}

export type DataAuditProbeResult = {
  data_id: string
  data_name: string
  status: string
  source: string
  checked_at: string
  message: string
  evidence_summary: string
  field_status: string[]
}

export type DataSourceResult = {
  data_id: string
  status: string
  source: string
  message: string
  data: unknown
  metadata: {
    updated_at: string
    data_date?: string | null
    cache_hit: boolean
    cache_age_seconds?: number | null
    endpoint: string
    endpoint_family: string
    is_fallback: boolean
    confidence: string
    warnings: string[]
  }
  fields: {
    required: string[]
    present: string[]
    missing: string[]
    raw_summary: string[]
  }
  evidence_summary: string
  error?: string | null
}

export type TaskDefinition = {
  id: string
  name: string
  stage: string
  schedule_time: string
  description: string
  command_task?: string | null
  enabled: boolean
  dependencies: string[]
  schedule_mode: 'fixed' | 'interval' | 'manual'
  interval_minutes?: number | null
  active_window?: string | null
  trading_days_only: boolean
  timeout_minutes?: number | null
  catch_up_until: string
  allow_degraded_dependencies: boolean
  allow_manual_run: boolean
}

export type TaskRun = {
  id?: number
  task_id: string
  task_name: string
  status: string
  started_at: string
  finished_at?: string | null
  message: string
  output: string
}

export type SchedulerConfig = {
  enabled: boolean
  poll_interval_minutes: number
  timezone: string
  retry_delays_minutes: number[]
  default_timeout_minutes: number
  catch_up_enabled: boolean
}

export type TaskInstance = {
  id: number
  task_id: string
  task_name: string
  trading_date: string
  scheduled_for: string
  trigger: string
  state: string
  attempt_count: number
  next_retry_at?: string | null
  started_at?: string | null
  finished_at?: string | null
  message: string
  output_tail: string
  log_path: string
}

export type TaskCenterStatus = {
  trading_date: string
  scheduler: SchedulerConfig
  runtime: {
    status: string
    last_heartbeat_at?: string | null
    current_task_id: string
    current_instance_id?: number | null
    message: string
  }
  windows_task_state: string
  tasks: TaskDefinition[]
  instances: TaskInstance[]
}

export type DataBlockStatus = {
  name: string
  state: string
  source: string
  data_date?: string | null
  updated_at?: string | null
  is_fallback: boolean
  reason: string
  confidence: string
}

export type ActionCard = {
  id: string
  module: string
  title: string
  current_conclusion: string
  can_do: string
  should_do: string
  how_to_do: string[]
  position_suggestion: string
  trigger_conditions: string[]
  invalid_conditions: string[]
  next_check_time: string
  confidence: string
  reasons: string[]
  action_level: string
  updated_at: string
}

export type MarketOverview = {
  updated_at: string
  stage: string
  conclusion: string
  data_blocks: DataBlockStatus[]
  action_cards: ActionCard[]
}

export type MarketMonitorDataStatus = {
  data_id: string
  name: string
  status: string
  source: string
  message: string
  updated_at?: string | null
  cache_hit: boolean
  cache_age_seconds?: number | null
  confidence: string
  warnings: string[]
  error?: string | null
}

export type MarketMonitorIndexQuote = {
  code: string
  name: string
  category?: string
  latest?: number | null
  change_pct?: number | null
  volume?: number | null
  amount?: number | null
  advance_count?: number | null
  decline_count?: number | null
  breadth_ratio?: number | null
  heat_score: number
  heat_rank?: number | null
  updated_at?: string | null
  source: string
  status: string
  message: string
}

export type MarketMonitorRankItem = {
  code: string
  name: string
  industry: string
  value?: number | null
  change_pct?: number | null
  amount?: number | null
  extra: string
  source: string
}

export type MarketRiskOpportunityFactor = {
  id: string
  label: string
  score?: number | null
  weight: number
  coverage: number
  available: boolean
  source: string
  evidence: string
}

export type MarketEffectMetric = {
  score?: number | null
  previous_score?: number | null
  level: string
  status: '正式冻结' | '盘中估算' | '研究观察' | '数据不足'
  coverage: number
  sample_size: number
  components: Record<string, number | null>
  source: string
  evidence: string
}

export type MarketProfitLossEffects = {
  method_version: string
  as_of?: string | null
  data_status: '正式冻结' | '盘中估算' | '研究观察' | '数据不足'
  model_enabled: boolean
  validation_status: string
  profit: MarketEffectMetric
  loss: MarketEffectMetric
  warnings: string[]
}

export type MarketCyclePosition = {
  anchor_index: string
  anchor_name: string
  latest?: number | null
  history_days: number
  ma20?: number | null
  ma60?: number | null
  ma120?: number | null
  ma250?: number | null
  position_60?: number | null
  position_120?: number | null
  position_250?: number | null
  composite_position?: number | null
  return_20?: number | null
  return_60?: number | null
  return_120?: number | null
  return_250?: number | null
  drawdown_60?: number | null
  drawdown_120?: number | null
  drawdown_250?: number | null
  long_cycle_state: '长期上行' | '长期中性' | '长期下行' | '数据不足'
  growth_confirmation_score?: number | null
  stage_scores: Record<string, number>
  reasons: string[]
}

export type MarketThemeSignal = {
  name: string
  score: number
  change_pct: number
  relative_strength: number
  breadth_ratio: number
  turnover_share: number
  attention_ratio?: number | null
  stock_count: number
  reasons: string[]
}

export type MarketThemeState = {
  state: '无主线' | '题材启动' | '结构性主升' | '题材分歧' | '题材退潮' | '数据不足'
  candidate: string
  market_context: '普涨共振' | '结构性行情' | '风险逆势' | '数据不足'
  coverage: number
  confirmation_days: number
  confirmation_dates: string[]
  leaders: MarketThemeSignal[]
  reasons: string[]
}

export type MarketModelAuditSummary = {
  method_version: string
  generated_at?: string | null
  status: '未审计' | '数据不足' | '研究观察' | '中期风险参考'
  replayed_rows: number
  risk_reference_horizon_days?: number | null
  risk_drawdown_ic?: number | null
  risk_drawdown_ci95: Array<number | null>
  risk_conclusion: string
  opportunity_conclusion: string
  position_conclusion: string
}

export type MarketRiskOpportunitySnapshot = {
  method_version: string
  as_of: string
  slot: string
  previous_as_of?: string | null
  previous_risk_score?: number | null
  previous_opportunity_score?: number | null
  previous_recommended_position?: number | null
  risk_score?: number | null
  risk_level: string
  opportunity_score?: number | null
  opportunity_level: string
  market_stage: '底部筑底' | '复苏启动' | '主升浪' | '高位狂热' | '见顶分歧' | '下跌回落' | '恐慌杀跌' | '数据不足'
  stage_candidate: string
  stage_confirmation_count: number
  stage_confirmation_dates: string[]
  theme_state?: MarketThemeState | null
  market_strategic_position: number
  theme_position_adjustment: number
  strategic_position: number
  risk_cap: number
  data_cap: number
  recommended_position: number
  own_capital_position: number
  financing_position: number
  current_own_capital_position: number
  current_financing_position: number
  current_total_position: number
  current_position_note: string
  position_gap: number
  data_coverage: number
  confidence: '高' | '中' | '低' | '数据不足'
  validation_status: '数据积累中' | '研究观察' | '通过' | '未通过' | '不适用'
  validation_samples: number
  validation_evidence: string
  historical_audit?: MarketModelAuditSummary | null
  hard_risk: boolean
  main_confirmation_count: number
  cycle_position?: MarketCyclePosition | null
  market_effects?: MarketProfitLossEffects | null
  risk_factors: MarketRiskOpportunityFactor[]
  opportunity_factors: MarketRiskOpportunityFactor[]
  warnings: string[]
}

export type MarketPassLineSummary = {
  month: string
  pass_return_pct?: number | null
  sample_day_count: number
  expected_trading_day_count: number
  coverage: number
  status: '有效' | '部分可用' | '数据不足'
  is_stale: boolean
  updated_at: string
  refresh_seconds: number
}

export type MarketMonitorOverview = {
  updated_at: string
  indexes: MarketMonitorIndexQuote[]
  custom_board_indexes: MarketMonitorIndexQuote[]
  breadth?: Record<string, unknown> | null
  monthly_pass_line?: MarketPassLineSummary | null
  capital_flow?: Record<string, unknown> | Record<string, unknown>[] | null
  heatmap_summary: Record<string, unknown>
  emotion_summary: Record<string, unknown>
  stock_rankings: Record<string, MarketMonitorRankItem[]>
  industry_rankings: Record<string, MarketMonitorRankItem[]>
  data_status: MarketMonitorDataStatus[]
  risk_opportunity?: MarketRiskOpportunitySnapshot | null
}

export type CrowdingComponent = {
  id: string
  weight: number
  raw?: number | null
  score?: number | null
  available: boolean
}

export type CrowdingItem = {
  method_version: string
  trade_date: string
  as_of: string
  snapshot_type: string
  scope_type: 'market' | 'board_industry' | 'board_concept' | 'stock'
  scope_id: string
  scope_name: string
  score?: number | null
  raw_concentration?: number | null
  level: string
  side: string
  trend: string
  coverage: number
  factor_coverage: number
  member_count?: number | null
  components: CrowdingComponent[]
  source_status: string
  warnings: string[]
  backfill_status?: 'pending' | 'running' | 'partial' | 'done' | 'failed' | null
  history_points?: number
  missing_history_dates?: number
}

export type CrowdingOverview = {
  method_version: string
  trade_date: string
  as_of: string
  snapshot_type: string
  market: CrowdingItem
  industry_rankings: CrowdingItem[]
  concept_rankings: CrowdingItem[]
  watchlist: CrowdingItem[]
  source_status: Record<string, unknown>
  bootstrap: Record<string, unknown>
  update_policy: {
    market_board_mode?: string
    market_board_interval_minutes?: number
    stock_mode?: string
  }
  warnings: string[]
}

export type CrowdingHistoryResponse = {
  method_version: string
  scope_type: string
  scope_id: string
  points: CrowdingItem[]
}

export type CrowdingWatchlistResponse = {
  codes: string[]
  count: number
  pending_backfills?: string[]
  updated_at: string
}

export type StockMonitorAlert = {
  id: number
  monitor_id: number
  code: string
  name: string
  alert_type: '突破压力位' | '跌破支撑位' | '跌破止损位' | '对子数提醒'
  trigger_field: string
  trigger_basis: string
  trigger_price?: number | null
  title: string
  message: string
  created_at: string
  acknowledged: boolean
}

export type StockMonitorItem = {
  id: number
  code: string
  name: string
  tag: string
  pressure_price?: number | null
  stop_price?: number | null
  enabled: boolean
  latest?: number | null
  previous_close?: number | null
  open_price?: number | null
  high_price?: number | null
  low_price?: number | null
  change_pct?: number | null
  distance_to_pressure?: number | null
  distance_to_pressure_pct?: number | null
  distance_to_stop?: number | null
  distance_to_stop_pct?: number | null
  pressure_status: string
  stop_status: string
  pair_status: string
  pair_fields: string[]
  data_status: string
  source: string
  updated_at: string
  warnings: string[]
}

export type StockMonitorResponse = {
  items: StockMonitorItem[]
  alerts: StockMonitorAlert[]
  updated_at: string
}

export type ThemeLeadershipDataQuality = {
  member_count: number
  coverage: number
  factor_coverage: number
  source: string
  membership_mode: 'current_reconstructed'
}

export type ThemeLeadershipItem = {
  theme_id: string
  theme_name: string
  rank: number
  score: number
  change_pct?: number | null
  relative_return?: number | null
  breadth?: number | null
  turnover_attention?: number | null
  leader_contribution?: number | null
  persistence?: number | null
  qualification: 'core' | 'watch' | 'missing'
  leader_stocks: string[]
  data_quality: ThemeLeadershipDataQuality
}

export type ThemeLeadershipDay = {
  trade_date: string
  snapshot_type: 'official' | 'intraday_estimate'
  leaders: ThemeLeadershipItem[]
  laggards: ThemeLeadershipItem[]
}

export type ThemeCalendarResponse = {
  method_version: string
  end_date: string
  as_of: string
  available_days: number
  days: ThemeLeadershipDay[]
  warnings: string[]
}

export type NewsTimelineItem = {
  publish_time?: string
  title?: string
  summary?: string
  url?: string
  source?: string
  related_codes?: string[]
  code?: string
  name?: string
}

export type NewsAiReading = {
  why_matters: string
  watch_points: string[]
  risk: string
}

export type NewsEvent = {
  id: string
  source: string
  source_tier: 'A' | 'B' | 'C'
  publish_time: string
  title: string
  summary: string
  url: string
  type: string
  scope: string
  sentiment: string
  horizon: string
  confidence: string
  market_state: string
  related_codes: string[]
  related_sectors: string[]
  tags: string[]
  ai_reading: NewsAiReading
  raw_source: string
}

export type NewsInsight = {
  event_id: string
  generated_by: 'llm' | 'rule'
  llm_status: string
  llm_model?: string | null
  impact_path: string
  affected_targets: string[]
  evidence: string[]
  watch_conditions: string[]
  invalid_conditions: string[]
  actionability: string
  investor_note: string
  risk_score: number
  catalyst_score: number
  priority_score: number
  updated_at: string
}

export type NewsRadarEvent = NewsEvent & {
  insight?: NewsInsight | null
  ignored: boolean
  starred: boolean
}

export type NewsTopicCluster = {
  topic_id: string
  title: string
  topic_type: string
  sentiment: string
  priority_score: number
  actionability: string
  event_ids: string[]
  related_codes: string[]
  related_sectors: string[]
  investor_note: string
  watch_conditions: string[]
  evidence: string[]
  updated_at: string
}

export type NewsRadarSummary = {
  total_events: number
  visible_events: number
  filtered_events: number
  offset: number
  page_size: number
  high_priority_events: number
  risk_events: number
  announcement_events: number
  starred_events: number
  ignored_events: number
  topic_count: number
  latest_sync_time: string
}

export type NewsRadarResponse = {
  summary: NewsRadarSummary
  topics: NewsTopicCluster[]
  events: NewsRadarEvent[]
  llm_status: string
  source_status: string
  source_state: 'live' | 'fallback' | 'empty' | 'error'
  source_message: string
  sync_interval_seconds: number
}

export type NewsEventDetail = {
  event: NewsRadarEvent
  topic?: NewsTopicCluster | null
  related_events: NewsRadarEvent[]
}

export type NewsEventMarkRequest = {
  ignored?: boolean | null
  starred?: boolean | null
}

export type MarketEventItem = {
  id: string
  title: string
  category: string
  event_type: string
  date_start?: string | null
  date_end?: string | null
  date_precision: 'exact' | 'window' | 'tbd'
  display_date: string
  status: string
  status_label: string
  verification_status: 'confirmed' | 'rumor'
  verification_label: '已确认消息' | '市场流言（未确认）'
  certainty: 'official' | 'high' | 'medium' | 'low'
  importance: 'high' | 'medium'
  claim_type: 'event' | 'schedule' | 'parameter' | 'participant' | 'outcome' | 'other'
  related_event_id?: string | null
  affected_sectors: string[]
  expected_impact: string
  watch_points: string[]
  risk_note: string
  source_name: string
  source_url: string
  source_published_at: string
  verified_at: string
}

export type MarketEventCalendarResponse = {
  updated_at: string
  as_of: string
  confirmed_count: number
  rumor_count: number
  completed_count?: number
  confirmed: MarketEventItem[]
  rumors: MarketEventItem[]
  completed?: MarketEventItem[]
  maintenance?: {
    last_refresh_at?: string | null
    source_status: 'live' | 'fallback' | 'empty' | 'error'
    source_message: string
    candidate_count: number
    stale_event_count: number
  }
}

export type StrategyReportItem = {
  id: string
  report_type: string
  date: string
  title: string
  path: string
  updated_at: string
  summary: string
  format: string
  stage?: 'premarket' | 'intraday' | 'postmarket' | null
  snapshot: string
  status: '待生成' | '生成中' | '已生成' | '数据不完整' | '规则兜底' | '生成失败'
  legacy: boolean
  detail_id: string
}

export type StrategyHypothesis = {
  id: string
  statement: string
  trigger_conditions: string[]
  validation_metrics: string[]
  invalid_conditions: string[]
  weight: number
  confidence: '高' | '中' | '低'
  status: string
  evidence: string[]
  score?: number | null
  failure_tags: string[]
}

export type StrategyReportSection = {
  id: string
  title: string
  summary: string
  items: string[]
  table: Record<string, unknown>[]
  collapsed: boolean
}

export type ForecastEvidenceRef = {
  id: string
  title: string
  publisher: string
  published_at: string
  captured_at: string
  confidence: '高' | '中' | '低'
  url: string
  verification_status: 'confirmed' | 'rumor' | 'market-data'
}

export type PremarketForecast = {
  schema_version: string
  run_mode: 'PRE_OPEN_0850' | 'AUCTION_0926'
  as_of: string
  method_version: string
  status: '可用' | '部分可用' | '无法回放' | '调试样品'
  summary: string
  feature_coverage: number
  indexes: Array<Record<string, unknown>>
  sw_industries: Array<Record<string, unknown>>
  key_sectors: Array<Record<string, unknown>>
  market_structure: Record<string, unknown>
  scenarios: Array<Record<string, unknown>>
  opening_observations: string[]
  counter_evidence: string[]
  evidence_refs: ForecastEvidenceRef[]
  missing: string[]
  warnings: string[]
}

export type StrategyReportDocument = {
  schema_version: string
  report_id: string
  trading_date: string
  stage: 'premarket' | 'intraday' | 'postmarket'
  snapshot: string
  status: StrategyReportItem['status']
  title: string
  summary: string
  generated_at: string
  hypotheses: StrategyHypothesis[]
  sections: StrategyReportSection[]
  forecast?: PremarketForecast | null
  data_quality: {
    state: '完整' | '部分可用' | '缓存回退' | '不可用'
    confidence: '高' | '中' | '低'
    missing: string[]
    warnings: string[]
    sources: string[]
  }
  source_refs: string[]
  generation: {
    generated_by: 'rule' | 'llm'
    llm_status: string
    llm_model: string
    fallback_reason: string
    duration_ms: number
  }
}

export type StrategyReportDay = {
  date: string
  status: '完整' | '部分生成' | '仅历史' | '空'
  premarket: StrategyReportItem[]
  intraday: StrategyReportItem[]
  postmarket: StrategyReportItem[]
}

export type StrategyReportDetail = {
  item: StrategyReportItem
  document?: StrategyReportDocument | null
  content: string
  supporting_reports: StrategyReportItem[]
}

export type StrategyReportIndex = {
  updated_at: string
  report_count: number
  categories: Record<string, number>
  reports: StrategyReportItem[]
  days: StrategyReportDay[]
}

export type TradingModelDocument = {
  title: string
  path: string
  markdown: string
  html: string
  updated_at?: string | null
  exists: boolean
}

export type HeatmapNode = {
  code: string
  name: string
  industry: string
  sub_industry: string
  price?: number | null
  change_pct: number
  turnover_amount: number
  weight: number
  market_cap_yi: number
  market_cap_source: 'zhitu' | 'eastmoney' | 'fallback'
  board: '主板' | '创业板' | '科创板' | '北交所'
  source: string
}

export type HeatmapIndustry = {
  name: string
  stock_count: number
  advance_count: number
  flat_count: number
  decline_count: number
  turnover_amount: number
  weight: number
  change_pct: number
  children: HeatmapNode[]
  sub_industries?: HeatmapSubIndustry[]
}

export type HeatmapSubIndustry = {
  name: string
  stock_count: number
  advance_count: number
  flat_count: number
  decline_count: number
  turnover_amount: number
  weight: number
  change_pct: number
  children: HeatmapNode[]
}

export type HeatmapSummary = {
  advance_count: number
  flat_count: number
  decline_count: number
  limit_up_count: number
  limit_down_count: number
  turnover_amount: number
  market_stage: string
  updated_at: string
  source: string
  snapshot_type: string
  warnings: string[]
}

export type MarketHeatmap = {
  market: string
  period: string
  updated_at: string
  source: string
  stock_count: number
  industry_count: number
  summary: HeatmapSummary
  industries: HeatmapIndustry[]
}

export type HeatmapReplayPoint = {
  date: string
  time: string
  label: string
  source: string
  snapshot_type: string
  stock_count: number
  industry_count: number
  advance_count: number
  flat_count: number
  decline_count: number
  updated_at: string
}

export type EmotionTimelinePoint = {
  date: string
  score: number
  level: string
  tone: string
  index_id: string
  index_code: string
  index_name: string
  index_label: string
  ar?: number | null
  br?: number | null
  volume?: number | null
  amount?: number | null
  period?: number | null
  method: string
  source: string
  updated_at?: string | null
  refresh_slot?: string | null
  component_scores?: Record<string, number>
  weights?: Record<string, number>
  weight_basis?: string | null
  weight_inputs?: Record<string, number>
}

export type EmotionBoardSnapshot = {
  index_id: string
  index_code: string
  index_name: string
  index_label: string
  latest?: EmotionTimelinePoint | null
  previous?: EmotionTimelinePoint | null
  timeline: EmotionTimelinePoint[]
}

export type EmotionTrendComponent = {
  index_id: string
  index_label: string
  score: number
  previous_score: number
  delta: number
  direction: '上涨' | '下降' | '不动'
  opportunity_line: number
  risk_line: number
  local_bottom: boolean
  local_top: boolean
}

export type EmotionTrendStage = {
  method_version: string
  stage: '冰点' | '升温' | '震荡' | '分化' | '降温' | '高潮' | '数据不足'
  score?: number | null
  previous_score?: number | null
  delta?: number | null
  direction: '上涨' | '下降' | '不动' | '数据不足'
  components: EmotionTrendComponent[]
  evidence: string[]
}

export type IntradayTOverview = {
  updated_at: string
  source_file: string
  positions: Record<string, unknown>[]
  data_state: DataBlockStatus
  action_cards: ActionCard[]
}

export type SkillGraph = {
  graph_version: string
  generated_at: string
  warnings: string[]
  validation_issues: {
    id: string
    severity: string
    kind: string
    node_id: string
    path: string
    message: string
  }[]
  nodes: {
    id: string
    label: string
    node_type: string
    path: string
    description: string
    source_path: string
    modified_at?: string | null
    scan_status: string
    template_missing: string[]
    issues: string[]
    summary: string
    inputs: string[]
    outputs: string[]
    dependencies: string[]
    scenarios: string[]
    scripts: string[]
    references: string[]
    full_text: string
  }[]
  edges: {
    id: string
    source: string
    target: string
    relation: string
  }[]
}

export type SkillGraphVersion = {
  graph_version: string
  generated_at: string
  skill_count: number
  warning_count: number
}

export type TradeAction = {
  trade_date: string
  trade_time?: string | null
  code: string
  name: string
  direction: '买入' | '卖出' | '持有' | '观察'
  price: number
  shares: number
  account: string
  source: string
  note: string
  created_at?: string
}

export type ImportPreview = {
  actions: TradeAction[]
  errors: string[]
}

const API_BASE = import.meta.env.VITE_API_BASE || ''
const DEFAULT_CACHE_MAX_AGE_MS = 60_000

type ApiCacheEntry = {
  data?: unknown
  error?: string
  updatedAt: number
  promise?: Promise<unknown>
}

export type ApiGetOptions = {
  force?: boolean
  maxAgeMs?: number
}

const apiCache = new Map<string, ApiCacheEntry>()

function requestUrl(path: string) {
  return `${API_BASE}${path}`
}

function cacheKey(path: string, _options: ApiGetOptions = {}) {
  const rawUrl = requestUrl(path)
  try {
    const parsed = new URL(rawUrl, window.location.origin)
    // Force-refresh query keys are request cache busters, not separate datasets.
    parsed.searchParams.delete('refresh_key')
    return `${parsed.origin}${parsed.pathname}${parsed.search ? `?${parsed.searchParams.toString()}` : ''}`
  } catch {
    return rawUrl
  }
}

function isFresh(entry: ApiCacheEntry | undefined, maxAgeMs: number) {
  return Boolean(entry?.data !== undefined && Date.now() - entry.updatedAt <= maxAgeMs)
}

export function getCachedApiData<T>(path: string): T | undefined {
  return apiCache.get(cacheKey(path))?.data as T | undefined
}

export function invalidateApiCache(pathPrefix?: string) {
  if (!pathPrefix) {
    apiCache.clear()
    return
  }
  const prefix = cacheKey(pathPrefix)
  for (const key of Array.from(apiCache.keys())) {
    if (key.startsWith(prefix)) {
      apiCache.delete(key)
    }
  }
}

export function warmApiGet<T>(path: string, options: ApiGetOptions = {}): Promise<T> {
  return apiGet<T>(path, options).catch((error) => {
    console.warn(`预热接口失败：${path}`, error)
    throw error
  })
}

export async function apiGet<T>(path: string, options: ApiGetOptions = {}): Promise<T> {
  const key = cacheKey(path, options)
  const maxAgeMs = options.maxAgeMs ?? DEFAULT_CACHE_MAX_AGE_MS
  const cached = apiCache.get(key)
  if (!options.force && isFresh(cached, maxAgeMs)) {
    return cached?.data as T
  }
  if (cached?.promise) {
    return cached.promise as Promise<T>
  }

  const promise = fetch(requestUrl(path))
    .then(async (response) => {
      if (!response.ok) {
        throw new Error(`接口请求失败：${path}，状态码 ${response.status}`)
      }
      const data = await response.json() as T
      apiCache.set(key, { data, updatedAt: Date.now() })
      return data
    })
    .catch((error: Error) => {
      apiCache.set(key, {
        data: cached?.data,
        error: error.message,
        updatedAt: cached?.updatedAt ?? 0
      })
      throw error
    })

  apiCache.set(key, {
    data: cached?.data,
    error: cached?.error,
    updatedAt: cached?.updatedAt ?? 0,
    promise
  })
  return promise
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined
  })
  if (!response.ok) {
    throw new Error(`接口请求失败：${path}，状态码 ${response.status}`)
  }
  return response.json() as Promise<T>
}

export async function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'PATCH',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined
  })
  if (!response.ok) {
    throw new Error(`接口请求失败：${path}，状态码 ${response.status}`)
  }
  const data = await response.json() as T
  apiCache.set(cacheKey(path), { data, updatedAt: Date.now() })
  return data
}

export async function apiDelete<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { method: 'DELETE' })
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `接口请求失败：${path}，状态码 ${response.status}`)
  }
  return response.json() as Promise<T>
}

export async function apiPut<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'PUT',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `接口请求失败：${path}，状态码 ${response.status}`)
  }
  return response.json() as Promise<T>
}
