'use client'

import { useState, useRef, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { Send, Loader2, Leaf, BookOpen, ExternalLink, AlertCircle, Menu, X } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import Link from 'next/link'

interface Citation {
  title: string
  source_type: string
  url?: string
  snippet: string
}

interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: Citation[]
  timestamp: Date
}

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [menuOpen, setMenuOpen] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!input.trim() || isLoading) return

    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: input.trim(),
      timestamp: new Date()
    }

    setMessages(prev => [...prev, userMessage])
    setInput('')
    setIsLoading(true)
    setError(null)

    try {
      const response = await fetch('/api/chat/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          message: userMessage.content,
          conversation_id: conversationId
        })
      })

      if (response.status === 429) {
        throw new Error('Rate limit exceeded. Please wait a moment before asking another question.')
      }

      if (!response.ok) {
        const errorData = await response.json()
        throw new Error(errorData.detail || 'Failed to get response')
      }

      const data = await response.json()

      const assistantMessage: Message = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: data.response,
        citations: data.citations,
        timestamp: new Date()
      }

      setMessages(prev => [...prev, assistantMessage])
      setConversationId(data.conversation_id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'An error occurred')
    } finally {
      setIsLoading(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit(e)
    }
  }

  const exampleQuestions = [
    "What are the best practices for dairy farming in Ireland?",
    "How can I improve soil health on my farm?",
    "What grants are available for sustainable farming?",
    "When is the best time to plant winter wheat?"
  ]

  return (
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="sticky top-0 z-50 bg-white/80 backdrop-blur-md border-b border-border">
        <div className="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-teagasc-green to-teagasc-green-light flex items-center justify-center shadow-lg shadow-teagasc-green/20">
              <Leaf className="w-6 h-6 text-white" />
            </div>
            <div>
              <h1 className="font-display text-xl font-bold text-teagasc-green-dark">TeagAsk</h1>
              <p className="text-xs text-muted-foreground">Teagasc AI Assistant</p>
            </div>
          </div>
          
          {/* Desktop nav */}
          <nav className="hidden md:flex items-center gap-6">
            <Link 
              href="/admin" 
              className="text-sm font-medium text-muted-foreground hover:text-teagasc-green transition-colors"
            >
              Admin Dashboard
            </Link>
            <a 
              href="https://www.teagasc.ie" 
              target="_blank" 
              rel="noopener noreferrer"
              className="text-sm font-medium text-muted-foreground hover:text-teagasc-green transition-colors flex items-center gap-1"
            >
              Teagasc.ie
              <ExternalLink className="w-3 h-3" />
            </a>
          </nav>

          {/* Mobile menu button */}
          <button 
            className="md:hidden p-2 rounded-lg hover:bg-muted transition-colors"
            onClick={() => setMenuOpen(!menuOpen)}
          >
            {menuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>

        {/* Mobile menu */}
        <AnimatePresence>
          {menuOpen && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="md:hidden border-t border-border bg-white"
            >
              <nav className="px-4 py-3 flex flex-col gap-2">
                <Link 
                  href="/admin" 
                  className="text-sm font-medium text-muted-foreground hover:text-teagasc-green transition-colors py-2"
                  onClick={() => setMenuOpen(false)}
                >
                  Admin Dashboard
                </Link>
                <a 
                  href="https://www.teagasc.ie" 
                  target="_blank" 
                  rel="noopener noreferrer"
                  className="text-sm font-medium text-muted-foreground hover:text-teagasc-green transition-colors py-2 flex items-center gap-1"
                >
                  Teagasc.ie
                  <ExternalLink className="w-3 h-3" />
                </a>
              </nav>
            </motion.div>
          )}
        </AnimatePresence>
      </header>

      {/* Main chat area */}
      <main className="flex-1 max-w-4xl w-full mx-auto px-4 py-6 flex flex-col">
        {messages.length === 0 ? (
          // Welcome screen
          <div className="flex-1 flex flex-col items-center justify-center text-center px-4">
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6 }}
            >
              <div className="w-20 h-20 rounded-2xl bg-gradient-to-br from-teagasc-green to-teagasc-green-light flex items-center justify-center shadow-2xl shadow-teagasc-green/30 mb-6">
                <Leaf className="w-10 h-10 text-white" />
              </div>
            </motion.div>

            <motion.h2 
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.1 }}
              className="font-display text-3xl md:text-4xl font-bold text-teagasc-green-dark mb-3"
            >
              Welcome to TeagAsk
            </motion.h2>

            <motion.p 
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.2 }}
              className="text-muted-foreground max-w-lg mb-8"
            >
              Your AI assistant for all things Irish agriculture. Ask questions about farming practices, 
              research, grants, and more from Teagasc&apos;s extensive knowledge base.
            </motion.p>

            <motion.div 
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.3 }}
              className="w-full max-w-2xl"
            >
              <p className="text-sm font-medium text-muted-foreground mb-3">Try asking:</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {exampleQuestions.map((question, index) => (
                  <button
                    key={index}
                    onClick={() => setInput(question)}
                    className="text-left p-4 rounded-xl border border-border bg-white hover:border-teagasc-green/50 hover:shadow-md transition-all duration-200 group"
                  >
                    <span className="text-sm text-foreground group-hover:text-teagasc-green transition-colors">
                      {question}
                    </span>
                  </button>
                ))}
              </div>
            </motion.div>
          </div>
        ) : (
          // Chat messages
          <div className="flex-1 overflow-y-auto space-y-6 pb-4">
            <AnimatePresence initial={false}>
              {messages.map((message, index) => (
                <motion.div
                  key={message.id}
                  initial={{ opacity: 0, y: 20 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.3 }}
                  className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[85%] ${
                      message.role === 'user'
                        ? 'bg-teagasc-green text-white rounded-2xl rounded-tr-sm px-5 py-3'
                        : 'bg-white border border-border rounded-2xl rounded-tl-sm px-5 py-4 shadow-sm'
                    }`}
                  >
                    {message.role === 'assistant' ? (
                      <div className="markdown-content">
                        <ReactMarkdown>{message.content}</ReactMarkdown>
                      </div>
                    ) : (
                      <p className="whitespace-pre-wrap">{message.content}</p>
                    )}

                    {/* Citations */}
                    {message.citations && message.citations.length > 0 && (
                      <div className="mt-4 pt-4 border-t border-border">
                        <p className="text-xs font-medium text-muted-foreground mb-2 flex items-center gap-1">
                          <BookOpen className="w-3 h-3" />
                          Sources
                        </p>
                        <div className="space-y-2">
                          {message.citations.map((citation, i) => (
                            <div
                              key={i}
                              className="text-xs p-2 rounded-lg bg-muted/50"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <span className="font-medium text-foreground line-clamp-1">
                                  {citation.title}
                                </span>
                                <span className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-medium ${
                                  citation.source_type === 'research_paper' 
                                    ? 'bg-teagasc-green/10 text-teagasc-green' 
                                    : 'bg-teagasc-gold/20 text-teagasc-earth'
                                }`}>
                                  {citation.source_type === 'research_paper' ? 'Research' : 'Website'}
                                </span>
                              </div>
                              {citation.url && (
                                <a
                                  href={citation.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-teagasc-green hover:underline flex items-center gap-1 mt-1"
                                >
                                  View source
                                  <ExternalLink className="w-2.5 h-2.5" />
                                </a>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>

            {/* Loading indicator */}
            {isLoading && (
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                className="flex justify-start"
              >
                <div className="bg-white border border-border rounded-2xl rounded-tl-sm px-5 py-4 shadow-sm">
                  <div className="typing-indicator text-teagasc-green">
                    <span></span>
                    <span></span>
                    <span></span>
                  </div>
                </div>
              </motion.div>
            )}

            <div ref={messagesEndRef} />
          </div>
        )}

        {/* Error message */}
        <AnimatePresence>
          {error && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 10 }}
              className="mb-4 p-4 rounded-xl bg-red-50 border border-red-200 flex items-start gap-3"
            >
              <AlertCircle className="w-5 h-5 text-red-500 shrink-0 mt-0.5" />
              <div>
                <p className="text-sm font-medium text-red-800">Error</p>
                <p className="text-sm text-red-600">{error}</p>
              </div>
              <button 
                onClick={() => setError(null)}
                className="ml-auto text-red-400 hover:text-red-600"
              >
                <X className="w-4 h-4" />
              </button>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Input form */}
        <form onSubmit={handleSubmit} className="sticky bottom-0 bg-gradient-to-t from-background via-background to-transparent pt-4">
          <div className="relative bg-white rounded-2xl border border-border shadow-lg shadow-black/5 focus-within:border-teagasc-green focus-within:ring-2 focus-within:ring-teagasc-green/20 transition-all">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask about Irish agriculture, farming practices, research..."
              rows={1}
              className="w-full px-5 py-4 pr-14 bg-transparent resize-none focus:outline-none placeholder:text-muted-foreground/60 max-h-40"
              style={{ minHeight: '56px' }}
              disabled={isLoading}
            />
            <button
              type="submit"
              disabled={!input.trim() || isLoading}
              className="absolute right-3 bottom-3 w-10 h-10 rounded-xl bg-teagasc-green text-white flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed hover:bg-teagasc-green-light transition-colors shadow-lg shadow-teagasc-green/20"
            >
              {isLoading ? (
                <Loader2 className="w-5 h-5 animate-spin" />
              ) : (
                <Send className="w-5 h-5" />
              )}
            </button>
          </div>
          <p className="text-xs text-center text-muted-foreground mt-3">
            TeagAsk provides information from Teagasc research and resources. For critical decisions, consult a Teagasc advisor.
          </p>
        </form>
      </main>
    </div>
  )
}
