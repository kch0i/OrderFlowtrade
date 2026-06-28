import React, { useState, useEffect, useCallback } from 'react';
import {
  FileText, Search, Calendar,
  Brain, AlertCircle, Loader2,
} from 'lucide-react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Legend,
} from 'recharts';
import * as api from '../api/reviews';
import type {
  ReviewSummary, ReviewDetail, PsychTrendPoint,
} from '../types/reviews';

// ═══════════════════════════════════════════
// 常量
// ═══════════════════════════════════════════

const GRADES = ['', 'A+', 'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D'];
const GRADE_LABELS: Record<string, string> = {
  '': '全部评级',
};

const getGradeBg = (grade: string): string => {
  if (!grade) return 'bg-zinc-700/30';
  const g = grade.charAt(0).toUpperCase();
  if (g === 'A') return 'bg-emerald-500/20 border-emerald-500/30 text-emerald-400';
  if (g === 'B') return 'bg-amber-500/20 border-amber-500/30 text-amber-400';
  return 'bg-rose-500/20 border-rose-500/30 text-rose-400';
};

const getGradeStripColor = (grade: string): string => {
  if (!grade) return '#52525b';
  const g = grade.charAt(0).toUpperCase();
  if (g === 'A') return '#10b981';
  if (g === 'B') return '#f59e0b';
  return '#ef4444';
};

// ═══════════════════════════════════════════
// 简单的 Markdown -> HTML 转换
// ═══════════════════════════════════════════

function renderMarkdown(md: string): string {
  if (!md) return '';
  let html = md
    // 转义 HTML 实体
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  // ### 三级标题
  html = html.replace(/^### (.+)$/gm, '<h3 class="text-xs font-bold text-zinc-200 mt-4 mb-1">$1</h3>');
  // ## 二级标题
  html = html.replace(/^## (.+)$/gm, '<h2 class="text-sm font-bold text-zinc-100 mt-5 mb-2 border-b border-white/5 pb-1">$1</h2>');
  // # 一级标题
  html = html.replace(/^# (.+)$/gm, '<h1 class="text-base font-black text-zinc-100 mt-6 mb-3">$1</h1>');

  // **bold**
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong class="font-bold text-zinc-100">$1</strong>');

  // - bullet list items
  html = html.replace(/^- (.+)$/gm, '<li class="ml-4 text-zinc-400 text-[11px] leading-relaxed">&bull; $1</li>');

  // Line breaks -> <br/>
  html = html.replace(/\n\n/g, '</p><p class="text-zinc-400 text-[11px] leading-relaxed my-1">');
  html = html.replace(/\n/g, '<br/>');

  // Wrap in paragraph if not already wrapped
  if (!html.startsWith('<h') && !html.startsWith('<li') && !html.startsWith('<p')) {
    html = '<p class="text-zinc-400 text-[11px] leading-relaxed my-1">' + html + '</p>';
  }

  return html;
}

// ═══════════════════════════════════════════
// 子组件: 心理偏差趋势图
// ═══════════════════════════════════════════

const BIAS_CONFIG: { key: string; label: string; color: string }[] = [
  { key: 'FOMO', label: 'FOMO', color: '#ef4444' },
  { key: '恐慌', label: '恐慌', color: '#9ca3af' },
  { key: '贪婪', label: '贪婪', color: '#f59e0b' },
];

const PsychTrendChart: React.FC<{ data: PsychTrendPoint[] }> = ({ data }) => {
  if (!data.length) {
    return (
      <div className="glass-panel p-6 flex items-center justify-center text-zinc-500 text-sm min-h-[260px]">
        <div className="flex flex-col items-center gap-3">
          <Brain className="h-8 w-8 text-zinc-600" />
          <span>暂无心理偏差数据</span>
          <span className="text-[10px] text-zinc-600">执行一次 AI 复盘后将自动生成趋势数据</span>
        </div>
      </div>
    );
  }

  // 找出所有实际存在的 bias key（动态适配）
  const allKeys = new Set<string>();
  data.forEach(d => Object.keys(d.biases).forEach(k => allKeys.add(k)));
  const biasLines = BIAS_CONFIG.filter(b => allKeys.has(b.key));
  if (!biasLines.length) {
    // 如果预设 key 都不存在，取前 6 个数据中存在的 key 自动配色
    const extraColors = ['#8b5cf6', '#06b6d4', '#ec4899', '#f97316', '#84cc16', '#e11d48'];
    const dynamicKeys = Array.from(allKeys).slice(0, 6);
    dynamicKeys.forEach((k, i) => {
      biasLines.push({ key: k, label: k, color: extraColors[i] || '#a1a1aa' });
    });
  }

  // 构建 grade color strip 数据
  const gradeStrip = data.map(d => ({
    date: d.date,
    grade: d.grade,
    color: getGradeStripColor(d.grade),
  }));

  return (
    <div className="glass-panel p-4">
      <h3 className="text-xs font-bold text-zinc-300 flex items-center gap-2 mb-3">
        <Brain className="h-3.5 w-3.5 text-purple-400" />
        心理偏差趋势
      </h3>

      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={data}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 10, fill: '#71717a' }}
            tickFormatter={(v) => v?.slice(5) ?? ''}
            axisLine={{ stroke: 'rgba(255,255,255,0.06)' }}
            tickLine={false}
          />
          <YAxis
            domain={[0, 1]}
            tick={{ fontSize: 10, fill: '#71717a' }}
            tickFormatter={(v) => (v * 100).toFixed(0) + '%'}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#18181b',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: '8px',
              fontSize: '11px',
              color: '#e4e4e7',
            }}
            formatter={(value: number) => [(value * 100).toFixed(1) + '%', '']}
          />
          <Legend
            wrapperStyle={{ fontSize: '10px', color: '#a1a1aa' }}
            iconType="line"
          />
          {biasLines.map((b) => (
            <Line
              key={b.key}
              type="monotone"
              dataKey={`biases.${b.key}`}
              name={b.label}
              stroke={b.color}
              strokeWidth={1.5}
              dot={{ r: 2, fill: b.color }}
              connectNulls
            />
          ))}
        </LineChart>
      </ResponsiveContainer>

      {/* Grade Color Strip */}
      <div className="mt-3 flex gap-[2px] items-end h-4">
        {gradeStrip.map((g, i) => (
          <div
            key={i}
            className="flex-1 rounded-sm transition-opacity hover:opacity-80"
            style={{ backgroundColor: g.color, height: '100%' }}
            title={`${g.date}: ${g.grade}`}
          />
        ))}
      </div>
      <div className="flex justify-between mt-1">
        <span className="text-[9px] text-zinc-600">
          {gradeStrip.length > 0 ? gradeStrip[0].date : ''}
        </span>
        <span className="text-[9px] text-zinc-600 flex items-center gap-2">
          <span className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-sm bg-emerald-500" /> A</span>
          <span className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-sm bg-amber-500" /> B</span>
          <span className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-sm bg-rose-500" /> C/D</span>
        </span>
        <span className="text-[9px] text-zinc-600">
          {gradeStrip.length > 0 ? gradeStrip[gradeStrip.length - 1].date : ''}
        </span>
      </div>
    </div>
  );
};

// ═══════════════════════════════════════════
// 主页面组件
// ═══════════════════════════════════════════

const ReviewsPage: React.FC = () => {
  const today = new Date().toISOString().slice(0, 10);
  const ninetyDaysAgo = new Date(Date.now() - 90 * 86400000).toISOString().slice(0, 10);

  const [gradeFilter, setGradeFilter] = useState('');
  const [dateStart, setDateStart] = useState(ninetyDaysAgo);
  const [dateEnd, setDateEnd] = useState(today);

  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [reviewDetail, setReviewDetail] = useState<ReviewDetail | null>(null);
  const [psychTrends, setPsychTrends] = useState<PsychTrendPoint[]>([]);

  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [errorDetail, setErrorDetail] = useState<string | null>(null);

  // 加载列表
  const loadList = useCallback(async () => {
    setLoadingList(true);
    try {
      const data = await api.fetchReviewList({
        grade: gradeFilter || undefined,
        start: dateStart || undefined,
        end: dateEnd || undefined,
      });
      setReviews(data.reviews);
    } catch (err) {
      console.error('Failed to load reviews list:', err);
      setReviews([]);
    }
    setLoadingList(false);
  }, [gradeFilter, dateStart, dateEnd]);

  // 加载心理偏差趋势
  const loadTrends = useCallback(async () => {
    try {
      const data = await api.fetchPsychTrends();
      setPsychTrends(data.trends);
    } catch (err) {
      console.error('Failed to load psych trends:', err);
    }
  }, []);

  // 加载单篇详情
  const loadDetail = useCallback(async (date: string) => {
    setLoadingDetail(true);
    setErrorDetail(null);
    setReviewDetail(null);
    try {
      const data = await api.fetchReviewDetail(date);
      setReviewDetail(data);
    } catch (err) {
      console.error('Failed to load review detail:', err);
      setErrorDetail(err instanceof Error ? err.message : '加载失败');
    }
    setLoadingDetail(false);
  }, []);

  useEffect(() => { loadList(); }, [loadList]);
  useEffect(() => { loadTrends(); }, [loadTrends]);

  const handleSelectReview = (date: string) => {
    setSelectedDate(date);
    loadDetail(date);
  };

  // 初始无选中时的标题
  const showPlaceholder = !selectedDate && !reviewDetail && !loadingDetail;

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* ── 工具栏 ── */}
      <div className="shrink-0 flex items-center justify-between px-4 py-2 border-b border-white/5">
        <div className="flex items-center gap-3">
          <FileText className="h-4 w-4 text-purple-400" />
          <h1 className="text-sm font-bold text-zinc-200">AI 复盘中心</h1>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={gradeFilter}
            onChange={(e) => setGradeFilter(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300
                       focus:outline-none focus:border-purple-500/50 appearance-none cursor-pointer pr-6"
            style={{
              backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='10' fill='%2371717a' viewBox='0 0 16 16'%3E%3Cpath d='M4.646 5.646a.5.5 0 0 1 .708 0L8 8.293l2.646-2.647a.5.5 0 0 1 .708.708l-3 3a.5.5 0 0 1-.708 0l-3-3a.5.5 0 0 1 0-.708z'/%3E%3C/svg%3E")`,
              backgroundRepeat: 'no-repeat',
              backgroundPosition: 'right 4px center',
            }}
          >
            {GRADES.map((g) => (
              <option key={g || '__all'} value={g}>
                {GRADE_LABELS[g] || g || '全部评级'}
              </option>
            ))}
          </select>
          <Calendar className="h-3 w-3 text-zinc-500" />
          <input
            type="date"
            value={dateStart}
            onChange={(e) => setDateStart(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-purple-500/50 w-32"
          />
          <span className="text-zinc-600 text-xs">--</span>
          <input
            type="date"
            value={dateEnd}
            onChange={(e) => setDateEnd(e.target.value)}
            className="bg-zinc-900 border border-white/10 rounded px-2 py-1 text-[11px] text-zinc-300 font-mono
                       focus:outline-none focus:border-purple-500/50 w-32"
          />
          <button
            onClick={loadList}
            className="px-3 py-1 rounded bg-purple-500/10 border border-purple-500/20
                       text-[11px] text-purple-400 font-bold hover:bg-purple-500/20 transition-colors"
          >
            <Search className="h-3 w-3 inline mr-1" />
            搜索
          </button>
        </div>
      </div>

      {/* ── 主体: 左栏 + 右栏 ── */}
      <div className="flex-1 flex overflow-hidden min-h-0">
        {/* 左栏: 复盘列表 */}
        <div className="w-64 shrink-0 border-r border-white/5 flex flex-col overflow-hidden bg-zinc-950/50">
          <div className="shrink-0 px-3 py-2 text-[10px] text-zinc-500 font-mono">
            {reviews.length} 篇复盘
          </div>
          <div className="flex-1 overflow-y-auto">
            {loadingList ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="h-5 w-5 text-zinc-500 animate-spin" />
              </div>
            ) : reviews.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-8 px-3 gap-2">
                <AlertCircle className="h-6 w-6 text-zinc-600" />
                <span className="text-[11px] text-zinc-500 text-center">暂无复盘记录</span>
                <span className="text-[10px] text-zinc-600 text-center">
                  触发一次 AI 盘后复盘将自动生成
                </span>
              </div>
            ) : (
              reviews.map((r) => (
                <button
                  key={r.date}
                  onClick={() => handleSelectReview(r.date)}
                  className={`w-full text-left px-3 py-2.5 border-b border-white/[0.02] transition-colors
                    hover:bg-white/[0.03] ${
                      selectedDate === r.date
                        ? 'bg-purple-500/10 border-l-2 border-l-purple-500 border-r-0'
                        : 'border-l-2 border-l-transparent'
                    }`}
                >
                  <div className="flex items-center justify-between mb-0.5">
                    <span className="text-[11px] font-mono text-zinc-300">{r.date}</span>
                    <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${getGradeBg(r.grade)}`}>
                      {r.grade}
                    </span>
                  </div>
                  <div className="text-[10px] text-zinc-600 truncate leading-relaxed">
                    {r.preview || '(无内容)'}
                  </div>
                </button>
              ))
            )}
          </div>
        </div>

        {/* 右栏: 详情 / 占位 */}
        <div className="flex-1 overflow-y-auto p-4">
          {loadingDetail ? (
            <div className="flex items-center justify-center h-full">
              <div className="flex flex-col items-center gap-3">
                <Loader2 className="h-8 w-8 text-purple-400 animate-spin" />
                <span className="text-sm text-zinc-500">加载复盘详情...</span>
              </div>
            </div>
          ) : errorDetail ? (
            <div className="flex items-center justify-center h-full">
              <div className="flex flex-col items-center gap-3 text-center">
                <AlertCircle className="h-8 w-8 text-rose-400" />
                <span className="text-sm text-zinc-500">加载失败</span>
                <span className="text-[11px] text-zinc-600 font-mono">{errorDetail}</span>
              </div>
            </div>
          ) : showPlaceholder ? (
            <div className="flex items-center justify-center h-full">
              <div className="flex flex-col items-center gap-3 text-center">
                <FileText className="h-10 w-10 text-zinc-700" />
                <span className="text-sm text-zinc-500">选择左侧复盘查看详情</span>
                <span className="text-[10px] text-zinc-600">
                  点击任意一条复盘记录以阅读 AI 导师的专业分析
                </span>
              </div>
            </div>
          ) : reviewDetail ? (
            <div className="max-w-3xl mx-auto">
              {/* 标题区 */}
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-sm font-bold text-zinc-200 font-mono">
                    {reviewDetail.date} 复盘报告
                  </h2>
                  <div className="text-[10px] text-zinc-500 mt-0.5">
                    账户: {reviewDetail.accId}
                  </div>
                </div>
                <div className={`text-xs font-black px-3 py-1 rounded border ${getGradeBg(reviewDetail.grade)}`}>
                  {reviewDetail.grade}
                </div>
              </div>

              {/* Markdown 内容 */}
              <div
                className="glass-panel p-4 overflow-x-auto"
                dangerouslySetInnerHTML={{ __html: renderMarkdown(reviewDetail.rawReviewMd) }}
              />

              {/* 心理偏差标签 */}
              {Object.keys(reviewDetail.psychBiases).length > 0 && (
                <div className="mt-4 glass-panel p-4">
                  <h4 className="text-[10px] font-bold text-zinc-500 uppercase tracking-wider mb-2 flex items-center gap-2">
                    <Brain className="h-3 w-3 text-purple-400" />
                    当日心理偏差
                  </h4>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(reviewDetail.psychBiases).map(([key, val]) => (
                      <div
                        key={key}
                        className="bg-zinc-900/60 border border-white/5 rounded px-2.5 py-1.5"
                      >
                        <div className="text-[10px] text-zinc-500">{key}</div>
                        <div className="text-sm font-bold font-mono text-zinc-200">
                          {(val * 100).toFixed(1)}%
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : null}
        </div>
      </div>

      {/* ── 底部: 心理偏差趋势图 ── */}
      <div className="shrink-0 border-t border-white/5 px-4 py-3">
        <PsychTrendChart data={psychTrends} />
      </div>
    </div>
  );
};

export default ReviewsPage;
