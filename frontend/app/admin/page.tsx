'use client'

import { useState, useEffect } from 'react'
import { motion } from 'framer-motion'
import Link from 'next/link'
import { 
  Leaf, 
  ArrowLeft, 
  Database, 
  FileText, 
  Globe, 
  RefreshCw, 
  Download,
  Loader2,
  CheckCircle2,
  AlertCircle,
  ChevronRight,
  Search,
  Trash2,
  ExternalLink,
  Plus,
  Filter,
  BarChart3,
  TrendingUp
} from 'lucide-react'

interface Stats {
  total_episodes: number
  total_nodes: number
  total_edges: number
  research_papers: number
  website_pages: number
}

interface PaperStats {
  total_available: number
  total_ingested: number
  remaining: number
  percent_complete: number
}

interface Paper {
  id: string
  title: string
  abstract: string
  authors: { name: string }[]
  publication_date: string
  cited_by_count: number
  source: string
  is_ingested?: boolean
}

interface Episode {
  uuid: string
  name: string
  source_type: string
  created_at: string
  content_preview: string
}

interface IngestTask {
  task_id: string
  status: string
  progress: number
  total: number
  message: string
  details?: {
    new?: { url: string; title: string; type?: string }[]
    updated?: { url: string; title: string; type?: string }[]
    unchanged_count?: number
    total_in_database?: number
    pages?: { url: string; title: string; status: string; type?: string }[]
    crawled?: number
    ingested?: number
    pages_extracted?: number
    pdfs_extracted?: number
    pages_scanned?: number
    pdfs_scanned?: number
    total_ingested?: number
    total_failed?: number
  }
}

interface CrawledPage {
  uuid: string
  title: string
  url: string
  content_hash: string
  crawled_at: string
  type?: 'html' | 'pdf'
}

// Paper count options for the selector
const PAPER_COUNT_OPTIONS = [10, 25, 50, 100, 200]

export default function AdminPage() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [paperStats, setPaperStats] = useState<PaperStats | null>(null)
  const [episodes, setEpisodes] = useState<Episode[]>([])
  const [papers, setPapers] = useState<Paper[]>([])
  const [newPapers, setNewPapers] = useState<Paper[]>([])
  const [tasks, setTasks] = useState<IngestTask[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<'overview' | 'research' | 'website'>('overview')
  const [selectedPapers, setSelectedPapers] = useState<Set<string>>(new Set())
  const [scanningPapers, setScanningPapers] = useState(false)
  const [ingestingPapers, setIngestingPapers] = useState(false)
  const [crawling, setCrawling] = useState(false)
  const [crawlMaxPages, setCrawlMaxPages] = useState(100)
  const [includePdfs, setIncludePdfs] = useState(true)
  const [maxPdfs, setMaxPdfs] = useState(50)
  const [scanningChanges, setScanningChanges] = useState(false)
  const [crawledPages, setCrawledPages] = useState<CrawledPage[]>([])
  const [loadingPages, setLoadingPages] = useState(false)
  const [websiteSubTab, setWebsiteSubTab] = useState<'crawl' | 'pages' | 'changes'>('crawl')
  const [researchSubTab, setResearchSubTab] = useState<'scan' | 'new' | 'ingested'>('scan')
  
  // Paper count selector state
  const [paperCount, setPaperCount] = useState(25)
  const [checkExisting, setCheckExisting] = useState(true)
  const [loadingNewPapers, setLoadingNewPapers] = useState(false)

  useEffect(() => {
    fetchData()
    const interval = setInterval(fetchTasks, 5000)
    return () => clearInterval(interval)
  }, [])

  const fetchData = async () => {
    setLoading(true)
    try {
      const [statsRes, episodesRes, tasksRes, paperStatsRes] = await Promise.all([
        fetch('/api/admin/stats'),
        fetch('/api/admin/episodes?limit=20'),
        fetch('/api/ingest/tasks'),
        fetch('/api/admin/stats/papers').catch(() => null)
      ])

      if (statsRes.ok) {
        setStats(await statsRes.json())
      }
      if (episodesRes.ok) {
        const data = await episodesRes.json()
        setEpisodes(data.episodes || [])
      }
      if (tasksRes.ok) {
        const data = await tasksRes.json()
        setTasks(data.tasks || [])
      }
      if (paperStatsRes?.ok) {
        setPaperStats(await paperStatsRes.json())
      }
    } catch (err) {
      setError('Failed to fetch data')
    } finally {
      setLoading(false)
    }
  }

  const fetchTasks = async () => {
    try {
      const res = await fetch('/api/ingest/tasks')
      if (res.ok) {
        const data = await res.json()
        setTasks(data.tasks || [])
      }
    } catch (err) {
      // Silently fail for background task polling
    }
  }

  const fetchPaperStats = async () => {
    try {
      const res = await fetch('/api/admin/stats/papers')
      if (res.ok) {
        setPaperStats(await res.json())
      }
    } catch (err) {
      // Silently fail
    }
  }

  const scanOpenAlex = async () => {
    setScanningPapers(true)
    try {
      const res = await fetch(`/api/ingest/openalex/scan?page=1&per_page=${paperCount}&check_existing=${checkExisting}`)
      if (res.ok) {
        const data = await res.json()
        setPapers(data.papers || [])
        // Refresh paper stats after scan
        fetchPaperStats()
      } else {
        throw new Error('Failed to scan papers')
      }
    } catch (err) {
      setError('Failed to scan OpenAlex for papers')
    } finally {
      setScanningPapers(false)
    }
  }

  const fetchNewPapers = async () => {
    setLoadingNewPapers(true)
    try {
      const res = await fetch(`/api/ingest/openalex/new-papers?per_page=${paperCount}`)
      if (res.ok) {
        const data = await res.json()
        setNewPapers(data.new_papers || [])
        // Auto-select all new papers
        setSelectedPapers(new Set(data.new_papers?.map((p: Paper) => p.id) || []))
        fetchPaperStats()
      } else {
        throw new Error('Failed to fetch new papers')
      }
    } catch (err) {
      setError('Failed to fetch new papers')
    } finally {
      setLoadingNewPapers(false)
    }
  }

  const ingestSelectedPapers = async () => {
    if (selectedPapers.size === 0) return

    setIngestingPapers(true)
    try {
      const res = await fetch('/api/ingest/openalex/ingest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paper_ids: Array.from(selectedPapers) })
      })

      if (res.ok) {
        const data = await res.json()
        setSelectedPapers(new Set())
        fetchTasks()
        // Refresh stats after starting ingestion
        setTimeout(fetchPaperStats, 2000)
      } else {
        throw new Error('Failed to start ingestion')
      }
    } catch (err) {
      setError('Failed to ingest papers')
    } finally {
      setIngestingPapers(false)
    }
  }

  const startCrawl = async () => {
    setCrawling(true)
    try {
      const res = await fetch('/api/ingest/tavily/crawl', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          max_pages: crawlMaxPages,
          include_pdfs: includePdfs,
          max_pdfs: maxPdfs
        })
      })

      if (res.ok) {
        fetchTasks()
      } else {
        throw new Error('Failed to start crawl')
      }
    } catch (err) {
      setError('Failed to start website crawl')
    } finally {
      setCrawling(false)
    }
  }

  const scanForChanges = async () => {
    setScanningChanges(true)
    try {
      const res = await fetch('/api/ingest/tavily/scan-changes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          max_pages: crawlMaxPages,
          include_pdfs: includePdfs,
          max_pdfs: maxPdfs
        })
      })

      if (res.ok) {
        fetchTasks()
      } else {
        throw new Error('Failed to start change scan')
      }
    } catch (err) {
      setError('Failed to scan for changes')
    } finally {
      setScanningChanges(false)
    }
  }

  const fetchCrawledPages = async () => {
    setLoadingPages(true)
    try {
      const res = await fetch('/api/ingest/tavily/pages')
      if (res.ok) {
        const data = await res.json()
        setCrawledPages(data.pages || [])
      }
    } catch (err) {
      setError('Failed to fetch crawled pages')
    } finally {
      setLoadingPages(false)
    }
  }

  const deleteCrawledPage = async (url: string) => {
    if (!confirm('Are you sure you want to delete this page?')) return

    try {
      const res = await fetch(`/api/ingest/tavily/page?url=${encodeURIComponent(url)}`, { 
        method: 'DELETE' 
      })
      if (res.ok) {
        setCrawledPages(prev => prev.filter(p => p.url !== url))
        fetchData()
      } else {
        throw new Error('Failed to delete page')
      }
    } catch (err) {
      setError('Failed to delete page')
    }
  }

  const deleteEpisode = async (uuid: string) => {
    if (!confirm('Are you sure you want to delete this episode?')) return

    try {
      const res = await fetch(`/api/admin/episodes/${uuid}`, { method: 'DELETE' })
      if (res.ok) {
        setEpisodes(prev => prev.filter(e => e.uuid !== uuid))
        fetchData()
      } else {
        throw new Error('Failed to delete episode')
      }
    } catch (err) {
      setError('Failed to delete episode')
    }
  }

  const togglePaperSelection = (id: string) => {
    const newSelected = new Set(selectedPapers)
    if (newSelected.has(id)) {
      newSelected.delete(id)
    } else {
      newSelected.add(id)
    }
    setSelectedPapers(newSelected)
  }

  const selectAllPapers = (paperList: Paper[]) => {
    const availablePapers = paperList.filter(p => !p.is_ingested)
    if (selectedPapers.size === availablePapers.length) {
      setSelectedPapers(new Set())
    } else {
      setSelectedPapers(new Set(availablePapers.map(p => p.id)))
    }
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-50 bg-white/80 backdrop-blur-md border-b border-border">
        <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-4">
            <Link 
              href="/"
              className="flex items-center gap-2 text-muted-foreground hover:text-foreground transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
              <span className="text-sm">Back to Chat</span>
            </Link>
            <div className="h-6 w-px bg-border" />
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-teagasc-green to-teagasc-green-light flex items-center justify-center">
                <Leaf className="w-4 h-4 text-white" />
              </div>
              <div>
                <h1 className="font-display text-lg font-bold text-teagasc-green-dark">Admin Dashboard</h1>
              </div>
            </div>
          </div>
          
          <button
            onClick={fetchData}
            disabled={loading}
            className="flex items-center gap-2 px-3 py-2 rounded-lg bg-muted hover:bg-muted/80 transition-colors text-sm font-medium"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-8">
        {/* Error Alert */}
        {error && (
          <motion.div
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            className="mb-6 p-4 rounded-xl bg-red-50 border border-red-200 flex items-center justify-between"
          >
            <div className="flex items-center gap-3">
              <AlertCircle className="w-5 h-5 text-red-500" />
              <span className="text-red-800">{error}</span>
            </div>
            <button onClick={() => setError(null)} className="text-red-400 hover:text-red-600">
              ×
            </button>
          </motion.div>
        )}

        {/* Stats Cards */}
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-8">
          {[
            { label: 'Total Episodes', value: stats?.total_episodes || 0, icon: Database },
            { label: 'Knowledge Nodes', value: stats?.total_nodes || 0, icon: Database },
            { label: 'Relationships', value: stats?.total_edges || 0, icon: Database },
            { label: 'Research Papers', value: stats?.research_papers || 0, icon: FileText },
            { label: 'Website Pages', value: stats?.website_pages || 0, icon: Globe },
          ].map((stat, i) => (
            <motion.div
              key={stat.label}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.05 }}
              className="bg-white rounded-xl border border-border p-4 shadow-sm"
            >
              <div className="flex items-center gap-2 text-muted-foreground mb-1">
                <stat.icon className="w-4 h-4" />
                <span className="text-xs font-medium">{stat.label}</span>
              </div>
              <p className="text-2xl font-bold text-foreground">
                {loading ? '-' : stat.value.toLocaleString()}
              </p>
            </motion.div>
          ))}
        </div>

        {/* Paper Stats Banner (if available) */}
        {paperStats && (
          <motion.div
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            className="mb-6 p-4 rounded-xl bg-gradient-to-r from-teagasc-green/10 to-teagasc-gold/10 border border-teagasc-green/20"
          >
            <div className="flex items-center justify-between flex-wrap gap-4">
              <div className="flex items-center gap-3">
                <BarChart3 className="w-5 h-5 text-teagasc-green" />
                <div>
                  <p className="text-sm font-medium text-foreground">OpenAlex Paper Coverage</p>
                  <p className="text-xs text-muted-foreground">
                    {paperStats.total_ingested.toLocaleString()} of {paperStats.total_available.toLocaleString()} papers ingested
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-4">
                <div className="text-right">
                  <p className="text-2xl font-bold text-teagasc-green">{paperStats.percent_complete}%</p>
                  <p className="text-xs text-muted-foreground">Complete</p>
                </div>
                <div className="w-32 h-2 bg-gray-200 rounded-full overflow-hidden">
                  <div 
                    className="h-full bg-teagasc-green rounded-full transition-all duration-500"
                    style={{ width: `${paperStats.percent_complete}%` }}
                  />
                </div>
                <div className="text-right">
                  <p className="text-lg font-semibold text-teagasc-gold">{paperStats.remaining.toLocaleString()}</p>
                  <p className="text-xs text-muted-foreground">Remaining</p>
                </div>
              </div>
            </div>
          </motion.div>
        )}

        {/* Active Tasks */}
        {tasks.filter(t => t.status === 'running' || t.status === 'pending').length > 0 && (
          <div className="mb-8">
            <h2 className="text-lg font-display font-semibold mb-4">Active Tasks</h2>
            <div className="space-y-3">
              {tasks
                .filter(t => t.status === 'running' || t.status === 'pending')
                .map(task => (
                  <div key={task.task_id} className="bg-white rounded-xl border border-border p-4 shadow-sm">
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-medium text-sm">{task.message}</span>
                      <span className={`px-2 py-1 rounded text-xs font-medium ${
                        task.status === 'running' ? 'bg-blue-100 text-blue-700' : 'bg-yellow-100 text-yellow-700'
                      }`}>
                        {task.status}
                      </span>
                    </div>
                    <div className="w-full bg-muted rounded-full h-2">
                      <div 
                        className="bg-teagasc-green h-2 rounded-full transition-all duration-300"
                        style={{ width: `${task.total > 0 ? (task.progress / task.total) * 100 : 0}%` }}
                      />
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">
                      {task.progress} / {task.total}
                    </p>
                  </div>
                ))}
            </div>
          </div>
        )}

        {/* Tabs */}
        <div className="flex gap-2 mb-6 border-b border-border">
          {[
            { id: 'overview', label: 'Overview', icon: Database },
            { id: 'research', label: 'Research Papers', icon: FileText },
            { id: 'website', label: 'Website Crawler', icon: Globe },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
              className={`flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 transition-colors ${
                activeTab === tab.id
                  ? 'border-teagasc-green text-teagasc-green'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              }`}
            >
              <tab.icon className="w-4 h-4" />
              {tab.label}
            </button>
          ))}
        </div>

        {/* Tab Content */}
        {activeTab === 'overview' && (
          <div>
            <h2 className="text-lg font-display font-semibold mb-4">Recent Episodes</h2>
            {loading ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="w-8 h-8 animate-spin text-teagasc-green" />
              </div>
            ) : episodes.length === 0 ? (
              <div className="text-center py-12 bg-white rounded-xl border border-border">
                <Database className="w-12 h-12 text-muted-foreground mx-auto mb-3" />
                <p className="text-muted-foreground">No episodes in the database yet.</p>
                <p className="text-sm text-muted-foreground">Use the Research Papers or Website Crawler tabs to add data.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {episodes.map((episode) => (
                  <div key={episode.uuid} className="bg-white rounded-xl border border-border p-4 shadow-sm">
                    <div className="flex items-start justify-between">
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-1">
                          <h3 className="font-medium text-foreground truncate">{episode.name}</h3>
                          <span className={`shrink-0 px-2 py-0.5 rounded text-xs font-medium ${
                            episode.source_type === 'research' 
                              ? 'bg-teagasc-green/10 text-teagasc-green' 
                              : 'bg-teagasc-gold/20 text-teagasc-earth'
                          }`}>
                            {episode.source_type === 'research' ? 'Research' : 'Website'}
                          </span>
                        </div>
                        <p className="text-sm text-muted-foreground line-clamp-2">{episode.content_preview}</p>
                        <p className="text-xs text-muted-foreground mt-1">
                          Added: {new Date(episode.created_at).toLocaleDateString()}
                        </p>
                      </div>
                      <button
                        onClick={() => deleteEpisode(episode.uuid)}
                        className="ml-4 p-2 rounded-lg hover:bg-red-50 text-muted-foreground hover:text-red-500 transition-colors"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeTab === 'research' && (
          <div>
            {/* Research Sub-tabs */}
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-display font-semibold">OpenAlex Research Papers</h2>
              <div className="flex items-center gap-2 bg-muted rounded-lg p-1">
                {[
                  { id: 'scan', label: 'Scan Papers' },
                  { id: 'new', label: 'New Papers' },
                  { id: 'ingested', label: 'Ingested' },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    onClick={() => {
                      setResearchSubTab(tab.id as any)
                      if (tab.id === 'new') fetchNewPapers()
                    }}
                    className={`px-3 py-1.5 rounded-md text-sm font-medium transition-colors ${
                      researchSubTab === tab.id
                        ? 'bg-white shadow text-foreground'
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            {researchSubTab === 'scan' && (
              <>
                {/* Paper Count Selector */}
                <div className="bg-white rounded-xl border border-border p-4 shadow-sm mb-6">
                  <h3 className="font-medium mb-3">Scan Settings</h3>
                  <div className="flex flex-wrap items-end gap-4">
                    <div>
                      <label className="block text-sm font-medium text-muted-foreground mb-1">
                        Papers to Fetch
                      </label>
                      <select
                        value={paperCount}
                        onChange={(e) => setPaperCount(parseInt(e.target.value))}
                        className="px-3 py-2 rounded-lg border border-border focus:border-teagasc-green focus:ring-2 focus:ring-teagasc-green/20 outline-none"
                      >
                        {PAPER_COUNT_OPTIONS.map((count) => (
                          <option key={count} value={count}>{count} papers</option>
                        ))}
                      </select>
                    </div>
                    <label className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={checkExisting}
                        onChange={(e) => setCheckExisting(e.target.checked)}
                        className="w-4 h-4 rounded border-border text-teagasc-green focus:ring-teagasc-green"
                      />
                      <span className="text-sm">Mark already ingested papers</span>
                    </label>
                    <div className="flex-1" />
                    {selectedPapers.size > 0 && (
                      <button
                        onClick={ingestSelectedPapers}
                        disabled={ingestingPapers}
                        className="flex items-center gap-2 px-4 py-2 rounded-lg bg-teagasc-green text-white hover:bg-teagasc-green-light transition-colors disabled:opacity-50"
                      >
                        {ingestingPapers ? (
                          <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                          <Download className="w-4 h-4" />
                        )}
                        Ingest {selectedPapers.size} Papers
                      </button>
                    )}
                    <button
                      onClick={scanOpenAlex}
                      disabled={scanningPapers}
                      className="flex items-center gap-2 px-4 py-2 rounded-lg bg-muted hover:bg-muted/80 transition-colors disabled:opacity-50"
                    >
                      {scanningPapers ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <Search className="w-4 h-4" />
                      )}
                      Scan for Papers
                    </button>
                  </div>
                </div>

                {papers.length === 0 ? (
                  <div className="text-center py-12 bg-white rounded-xl border border-border">
                    <FileText className="w-12 h-12 text-muted-foreground mx-auto mb-3" />
                    <p className="text-muted-foreground">Click &quot;Scan for Papers&quot; to find Teagasc research papers.</p>
                    <p className="text-sm text-muted-foreground mt-1">
                      Papers are sorted by citation count (most cited first).
                    </p>
                  </div>
                ) : (
                  <div>
                    <div className="flex items-center justify-between mb-3 px-4">
                      <label className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={selectedPapers.size === papers.filter(p => !p.is_ingested).length && papers.some(p => !p.is_ingested)}
                          onChange={() => selectAllPapers(papers)}
                          className="rounded border-border"
                        />
                        Select All New
                      </label>
                      <p className="text-sm text-muted-foreground">
                        {papers.length} papers found
                        {checkExisting && ` (${papers.filter(p => p.is_ingested).length} already ingested)`}
                      </p>
                    </div>
                    <div className="space-y-3">
                      {papers.map((paper) => (
                        <div 
                          key={paper.id} 
                          className={`bg-white rounded-xl border p-4 shadow-sm cursor-pointer transition-colors ${
                            paper.is_ingested 
                              ? 'border-gray-200 bg-gray-50 opacity-60'
                              : selectedPapers.has(paper.id) 
                                ? 'border-teagasc-green bg-teagasc-green/5' 
                                : 'border-border'
                          }`}
                          onClick={() => !paper.is_ingested && togglePaperSelection(paper.id)}
                        >
                          <div className="flex items-start gap-4">
                            <input
                              type="checkbox"
                              checked={selectedPapers.has(paper.id)}
                              disabled={paper.is_ingested}
                              onChange={() => togglePaperSelection(paper.id)}
                              className="mt-1 rounded border-border disabled:opacity-50"
                              onClick={(e) => e.stopPropagation()}
                            />
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center gap-2 mb-1">
                                <h3 className="font-medium text-foreground">{paper.title}</h3>
                                {paper.is_ingested && (
                                  <span className="shrink-0 px-2 py-0.5 rounded text-xs font-medium bg-green-100 text-green-700">
                                    Ingested
                                  </span>
                                )}
                              </div>
                              <p className="text-sm text-muted-foreground line-clamp-2 mb-2">
                                {paper.abstract || 'No abstract available'}
                              </p>
                              <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                                <span>{paper.authors?.slice(0, 3).map(a => a.name).join(', ')}</span>
                                <span>•</span>
                                <span>{paper.publication_date}</span>
                                <span>•</span>
                                <span>{paper.cited_by_count} citations</span>
                                {paper.source && (
                                  <>
                                    <span>•</span>
                                    <span>{paper.source}</span>
                                  </>
                                )}
                              </div>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}

            {researchSubTab === 'new' && (
              <div>
                <div className="bg-white rounded-xl border border-border p-4 shadow-sm mb-6">
                  <div className="flex items-center justify-between">
                    <div>
                      <h3 className="font-medium">Find New Papers</h3>
                      <p className="text-sm text-muted-foreground">
                        Fetch papers from OpenAlex that aren&apos;t in your database yet.
                      </p>
                    </div>
                    <div className="flex items-center gap-3">
                      <select
                        value={paperCount}
                        onChange={(e) => setPaperCount(parseInt(e.target.value))}
                        className="px-3 py-2 rounded-lg border border-border focus:border-teagasc-green focus:ring-2 focus:ring-teagasc-green/20 outline-none"
                      >
                        {PAPER_COUNT_OPTIONS.map((count) => (
                          <option key={count} value={count}>Check {count} papers</option>
                        ))}
                      </select>
                      <button
                        onClick={fetchNewPapers}
                        disabled={loadingNewPapers}
                        className="flex items-center gap-2 px-4 py-2 rounded-lg bg-teagasc-gold text-white hover:bg-teagasc-gold/90 transition-colors disabled:opacity-50"
                      >
                        {loadingNewPapers ? (
                          <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                          <TrendingUp className="w-4 h-4" />
                        )}
                        Find New Papers
                      </button>
                    </div>
                  </div>
                </div>

                {newPapers.length === 0 ? (
                  <div className="text-center py-12 bg-white rounded-xl border border-border">
                    <Plus className="w-12 h-12 text-muted-foreground mx-auto mb-3" />
                    <p className="text-muted-foreground">Click &quot;Find New Papers&quot; to discover papers not in your database.</p>
                  </div>
                ) : (
                  <div>
                    <div className="flex items-center justify-between mb-3 px-4">
                      <label className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={selectedPapers.size === newPapers.length && newPapers.length > 0}
                          onChange={() => selectAllPapers(newPapers)}
                          className="rounded border-border"
                        />
                        Select All ({newPapers.length})
                      </label>
                      {selectedPapers.size > 0 && (
                        <button
                          onClick={ingestSelectedPapers}
                          disabled={ingestingPapers}
                          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-teagasc-green text-white hover:bg-teagasc-green-light transition-colors disabled:opacity-50"
                        >
                          {ingestingPapers ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                          ) : (
                            <Download className="w-4 h-4" />
                          )}
                          Ingest {selectedPapers.size} New Papers
                        </button>
                      )}
                    </div>
                    <div className="space-y-3">
                      {newPapers.map((paper) => (
                        <div 
                          key={paper.id} 
                          className={`bg-white rounded-xl border p-4 shadow-sm cursor-pointer transition-colors ${
                            selectedPapers.has(paper.id) ? 'border-teagasc-green bg-teagasc-green/5' : 'border-border'
                          }`}
                          onClick={() => togglePaperSelection(paper.id)}
                        >
                          <div className="flex items-start gap-4">
                            <input
                              type="checkbox"
                              checked={selectedPapers.has(paper.id)}
                              onChange={() => togglePaperSelection(paper.id)}
                              className="mt-1 rounded border-border"
                              onClick={(e) => e.stopPropagation()}
                            />
                            <div className="flex-1 min-w-0">
                              <h3 className="font-medium text-foreground mb-1">{paper.title}</h3>
                              <p className="text-sm text-muted-foreground line-clamp-2 mb-2">
                                {paper.abstract || 'No abstract available'}
                              </p>
                              <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                                <span>{paper.authors?.slice(0, 3).map(a => a.name).join(', ')}</span>
                                <span>•</span>
                                <span>{paper.publication_date}</span>
                                <span>•</span>
                                <span>{paper.cited_by_count} citations</span>
                              </div>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {researchSubTab === 'ingested' && (
              <div>
                <div className="text-center py-12 bg-white rounded-xl border border-border">
                  <FileText className="w-12 h-12 text-muted-foreground mx-auto mb-3" />
                  <p className="text-muted-foreground">
                    View ingested papers in the Overview tab.
                  </p>
                  <p className="text-sm text-muted-foreground mt-1">
                    {stats?.research_papers || 0} research papers in database
                  </p>
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === 'website' && (
          <div>
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-display font-semibold">Teagasc Website Crawler</h2>
              <div className="flex items-center gap-2 bg-muted rounded-lg p-1">
                {[
                  { id: 'crawl', label: 'Crawl' },
                  { id: 'pages', label: 'Crawled Pages' },
                  { id: 'changes', label: 'Scan Changes' },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    onClick={() => {
                      setWebsiteSubTab(tab.id as any)
                      if (tab.id === 'pages') fetchCrawledPages()
                    }}
                    className={`px-3 py-1.5 rounded-md text-sm font-medium transition-colors ${
                      websiteSubTab === tab.id
                        ? 'bg-white shadow text-foreground'
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            {websiteSubTab === 'crawl' && (
              <>
                <div className="bg-white rounded-xl border border-border p-6 shadow-sm mb-6">
                  <h3 className="font-medium mb-4">Start a Full Website Crawl</h3>
                  <p className="text-sm text-muted-foreground mb-4">
                    This will discover all pages and PDFs on teagasc.ie using Tavily&apos;s Map API, then extract content from each.
                    Only new or updated content will be ingested to avoid duplicates.
                  </p>
                  
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
                    <div>
                      <label className="block text-sm font-medium text-muted-foreground mb-1">
                        Max HTML Pages
                      </label>
                      <input
                        type="number"
                        value={crawlMaxPages}
                        onChange={(e) => setCrawlMaxPages(parseInt(e.target.value) || 100)}
                        min={10}
                        max={1000}
                        className="w-full px-3 py-2 rounded-lg border border-border focus:border-teagasc-green focus:ring-2 focus:ring-teagasc-green/20 outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-muted-foreground mb-1">
                        Max PDFs
                      </label>
                      <input
                        type="number"
                        value={maxPdfs}
                        onChange={(e) => setMaxPdfs(parseInt(e.target.value) || 50)}
                        min={0}
                        max={500}
                        disabled={!includePdfs}
                        className="w-full px-3 py-2 rounded-lg border border-border focus:border-teagasc-green focus:ring-2 focus:ring-teagasc-green/20 outline-none disabled:opacity-50 disabled:bg-muted"
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-between mb-4">
                    <label className="flex items-center gap-3 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={includePdfs}
                        onChange={(e) => setIncludePdfs(e.target.checked)}
                        className="w-4 h-4 rounded border-border text-teagasc-green focus:ring-teagasc-green"
                      />
                      <div>
                        <span className="font-medium text-sm">Include PDFs</span>
                        <p className="text-xs text-muted-foreground">Download and extract text from PDF documents</p>
                      </div>
                    </label>
                    <button
                      onClick={startCrawl}
                      disabled={crawling}
                      className="flex items-center gap-2 px-6 py-2 rounded-lg bg-teagasc-green text-white hover:bg-teagasc-green-light transition-colors disabled:opacity-50"
                    >
                      {crawling ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <Globe className="w-4 h-4" />
                      )}
                      Start Full Crawl
                    </button>
                  </div>
                </div>

                <div className="bg-muted/30 rounded-xl p-6">
                  <h3 className="font-medium mb-2">How the Crawler Works</h3>
                  <ul className="text-sm text-muted-foreground space-y-2">
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-teagasc-green" />
                      <strong>Step 1:</strong> Maps entire teagasc.ie website to discover all URLs
                    </li>
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-teagasc-green" />
                      <strong>Step 2:</strong> Separates HTML pages from PDF documents
                    </li>
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-teagasc-green" />
                      <strong>Step 3:</strong> Extracts content from HTML pages via Tavily
                    </li>
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-teagasc-green" />
                      <strong>Step 4:</strong> Downloads and extracts text from PDF files
                    </li>
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-teagasc-green" />
                      <strong>Step 5:</strong> Compares with database to detect new/updated content
                    </li>
                    <li className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-teagasc-green" />
                      <strong>Step 6:</strong> Ingests only new or changed content into Graphiti
                    </li>
                  </ul>
                </div>
              </>
            )}

            {websiteSubTab === 'pages' && (
              <div>
                <div className="flex items-center justify-between mb-4">
                  <p className="text-sm text-muted-foreground">
                    {crawledPages.length} pages in database
                  </p>
                  <button
                    onClick={fetchCrawledPages}
                    disabled={loadingPages}
                    className="flex items-center gap-2 px-3 py-2 rounded-lg bg-muted hover:bg-muted/80 transition-colors text-sm"
                  >
                    <RefreshCw className={`w-4 h-4 ${loadingPages ? 'animate-spin' : ''}`} />
                    Refresh
                  </button>
                </div>

                {loadingPages ? (
                  <div className="flex items-center justify-center py-12">
                    <Loader2 className="w-8 h-8 animate-spin text-teagasc-green" />
                  </div>
                ) : crawledPages.length === 0 ? (
                  <div className="text-center py-12 bg-white rounded-xl border border-border">
                    <Globe className="w-12 h-12 text-muted-foreground mx-auto mb-3" />
                    <p className="text-muted-foreground">No website pages crawled yet.</p>
                    <p className="text-sm text-muted-foreground">Use the Crawl tab to start crawling teagasc.ie</p>
                  </div>
                ) : (
                  <div className="space-y-2 max-h-[600px] overflow-y-auto">
                    {crawledPages.map((page) => (
                      <div key={page.uuid} className="bg-white rounded-lg border border-border p-3 shadow-sm">
                        <div className="flex items-start justify-between gap-4">
                          <div className="flex items-start gap-3 flex-1 min-w-0">
                            <div className={`shrink-0 w-8 h-8 rounded-lg flex items-center justify-center ${
                              page.type === 'pdf' || page.url?.toLowerCase().endsWith('.pdf')
                                ? 'bg-red-100 text-red-600'
                                : 'bg-teagasc-green/10 text-teagasc-green'
                            }`}>
                              {page.type === 'pdf' || page.url?.toLowerCase().endsWith('.pdf') ? (
                                <FileText className="w-4 h-4" />
                              ) : (
                                <Globe className="w-4 h-4" />
                              )}
                            </div>
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center gap-2">
                                <h4 className="font-medium text-sm truncate">{page.title}</h4>
                                <span className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-medium ${
                                  page.type === 'pdf' || page.url?.toLowerCase().endsWith('.pdf')
                                    ? 'bg-red-100 text-red-700'
                                    : 'bg-teagasc-green/10 text-teagasc-green'
                                }`}>
                                  {page.type === 'pdf' || page.url?.toLowerCase().endsWith('.pdf') ? 'PDF' : 'HTML'}
                                </span>
                              </div>
                              <a 
                                href={page.url} 
                                target="_blank" 
                                rel="noopener noreferrer"
                                className="text-xs text-teagasc-green hover:underline flex items-center gap-1 truncate"
                              >
                                {page.url}
                                <ExternalLink className="w-3 h-3 shrink-0" />
                              </a>
                              <p className="text-xs text-muted-foreground mt-1">
                                Crawled: {new Date(page.crawled_at).toLocaleString()}
                              </p>
                            </div>
                          </div>
                          <button
                            onClick={() => deleteCrawledPage(page.url)}
                            className="p-1.5 rounded hover:bg-red-50 text-muted-foreground hover:text-red-500 transition-colors"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {websiteSubTab === 'changes' && (
              <div>
                <div className="bg-white rounded-xl border border-border p-6 shadow-sm mb-6">
                  <h3 className="font-medium mb-4">Scan for Website Changes</h3>
                  <p className="text-sm text-muted-foreground mb-4">
                    This will crawl the website (pages &amp; PDFs) and compare against your database to detect:
                  </p>
                  <ul className="text-sm text-muted-foreground mb-4 space-y-1">
                    <li className="flex items-center gap-2">
                      <span className="w-3 h-3 rounded-full bg-green-500" />
                      New pages/PDFs that haven&apos;t been crawled yet
                    </li>
                    <li className="flex items-center gap-2">
                      <span className="w-3 h-3 rounded-full bg-yellow-500" />
                      Updated pages/PDFs with changed content
                    </li>
                    <li className="flex items-center gap-2">
                      <span className="w-3 h-3 rounded-full bg-gray-400" />
                      Unchanged content (already up to date)
                    </li>
                  </ul>
                  
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
                    <div>
                      <label className="block text-sm font-medium text-muted-foreground mb-1">
                        Max HTML Pages
                      </label>
                      <input
                        type="number"
                        value={crawlMaxPages}
                        onChange={(e) => setCrawlMaxPages(parseInt(e.target.value) || 100)}
                        min={10}
                        max={500}
                        className="w-full px-3 py-2 rounded-lg border border-border focus:border-teagasc-green focus:ring-2 focus:ring-teagasc-green/20 outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-muted-foreground mb-1">
                        Max PDFs
                      </label>
                      <input
                        type="number"
                        value={maxPdfs}
                        onChange={(e) => setMaxPdfs(parseInt(e.target.value) || 50)}
                        min={0}
                        max={200}
                        disabled={!includePdfs}
                        className="w-full px-3 py-2 rounded-lg border border-border focus:border-teagasc-green focus:ring-2 focus:ring-teagasc-green/20 outline-none disabled:opacity-50 disabled:bg-muted"
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-between">
                    <label className="flex items-center gap-3 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={includePdfs}
                        onChange={(e) => setIncludePdfs(e.target.checked)}
                        className="w-4 h-4 rounded border-border text-teagasc-green focus:ring-teagasc-green"
                      />
                      <span className="font-medium text-sm">Include PDFs in scan</span>
                    </label>
                    <button
                      onClick={scanForChanges}
                      disabled={scanningChanges}
                      className="flex items-center gap-2 px-6 py-2 rounded-lg bg-teagasc-gold text-white hover:bg-teagasc-gold/90 transition-colors disabled:opacity-50"
                    >
                      {scanningChanges ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <Search className="w-4 h-4" />
                      )}
                      Scan for Changes
                    </button>
                  </div>
                </div>

                {/* Show change scan results from completed tasks */}
                {tasks.filter(t => t.status === 'completed' && t.details?.new !== undefined).length > 0 && (
                  <div className="bg-white rounded-xl border border-border p-6 shadow-sm">
                    <h3 className="font-medium mb-4">Latest Scan Results</h3>
                    {tasks
                      .filter(t => t.status === 'completed' && t.details?.new !== undefined)
                      .slice(0, 1)
                      .map(task => (
                        <div key={task.task_id}>
                          <p className="text-sm text-muted-foreground mb-4">{task.message}</p>
                          
                          {task.details?.new && task.details.new.length > 0 && (
                            <div className="mb-4">
                              <h4 className="text-sm font-medium flex items-center gap-2 mb-2">
                                <span className="w-3 h-3 rounded-full bg-green-500" />
                                New Items ({task.details.new.length})
                              </h4>
                              <div className="space-y-1 max-h-40 overflow-y-auto">
                                {task.details.new.map((page, i) => (
                                  <div key={i} className="text-sm text-muted-foreground pl-5 flex items-center gap-2">
                                    <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                                      page.type === 'pdf' ? 'bg-red-100 text-red-700' : 'bg-teagasc-green/10 text-teagasc-green'
                                    }`}>
                                      {page.type === 'pdf' ? 'PDF' : 'HTML'}
                                    </span>
                                    {page.title} - <span className="text-xs">{page.url}</span>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}

                          {task.details?.updated && task.details.updated.length > 0 && (
                            <div className="mb-4">
                              <h4 className="text-sm font-medium flex items-center gap-2 mb-2">
                                <span className="w-3 h-3 rounded-full bg-yellow-500" />
                                Updated Items ({task.details.updated.length})
                              </h4>
                              <div className="space-y-1 max-h-40 overflow-y-auto">
                                {task.details.updated.map((page, i) => (
                                  <div key={i} className="text-sm text-muted-foreground pl-5 flex items-center gap-2">
                                    <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                                      page.type === 'pdf' ? 'bg-red-100 text-red-700' : 'bg-teagasc-green/10 text-teagasc-green'
                                    }`}>
                                      {page.type === 'pdf' ? 'PDF' : 'HTML'}
                                    </span>
                                    {page.title} - <span className="text-xs">{page.url}</span>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}

                          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                            <span>{task.details?.unchanged_count || 0} unchanged</span>
                            <span>&bull;</span>
                            <span>{task.details?.total_in_database || 0} total in database</span>
                            {(task.details?.pages_scanned || task.details?.pdfs_scanned) && (
                              <>
                                <span>&bull;</span>
                                <span>Scanned: {task.details?.pages_scanned || 0} pages, {task.details?.pdfs_scanned || 0} PDFs</span>
                              </>
                            )}
                          </div>
                        </div>
                      ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
